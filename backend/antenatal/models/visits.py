from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Count, F, OuterRef, Q, Subquery

from .base import BaseModel
from .constraints import between, one_of
from .dates import check_past
from .places import HealthFacility, HealthWorker
from .pregnancy import AntenatalRegistration


class VisitType(models.TextChoices):
    ROUTINE = "routine"
    UNSCHEDULED = "unscheduled"


class UrineLevel(models.TextChoices):
    NEGATIVE = "negative"
    TRACE = "trace"
    ONE = "+", "+"
    TWO = "++", "++"
    THREE = "+++", "+++"


class Presentation(models.TextChoices):
    CEPHALIC = "cephalic"
    BREECH = "breech"
    TRANSVERSE = "transverse"
    OBLIQUE = "oblique"


class AncVisitQuerySet(models.QuerySet):
    def with_numbers(self):
        """Add anc_no and ipt_dose_no, counted from the dates so they are never stored."""

        def count_up_to(**conditions):
            earlier = (
                AncVisit.objects.filter(
                    registration=OuterRef("registration"), visit_date__lte=OuterRef("visit_date"), **conditions
                )
                .order_by()
                .values("registration")
                .annotate(n=Count("pk"))
                .values("n")
            )
            return Subquery(earlier, output_field=models.IntegerField())

        return self.annotate(
            anc_no=models.Case(models.When(visit_type="routine", then=count_up_to(visit_type="routine"))),
            ipt_dose_no=models.Case(models.When(ipt_sp_given=True, then=count_up_to(ipt_sp_given=True))),
        )


class AncVisit(BaseModel):
    """Antenatal follow-up, with the net, IPTp and deworming given at that visit (guide p.19-21)."""

    registration = models.ForeignKey(
        AntenatalRegistration, models.PROTECT, db_column="pregnancy_id", related_name="visits"
    )
    visit_date = models.DateField()
    visit_type = models.CharField(max_length=20, choices=VisitType, default=VisitType.ROUTINE)
    facility = models.ForeignKey(HealthFacility, models.PROTECT)
    health_worker = models.ForeignKey(HealthWorker, models.PROTECT)
    weight_kg = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    bp_systolic = models.PositiveSmallIntegerField("BP systolic", null=True, blank=True)
    bp_diastolic = models.PositiveSmallIntegerField("BP diastolic", null=True, blank=True)
    urine_protein = models.CharField(max_length=10, choices=UrineLevel, null=True, blank=True)
    urine_sugar = models.CharField(max_length=10, choices=UrineLevel, null=True, blank=True)
    fundal_height_cm = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    presentation = models.CharField(max_length=20, choices=Presentation, null=True, blank=True)
    descent_fifths = models.PositiveSmallIntegerField(null=True, blank=True)
    fetal_heart_rate = models.PositiveSmallIntegerField(null=True, blank=True)
    ifa_days_supplied = models.PositiveSmallIntegerField("days of IFA supplied", null=True, blank=True)
    ipt_sp_given = models.BooleanField("IPTp (SP) given", default=False)
    dewormer_given = models.BooleanField(default=False)
    llin_supplied = models.BooleanField("mosquito net supplied", default=False)
    complaints_remarks = models.TextField(null=True, blank=True, help_text="The mother can read this in her book")
    next_visit_date = models.DateField(null=True, blank=True)

    objects = AncVisitQuerySet.as_manager()

    class Meta:
        db_table = "anc_visit"
        verbose_name = "ANC visit"
        ordering = ["registration", "visit_date"]
        indexes = [
            models.Index(fields=["facility", "visit_date"], name="anc_visit_facility_date_idx"),
            models.Index(fields=["next_visit_date"], name="anc_visit_next_date_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["registration", "visit_date"], name="anc_visit_one_per_day_uq"),
            one_of("anc_visit", "visit_type", VisitType),
            one_of("anc_visit", "urine_protein", UrineLevel),
            one_of("anc_visit", "urine_sugar", UrineLevel),
            one_of("anc_visit", "presentation", Presentation),
            between("anc_visit", "weight_kg", 25, 300),
            between("anc_visit", "bp_systolic", 50, 300),
            between("anc_visit", "bp_diastolic", 20, 200),
            between("anc_visit", "fundal_height_cm", 0, 60),
            between("anc_visit", "descent_fifths", 0, 5),
            between("anc_visit", "fetal_heart_rate", 0, 250),
            models.CheckConstraint(
                name="anc_visit_bp_complete",
                condition=Q(bp_systolic__isnull=True, bp_diastolic__isnull=True)
                | Q(bp_systolic__isnull=False, bp_diastolic__isnull=False, bp_systolic__gt=F("bp_diastolic")),
                violation_error_message="Give both blood pressure values, with systolic above diastolic.",
            ),
            models.CheckConstraint(
                name="anc_visit_next_after_this",
                condition=Q(next_visit_date__isnull=True) | Q(next_visit_date__gt=F("visit_date")),
                violation_error_message="The next visit must be after this one.",
            ),
        ]

    def __str__(self):
        return f"{self.registration.pregnancy.mother}, {self.visit_date}"

    def clean(self):
        super().clean()
        check_past(self, "visit_date")
        if self.registration_id:
            self.registration.check_day("visit_date", self.visit_date)
            ended = self.registration.pregnancy.ended_on
            if ended and self.visit_date and self.visit_date > ended:
                raise ValidationError({"visit_date": f"This is after the birth, on {ended}."})

    @property
    def gestation_weeks(self) -> int | None:
        days = self.registration.gestation_days_on(self.visit_date)
        return None if days is None else days // 7

    @property
    def trimester(self) -> int | None:
        weeks = self.gestation_weeks
        if weeks is None:
            return None
        return 1 if weeks < 13 else 2 if weeks < 28 else 3


class ProgressNote(BaseModel):
    visit = models.ForeignKey(AncVisit, models.PROTECT, related_name="progress_notes")
    health_worker = models.ForeignKey(HealthWorker, models.PROTECT, help_text="May differ from the visit's")
    note = models.TextField(help_text="The mother can read this in her book, unless it is only for staff")
    staff_only = models.BooleanField(
        "only for staff", default=False, help_text="Yes hides it from her book, which others may see on her phone too"
    )

    class Meta:
        db_table = "progress_note"
        ordering = ["visit", "pk"]


class CounsellingTopic(BaseModel):
    name = models.CharField(max_length=200, unique=True)

    class Meta:
        db_table = "counselling_topic"
        ordering = ["pk"]

    def __str__(self):
        return self.name


class CounsellingTopicTrimester(BaseModel):
    """When the book schedules a topic. Additional topics have no row here."""

    topic = models.ForeignKey(CounsellingTopic, models.PROTECT, related_name="trimesters")
    trimester = models.PositiveSmallIntegerField()

    class Meta:
        db_table = "counselling_topic_trimester"
        ordering = ["topic", "trimester"]
        constraints = [
            between("counselling_topic_trimester", "trimester", 1, 3),
            models.UniqueConstraint(fields=["topic", "trimester"], name="counselling_topic_trimester_uq"),
        ]


class VisitCounselling(BaseModel):
    visit = models.ForeignKey(AncVisit, models.PROTECT, related_name="counselling")
    topic = models.ForeignKey(CounsellingTopic, models.PROTECT)

    class Meta:
        db_table = "visit_counselling"
        verbose_name_plural = "visit counselling"
        ordering = ["visit", "topic"]
        constraints = [models.UniqueConstraint(fields=["visit", "topic"], name="visit_counselling_once_uq")]


class NutritionCounselling(BaseModel):
    visit = models.OneToOneField(AncVisit, models.PROTECT, primary_key=True, related_name="nutrition_counselling")
    health_worker = models.ForeignKey(HealthWorker, models.PROTECT, help_text="May differ from the visit's")
    feeding_history = models.TextField(null=True, blank=True, help_text="Meal frequency, variety and hygiene")
    analysis = models.TextField(null=True, blank=True, help_text="Gaps found")
    agreed_actions = models.TextField(null=True, blank=True, help_text="One or two actions")
    remarks = models.TextField(null=True, blank=True, help_text="The mother can read this in her book")

    class Meta:
        db_table = "nutrition_counselling"
        verbose_name_plural = "nutrition counselling"
        ordering = ["visit"]
