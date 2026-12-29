from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Case, F, Q, When
from django.utils import timezone

from ..limits import YOUNGEST_MOTHER
from ..phones import is_phone, standard_phone
from .constraints import one_of
from .dates import check_past
from .places import HealthFacility, Location


class MaritalStatus(models.TextChoices):
    SINGLE = "single"
    MARRIED = "married"
    DIVORCED = "divorced"
    WIDOWED = "widowed"
    SEPARATED = "separated"
    COHABITING = "cohabiting"
    OTHER = "other"


class EducationLevel(models.TextChoices):
    NONE = "none"
    PRIMARY = "primary"
    JUNIOR_HIGH = "junior_high"
    SENIOR_HIGH = "senior_high"
    TERTIARY = "tertiary"


class PersonDetails(Location):
    """Columns that the mother and spouse tables both have. This is not a table."""

    full_name = models.CharField(max_length=200)
    date_of_birth = models.DateField(null=True, blank=True)
    dob_is_estimated = models.BooleanField(default=False, help_text="True when only an age was given")
    telephone = models.CharField(max_length=30, null=True, blank=True)
    house_address = models.CharField(max_length=300, null=True, blank=True)
    landmark = models.CharField(max_length=300, null=True, blank=True)
    education_level = models.CharField(max_length=20, choices=EducationLevel, null=True, blank=True)
    occupation = models.CharField(max_length=200, null=True, blank=True)

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        check_past(self, "date_of_birth")

    def __str__(self):
        return self.full_name

    @property
    def age(self) -> int | None:
        born = self.date_of_birth
        if born is None:
            return None
        today = timezone.localdate()
        return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


class Mother(PersonDetails):
    """Everything about the mother herself (guide p.11-13)."""

    nhis_no = models.CharField("NHIS no.", max_length=50, null=True, blank=True, unique=True)
    added_by_facility = models.ForeignKey(
        HealthFacility, models.PROTECT, null=True, blank=True, related_name="+", help_text="Its staff can open her record"
    )
    marital_status = models.CharField(max_length=20, choices=MaritalStatus, null=True, blank=True)
    emergency_contact_is_spouse = models.BooleanField(
        default=False, help_text="When true, the name and number are read from the current spouse"
    )
    emergency_contact_name = models.CharField(max_length=200, null=True, blank=True)
    emergency_contact_phone = models.CharField(max_length=30, null=True, blank=True)
    emergency_transport_name = models.CharField(max_length=200, null=True, blank=True)
    emergency_transport_phone = models.CharField(max_length=30, null=True, blank=True)

    class Meta:
        db_table = "mother"
        ordering = ["full_name", "pk"]
        indexes = [models.Index(fields=["full_name"], name="mother_full_name_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["telephone"],  # mothers without a phone never clash
                name="mother_telephone_uq",
                violation_error_message="Another mother already has this phone number.",
            ),
            one_of("mother", "marital_status", MaritalStatus),
            one_of("mother", "education_level", EducationLevel),
            models.CheckConstraint(
                name="mother_contact_not_typed_twice",
                condition=Q(emergency_contact_is_spouse=False)
                | Q(emergency_contact_name__isnull=True, emergency_contact_phone__isnull=True),
                violation_error_message="Leave the contact name and phone empty when the contact is the spouse.",
            ),
        ]

    def clean(self):
        super().clean()
        if self.age is not None and self.age < YOUNGEST_MOTHER:
            raise ValidationError({"date_of_birth": f"With this date she is {self.age} years old. Correct the date."})
        if self.telephone:
            self.telephone = standard_phone(self.telephone)
            if not is_phone(self.telephone):
                raise ValidationError(
                    {"telephone": "Give one phone number, such as 0200111222, or +44... for a foreign number."}
                )

    def save(self, *args, **kwargs):
        if self.telephone:
            self.telephone = standard_phone(self.telephone)
        super().save(*args, **kwargs)

    @property
    def emergency_contact(self) -> dict:
        if self.emergency_contact_is_spouse:
            spouse = next((s for s in self.spouses.all() if s.is_current), None)
            return {"name": spouse and spouse.full_name, "phone": spouse and spouse.telephone}
        return {"name": self.emergency_contact_name, "phone": self.emergency_contact_phone}


class Spouse(PersonDetails):
    mother = models.ForeignKey(Mother, models.PROTECT, related_name="spouses")
    is_current = models.BooleanField(default=True)

    class Meta:
        db_table = "spouse"
        ordering = ["-is_current", "pk"]
        constraints = [
            one_of("spouse", "education_level", EducationLevel),
            models.UniqueConstraint(
                Case(When(is_current=True, then=F("mother"))),  # empty for earlier spouses, so they never clash
                name="spouse_one_current_mother_uq",
                violation_error_message="This mother already has a current spouse. Mark the earlier one as not current first.",
            ),
        ]
