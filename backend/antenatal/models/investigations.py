from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from ..limits import UNCHANGING_TESTS
from .base import BaseModel
from .constraints import between, one_of
from .dates import check_past
from .pregnancy import Pregnancy, RegisteredRecord
from .visits import Presentation


class ResultType(models.TextChoices):
    CODED = "coded"
    NUMERIC = "numeric"


class LabTest(BaseModel):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=100, unique=True)
    result_type = models.CharField(max_length=10, choices=ResultType)
    unit = models.CharField(max_length=20, null=True, blank=True)
    lower_limit = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True, help_text="Below this is abnormal"
    )

    class Meta:
        db_table = "lab_test"
        ordering = ["pk"]
        constraints = [
            one_of("lab_test", "result_type", ResultType),
            models.CheckConstraint(
                name="lab_test_unit_numeric_only",
                condition=Q(result_type="numeric") | Q(unit__isnull=True, lower_limit__isnull=True),
                violation_error_message="Only numeric tests have a unit or lower limit.",
            ),
        ]

    def __str__(self):
        return self.name


class LabTestOption(BaseModel):
    test = models.ForeignKey(LabTest, models.PROTECT, related_name="options")
    option_code = models.CharField(max_length=30)
    is_abnormal = models.BooleanField()

    class Meta:
        db_table = "lab_test_option"
        ordering = ["pk"]
        constraints = [models.UniqueConstraint(fields=["test", "option_code"], name="lab_test_option_code_uq")]

    def clean(self):
        if self.test_id and self.test.result_type != ResultType.CODED:
            raise ValidationError({"test": "Only coded tests have options."})

    def __str__(self):
        return f"{self.test}: {self.option_code}"


class LabResult(RegisteredRecord):
    test = models.ForeignKey(LabTest, models.PROTECT)
    sampled_on = models.DateField()
    option = models.ForeignKey(LabTestOption, models.PROTECT, null=True, blank=True, help_text="For coded tests")
    numeric_value = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True, help_text="For numeric tests"
    )
    details = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "lab_result"
        ordering = ["registration", "sampled_on", "test"]
        constraints = [
            models.UniqueConstraint(
                fields=["registration", "test", "sampled_on"], name="lab_result_one_per_sample_uq"
            ),
            models.CheckConstraint(
                name="lab_result_one_kind",
                condition=Q(option__isnull=True) | Q(numeric_value__isnull=True),
                violation_error_message="Give an option or a number, not both.",
            ),
        ]

    def clean(self):
        """The result must fit the test. Both empty means the result is still pending."""
        super().clean()
        check_past(self, "sampled_on")
        if not self.test_id:
            return
        if self.registration_id and self.test.code not in UNCHANGING_TESTS:
            self.registration.check_day("sampled_on", self.sampled_on)
        if self.option_id and self.option.test_id != self.test_id:
            raise ValidationError({"option": f"This is not a result of {self.test}."})
        if self.numeric_value is not None and self.test.result_type != ResultType.NUMERIC:
            raise ValidationError({"numeric_value": f"{self.test} does not take a number. Choose an option."})

    @property
    def is_pending(self) -> bool:
        return self.option_id is None and self.numeric_value is None

    @property
    def is_abnormal(self) -> bool | None:
        if self.option_id:
            return self.option.is_abnormal
        if self.numeric_value is None or self.test.lower_limit is None:
            return None
        return self.numeric_value < self.test.lower_limit


class PlacentaLocation(models.TextChoices):
    POSTERIOR = "posterior"
    ANTERIOR = "anterior"
    LOW = "low"


class AmnioticFluid(models.TextChoices):
    NORMAL = "normal"
    ABNORMAL = "abnormal"


class UltrasoundScan(RegisteredRecord):
    scanned_on = models.DateField()
    placenta_location = models.CharField(max_length=20, choices=PlacentaLocation, null=True, blank=True)
    amniotic_fluid = models.CharField(max_length=20, choices=AmnioticFluid, null=True, blank=True)
    gestational_age_days = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="As measured. 14 weeks 0 days is 98"
    )
    presentation = models.CharField(max_length=20, choices=Presentation, null=True, blank=True)
    abnormality = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "ultrasound_scan"
        ordering = ["registration", "scanned_on"]
        constraints = [
            models.UniqueConstraint(fields=["registration", "scanned_on"], name="ultrasound_scan_one_per_day_uq"),
            one_of("ultrasound_scan", "placenta_location", PlacentaLocation),
            one_of("ultrasound_scan", "amniotic_fluid", AmnioticFluid),
            one_of("ultrasound_scan", "presentation", Presentation),
            between("ultrasound_scan", "gestational_age_days", 0, 315),
        ]

    def clean(self):
        super().clean()
        check_past(self, "scanned_on")
        if self.registration_id:
            self.registration.check_day("scanned_on", self.scanned_on)


class TdVaccination(BaseModel):
    """The doses given in one pregnancy. Each pregnancy has its own, counted from 1."""

    pregnancy = models.ForeignKey(Pregnancy, models.PROTECT, related_name="td_vaccinations")
    dose_no = models.PositiveSmallIntegerField()
    given_on = models.DateField(null=True, blank=True, help_text="Empty when the date is unknown")
    batch_no = models.CharField(max_length=50, null=True, blank=True)

    class Meta:
        db_table = "td_vaccination"
        verbose_name = "tetanus-diphtheria vaccination"
        ordering = ["pregnancy", "dose_no"]
        constraints = [
            between("td_vaccination", "dose_no", 1, 5),
            models.UniqueConstraint(fields=["pregnancy", "dose_no"], name="td_vaccination_dose_uq"),
        ]

    def clean(self):
        super().clean()
        check_past(self, "given_on")
        registration = getattr(self.pregnancy, "registration", None) if self.pregnancy_id else None
        if registration:
            registration.check_day("given_on", self.given_on)
        if self.pregnancy_id and self.dose_no and self.given_on:
            others = TdVaccination.objects.filter(pregnancy=self.pregnancy_id).exclude(pk=self.pk)
            before = others.filter(dose_no__lt=self.dose_no, given_on__gt=self.given_on).first()
            after = others.filter(dose_no__gt=self.dose_no, given_on__lt=self.given_on).first()
            if before:
                raise ValidationError({"given_on": f"Dose {before.dose_no} was given later, on {before.given_on}."})
            if after:
                raise ValidationError({"given_on": f"Dose {after.dose_no} was given earlier, on {after.given_on}."})


class BmiCategory(BaseModel):
    """A band runs from bmi_from up to the next band (guide p.17)."""

    name = models.CharField(max_length=30, primary_key=True)
    bmi_from = models.DecimalField(max_digits=4, decimal_places=1, unique=True)
    min_gain_kg = models.DecimalField(max_digits=4, decimal_places=1)
    max_gain_kg = models.DecimalField(max_digits=4, decimal_places=1)

    class Meta:
        db_table = "bmi_category"
        verbose_name_plural = "BMI categories"
        ordering = ["bmi_from"]
        constraints = [
            models.CheckConstraint(
                name="bmi_category_gain_order",
                condition=Q(max_gain_kg__gt=F("min_gain_kg")),
                violation_error_message="The maximum gain must be above the minimum.",
            ),
        ]

    def __str__(self):
        return self.name

    @classmethod
    def for_bmi(cls, bmi: Decimal):
        return cls.objects.filter(bmi_from__lte=bmi).order_by("-bmi_from").first()
