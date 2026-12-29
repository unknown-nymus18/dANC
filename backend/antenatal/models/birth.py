from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from .base import BaseModel
from .constraints import between, one_of, only_if
from .dates import check_past
from .places import HealthFacility, HealthWorker
from .pregnancy import Pregnancy


class PlaceType(models.TextChoices):
    HOSPITAL = "hospital"
    HEALTH_CENTRE = "health_centre"
    MATERNITY_HOME = "maternity_home"
    CHPS = "chps", "CHPS"
    HOME = "home"
    OTHER = "other"


class Anaesthesia(models.TextChoices):
    NONE = "none"
    EPIDURAL = "epidural"
    SPINAL = "spinal"
    GENERAL = "general"


class PlacentaState(models.TextChoices):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    OTHER = "other"


class PerineumState(models.TextChoices):
    INTACT = "intact"
    TEAR = "tear"
    EPISIOTOMY = "episiotomy"


class AttendantType(models.TextChoices):
    DOCTOR = "doctor"
    MIDWIFE = "midwife"
    NURSE = "nurse"
    TBA = "tba", "Traditional birth attendant"
    RELATIVE = "relative"
    OTHER = "other"


class Delivery(BaseModel):
    """How a pregnancy ended, for past and current pregnancies alike (guide p.13, 27)."""

    pregnancy = models.OneToOneField(Pregnancy, models.PROTECT, primary_key=True, related_name="delivery")
    reported_gestation_weeks = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Only when it cannot be calculated from the EDD"
    )
    facility = models.ForeignKey(HealthFacility, models.PROTECT, null=True, blank=True)
    place_type = models.CharField(
        max_length=20, choices=PlaceType, null=True, blank=True, help_text="Only when the facility is not listed"
    )
    place_other = models.CharField(max_length=200, null=True, blank=True)
    complications = models.TextField(null=True, blank=True)
    placenta_delivered_at = models.DateTimeField(null=True, blank=True)
    labour_duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    anaesthesia = models.CharField(max_length=20, choices=Anaesthesia, null=True, blank=True)
    blood_loss_ml = models.PositiveIntegerField(null=True, blank=True)
    blood_transfusion = models.BooleanField(null=True, blank=True)
    placenta_state = models.CharField(max_length=20, choices=PlacentaState, null=True, blank=True)
    placenta_state_other = models.CharField(max_length=200, null=True, blank=True)
    placenta_manual_removal = models.BooleanField(null=True, blank=True)
    perineum_state = models.CharField(max_length=20, choices=PerineumState, null=True, blank=True)
    attendant_worker = models.ForeignKey(HealthWorker, models.PROTECT, null=True, blank=True)
    attendant_type = models.CharField(
        max_length=20, choices=AttendantType, null=True, blank=True, help_text="Only when the attendant is not listed"
    )
    attendant_name = models.CharField(max_length=200, null=True, blank=True)

    class Meta:
        db_table = "delivery"
        verbose_name_plural = "deliveries"
        ordering = ["-pk"]
        constraints = [
            between("delivery", "reported_gestation_weeks", 0, 45),
            one_of("delivery", "place_type", PlaceType),
            one_of("delivery", "anaesthesia", Anaesthesia),
            one_of("delivery", "placenta_state", PlacentaState),
            one_of("delivery", "perineum_state", PerineumState),
            one_of("delivery", "attendant_type", AttendantType),
            only_if("delivery", "place_type", Q(facility__isnull=True), "A listed facility already has a type."),
            only_if("delivery", "place_other", Q(place_type="other"), "place_other needs place_type 'other'."),
            only_if(
                "delivery",
                "placenta_state_other",
                Q(placenta_state="other"),
                "placenta_state_other needs placenta_state 'other'.",
            ),
            models.CheckConstraint(
                name="delivery_attendant_not_typed_twice",
                condition=Q(attendant_worker__isnull=True)
                | Q(attendant_type__isnull=True, attendant_name__isnull=True),
                violation_error_message="Leave attendant type and name empty when the attendant is a listed health worker.",
            ),
        ]

    def __str__(self):
        return f"Delivery: {self.pregnancy}"

    def clean(self):
        super().clean()
        check_past(self, "placenta_delivered_at")

    @property
    def number_of_babies(self) -> int:
        return len(self.babies.all())

    @property
    def place(self) -> str | None:
        return self.facility.facility_type if self.facility else self.place_type

    @property
    def attendant(self) -> str | None:
        return self.attendant_worker.cadre if self.attendant_worker else self.attendant_type

    @property
    def gestation_weeks(self) -> int | None:
        """Calculated from the EDD when there is one, otherwise as reported."""
        dates = [baby.outcome_date for baby in self.babies.all() if baby.outcome_date]
        registration = getattr(self.pregnancy, "registration", None)
        if registration and dates:
            days = registration.gestation_days_on(min(dates))
            if days is not None:
                return days // 7
        return self.reported_gestation_weeks


class Outcome(models.TextChoices):
    LIVE_BIRTH = "live_birth"
    STILLBIRTH = "stillbirth"
    EARLY_NEONATAL_DEATH = "early_neonatal_death"
    MISCARRIAGE = "miscarriage"
    INDUCED_ABORTION = "induced_abortion"


BIRTH_OUTCOMES = (Outcome.LIVE_BIRTH, Outcome.STILLBIRTH, Outcome.EARLY_NEONATAL_DEATH)


class DeliveryMode(models.TextChoices):
    SPONTANEOUS_VAGINAL = "spontaneous_vaginal"
    ASSISTED_VAGINAL = "assisted_vaginal"
    CAESAREAN = "caesarean"
    OTHER = "other"


class Sex(models.TextChoices):
    MALE = "male"
    FEMALE = "female"
    UNIDENTIFIED = "unidentified"


class PresentHealth(models.TextChoices):
    GOOD = "good"
    POOR = "poor"
    DIED = "died"


class Baby(BaseModel):
    """One row for each baby, so twins are two babies of one delivery (guide p.13-14, 28)."""

    delivery = models.ForeignKey(Delivery, models.PROTECT, db_column="pregnancy_id", related_name="babies")
    baby_no = models.PositiveSmallIntegerField(default=1)
    outcome = models.CharField(max_length=30, choices=Outcome)
    outcome_date = models.DateField(null=True, blank=True)
    outcome_time = models.TimeField(null=True, blank=True)
    delivery_mode = models.CharField(max_length=30, choices=DeliveryMode, null=True, blank=True)
    delivery_mode_other = models.CharField(max_length=200, null=True, blank=True)
    mode_indication = models.TextField(null=True, blank=True, help_text="Reason for vacuum or caesarean section")
    sex = models.CharField(max_length=20, choices=Sex, null=True, blank=True)
    birth_weight_kg = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    length_cm = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    head_circumference_cm = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    apgar_1min = models.PositiveSmallIntegerField("APGAR at 1 minute", null=True, blank=True)
    apgar_5min = models.PositiveSmallIntegerField("APGAR at 5 minutes", null=True, blank=True)
    resuscitated = models.BooleanField(null=True, blank=True)
    resuscitation_type = models.CharField(max_length=200, null=True, blank=True)
    congenital_malformation = models.BooleanField(null=True, blank=True)
    malformation_diagnosis = models.TextField(null=True, blank=True)
    birth_complication = models.BooleanField(null=True, blank=True)
    complication_diagnosis = models.TextField(null=True, blank=True)
    referred_to_facility = models.ForeignKey(HealthFacility, models.PROTECT, null=True, blank=True)
    breastfed_within_30min = models.BooleanField(null=True, blank=True)
    skin_to_skin = models.BooleanField(null=True, blank=True)
    no_skin_to_skin_reason = models.TextField(null=True, blank=True)
    present_health = models.CharField(
        max_length=10, choices=PresentHealth, null=True, blank=True, help_text="Asked at a later pregnancy"
    )

    class Meta:
        db_table = "baby"
        verbose_name_plural = "babies"
        ordering = ["delivery", "baby_no"]
        constraints = [
            models.UniqueConstraint(fields=["delivery", "baby_no"], name="baby_no_uq"),
            between("baby", "baby_no", 1, 10),
            between("baby", "birth_weight_kg", "0.1", 8),
            between("baby", "length_cm", 10, 70),
            between("baby", "head_circumference_cm", 10, 60),
            between("baby", "apgar_1min", 0, 10),
            between("baby", "apgar_5min", 0, 10),
            one_of("baby", "outcome", Outcome),
            one_of("baby", "delivery_mode", DeliveryMode),
            one_of("baby", "sex", Sex),
            one_of("baby", "present_health", PresentHealth),
            only_if("baby", "delivery_mode_other", Q(delivery_mode="other"), "delivery_mode_other needs delivery_mode 'other'."),
            only_if("baby", "resuscitation_type", Q(resuscitated=True), "resuscitation_type needs resuscitated to be true."),
            only_if("baby", "malformation_diagnosis", Q(congenital_malformation=True), "malformation_diagnosis needs congenital_malformation to be true."),
            only_if("baby", "complication_diagnosis", Q(birth_complication=True), "complication_diagnosis needs birth_complication to be true."),
            only_if("baby", "no_skin_to_skin_reason", Q(skin_to_skin=False), "no_skin_to_skin_reason needs skin_to_skin to be false."),
        ]

    def __str__(self):
        return f"{self.delivery.pregnancy}, baby {self.baby_no}"

    def clean(self):
        super().clean()
        check_past(self, "outcome_date")
        # In the admin site the delivery may still be half filled in
        delivery = getattr(self, "delivery", None)
        if self.outcome_date is None or delivery is None or delivery.pregnancy_id is None:
            return
        registration = getattr(delivery.pregnancy, "registration", None)
        born = delivery.pregnancy.mother.date_of_birth
        if registration:
            registration.check_day("outcome_date", self.outcome_date)
            others = [b.outcome_date for b in delivery.babies.all() if b.outcome_date and b.pk != self.pk]
            ended = max([self.outcome_date, *others])  # twins can be born on two days
            later = registration.visits.filter(visit_date__gt=ended).order_by("-visit_date").first()
            if later:
                message = f"There is an antenatal visit after this, on {later.visit_date}. Correct one of the two dates."
                raise ValidationError({"outcome_date": message})
        elif born and self.outcome_date <= born:
            raise ValidationError({"outcome_date": "This is before the mother was born."})
