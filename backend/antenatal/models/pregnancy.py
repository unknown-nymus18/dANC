from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from .base import BaseModel
from .constraints import between, one_of, only_if
from .dates import check_past
from .people import Mother
from .places import HealthFacility, HealthWorker

PREGNANCY_DAYS = 280  # EDD = first day of the last menstrual period + 280 days (guide p.16)
MAX_PREGNANCY_DAYS = 315  # 45 weeks. Anything later is a mistake in a date


class Pregnancy(BaseModel):
    """Every pregnancy, past and current. Only those cared for here have an antenatal registration."""

    mother = models.ForeignKey(Mother, models.PROTECT, related_name="pregnancies")
    pregnancy_no = models.PositiveSmallIntegerField(help_text="1st, 2nd, 3rd ...")

    # The totals at the top of the book's Obstetric History page (guide p.13), as the mother tells them. They are about
    # what came before this pregnancy. The number of pregnancies is pregnancy_no. Empty: counted from the records.
    births = models.PositiveSmallIntegerField(
        "number of births", null=True, blank=True, help_text="Before this pregnancy. Twins count as one birth."
    )
    spontaneous_abortions = models.PositiveSmallIntegerField(
        "number of spontaneous abortions", null=True, blank=True, help_text="Miscarriages before this pregnancy"
    )
    induced_abortions = models.PositiveSmallIntegerField(
        "number of induced abortions", null=True, blank=True, help_text="Before this pregnancy"
    )

    pregnancy_problems = models.TextField(null=True, blank=True, help_text="For example PIH or APH")

    class Meta:
        db_table = "pregnancy"
        verbose_name_plural = "pregnancies"
        ordering = ["mother", "pregnancy_no"]
        constraints = [
            models.CheckConstraint(
                name="pregnancy_no_from_1",
                condition=Q(pregnancy_no__gte=1),
                violation_error_message="pregnancy_no starts at 1.",
            ),
            models.UniqueConstraint(fields=["mother", "pregnancy_no"], name="pregnancy_mother_no_uq"),
        ]

    def __str__(self):
        return f"{self.mother}, pregnancy {self.pregnancy_no}"

    def clean(self):
        ended = (self.births or 0) + (self.spontaneous_abortions or 0) + (self.induced_abortions or 0)
        if self.pregnancy_no and ended >= self.pregnancy_no:
            message = f"Births and abortions add up to {ended}, so with this one she has had at least {ended + 1} pregnancies."
            raise ValidationError({"pregnancy_no": message})
        if self._state.adding and self.mother_id and self.pregnancy_no:
            earlier = self.mother.pregnancies.filter(pregnancy_no__lt=self.pregnancy_no, delivery=None).first()
            if earlier:
                message = (
                    f"How pregnancy {earlier.pregnancy_no} ended is not recorded. Open it and add its delivery first. "
                    "The details can stay empty when they are unknown."
                )
                raise ValidationError({"pregnancy_no": message})

    @property
    def ended_on(self) -> date | None:
        """The day of the birth or loss: of the last baby, when there are more. None when it is not known."""
        delivery = getattr(self, "delivery", None)
        days = [baby.outcome_date for baby in delivery.babies.all() if baby.outcome_date] if delivery else []
        return max(days, default=None)


class EddMethod(models.TextChoices):
    LMP = "lmp", "Last menstrual period"
    SCAN = "scan"


class AntenatalRegistration(BaseModel):
    """The MCH Record Book: one book for one pregnancy (guide p.11, 13, 15, 16)."""

    pregnancy = models.OneToOneField(Pregnancy, models.PROTECT, primary_key=True, related_name="registration")
    facility = models.ForeignKey(HealthFacility, models.PROTECT)
    register_serial_no = models.CharField(max_length=50)
    facility_registration_no = models.CharField(max_length=50, null=True, blank=True)
    book_issued_on = models.DateField()
    primary_health_worker = models.ForeignKey(HealthWorker, models.PROTECT, null=True, blank=True)

    lmp_date = models.DateField("last menstrual period", null=True, blank=True)
    edd_by_scan = models.DateField("EDD by scan", null=True, blank=True)
    edd_method = models.CharField("EDD method", max_length=10, choices=EddMethod, null=True, blank=True)
    height_cm = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    prior_contraception = models.CharField(max_length=200, null=True, blank=True)
    on_co_trimoxazole = models.BooleanField(
        "takes co-trimoxazole (Septrin)", null=True, blank=True, help_text="SP for malaria is normally not given with it"
    )

    # Infant feeding of the last child. All empty for a first pregnancy.
    last_child_breastfed = models.BooleanField(null=True, blank=True)
    last_child_exclusive_bf = models.BooleanField("last child exclusively breastfed", null=True, blank=True)
    exclusive_bf_months = models.DecimalField(
        "months of exclusive breastfeeding", max_digits=3, decimal_places=1, null=True, blank=True
    )
    exclusive_bf_short_reason = models.TextField(
        "reason for not breastfeeding exclusively for 6 months",
        null=True,
        blank=True,
        help_text="Why none, or why under 6 months",
    )
    total_bf_months = models.PositiveSmallIntegerField("total months of breastfeeding", null=True, blank=True)

    class Meta:
        db_table = "antenatal_registration"
        ordering = ["-book_issued_on", "-pk"]
        indexes = [
            models.Index(fields=["facility", "register_serial_no"], name="registration_serial_idx"),
            models.Index(fields=["facility", "facility_registration_no"], name="registration_facility_no_idx"),
        ]
        constraints = [
            one_of("antenatal_registration", "edd_method", EddMethod),
            between("antenatal_registration", "height_cm", 90, 230),
            between("antenatal_registration", "exclusive_bf_months", 0, 99),
            only_if(
                "antenatal_registration",
                "exclusive_bf_months",
                Q(last_child_exclusive_bf=True),
                "Fill in the months of exclusive breastfeeding only when the last child was exclusively breastfed.",
            ),
            models.CheckConstraint(
                name="antenatal_registration_edd_has_source",
                condition=Q(edd_method__isnull=True)
                | Q(edd_method="lmp", lmp_date__isnull=False)
                | Q(edd_method="scan", edd_by_scan__isnull=False),
                violation_error_message="Give the date that the EDD method uses: lmp_date or edd_by_scan.",
            ),
        ]

    def __str__(self):
        return f"{self.register_serial_no}: {self.pregnancy}"

    @property
    def edd(self) -> date | None:
        """Estimated date of delivery."""
        if self.edd_method == EddMethod.LMP and self.lmp_date:
            return self.lmp_date + timedelta(days=PREGNANCY_DAYS)
        if self.edd_method == EddMethod.SCAN:
            return self.edd_by_scan
        return None

    def gestation_days_on(self, day):
        if self.edd is None or day is None:
            return None
        return PREGNANCY_DAYS - (self.edd - day).days

    def fill_edd_method(self):
        """With only one of the two dates there is nothing to choose."""
        if self.edd_method is None and bool(self.lmp_date) != bool(self.edd_by_scan):
            self.edd_method = EddMethod.LMP if self.lmp_date else EddMethod.SCAN

    def save(self, *args, **kwargs):
        self.fill_edd_method()
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        self.fill_edd_method()
        check_past(self, "book_issued_on", "lmp_date")
        if self.edd_method is None and self.lmp_date and self.edd_by_scan:
            raise ValidationError({"edd_method": "Choose which date gives the EDD: lmp or scan."})
        if self.lmp_date and self.book_issued_on and self.lmp_date > self.book_issued_on:
            raise ValidationError({"lmp_date": "This is after the book was issued."})
        days = self.gestation_days_on(self.book_issued_on)
        if days is not None and not 0 <= days <= MAX_PREGNANCY_DAYS:
            source = "lmp_date" if self.edd_method == EddMethod.LMP else "edd_by_scan"
            raise ValidationError({source: "This does not fit the date the book was issued."})
        if self.book_issued_on and not self._state.adding:
            self._check_recorded_days()

    def _check_recorded_days(self):
        """Changed dates must still fit the visits, scans and birth already recorded."""
        days = [*self.visits.values_list("visit_date", flat=True)]
        days += self.ultrasoundscans.values_list("scanned_on", flat=True)
        delivery = getattr(self.pregnancy, "delivery", None)
        if delivery:
            days += delivery.babies.exclude(outcome_date=None).values_list("outcome_date", flat=True)
        first, last = self.possible_days()
        wrong = [day for day in days if not first <= day <= last]
        if wrong:
            raise ValidationError(f"With these dates, the record of {min(wrong)} falls outside the pregnancy.")

    def possible_days(self):
        """First and last day on which something can happen in this pregnancy."""
        longest = timedelta(days=MAX_PREGNANCY_DAYS)
        if self.edd is None:
            return self.book_issued_on - longest, self.book_issued_on + longest
        start = self.edd - timedelta(days=PREGNANCY_DAYS)
        return start, start + longest

    def check_day(self, field, day):
        """Raise an error on `field` when `day` cannot belong to this pregnancy."""
        first, last = self.possible_days()
        if day is not None and not first <= day <= last:
            raise ValidationError({field: f"This pregnancy can only have dates from {first} to {last}."})


class RegisteredRecord(BaseModel):
    """Base for records that belong to a registered pregnancy. This is not a table."""

    registration = models.ForeignKey(
        AntenatalRegistration, models.PROTECT, db_column="pregnancy_id", related_name="%(class)ss"
    )

    class Meta:
        abstract = True


class ChecklistCategory(models.TextChoices):
    MEDICAL_SURGICAL = "medical_surgical", "Medical and surgical history"
    SOCIAL_RISK = "social_risk", "Social risk factors"
    FAMILY_HISTORY = "family_history", "Family history"
    PHYSICAL_EXAM = "physical_exam", "Physical examination at first visit"


class ChecklistItem(BaseModel):
    category = models.CharField(max_length=20, choices=ChecklistCategory)
    name = models.CharField(max_length=100)

    class Meta:
        db_table = "checklist_item"
        ordering = ["pk"]
        constraints = [
            one_of("checklist_item", "category", ChecklistCategory),
            models.UniqueConstraint(fields=["category", "name"], name="checklist_item_category_name_uq"),
        ]

    def __str__(self):
        return f"{self.get_category_display()}: {self.name}"


class ChecklistAnswer(RegisteredRecord):
    item = models.ForeignKey(ChecklistItem, models.PROTECT)
    is_flagged = models.BooleanField(help_text="Yes, Abnormal or HIV 279 = true. No, Normal or HIV 280 = false")
    details = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "checklist_answer"
        ordering = ["registration", "item"]
        constraints = [
            models.UniqueConstraint(fields=["registration", "item"], name="checklist_answer_once_uq"),
        ]
