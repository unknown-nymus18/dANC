from django.db import models
from django.db.models import Value
from django.db.models.functions import Coalesce

from .base import BaseModel
from .constraints import one_of


class Region(models.TextChoices):
    """The 16 regions of Ghana."""

    AHAFO = "Ahafo"
    ASHANTI = "Ashanti"
    BONO = "Bono"
    BONO_EAST = "Bono East"
    CENTRAL = "Central"
    EASTERN = "Eastern"
    GREATER_ACCRA = "Greater Accra"
    NORTH_EAST = "North East"
    NORTHERN = "Northern"
    OTI = "Oti"
    SAVANNAH = "Savannah"
    UPPER_EAST = "Upper East"
    UPPER_WEST = "Upper West"
    VOLTA = "Volta"
    WESTERN = "Western"
    WESTERN_NORTH = "Western North"


class Location(BaseModel):
    """Region, district and sub-district, as written in the book. This is not a table."""

    region = models.CharField(max_length=50, choices=Region, null=True, blank=True)
    district = models.CharField(max_length=100, null=True, blank=True)
    sub_district = models.CharField("sub-district", max_length=100, null=True, blank=True)

    class Meta:
        abstract = True


class FacilityType(models.TextChoices):
    HOSPITAL = "hospital"
    HEALTH_CENTRE = "health_centre"
    MATERNITY_HOME = "maternity_home"
    CHPS = "chps", "CHPS"
    OTHER = "other"


class HealthFacility(Location):
    name = models.CharField(max_length=200)
    facility_type = models.CharField(max_length=20, choices=FacilityType)

    class Meta:
        db_table = "health_facility"
        verbose_name_plural = "health facilities"
        ordering = ["name"]
        constraints = [
            one_of("health_facility", "facility_type", FacilityType),
            models.UniqueConstraint(
                "name",
                Coalesce("district", Value("")),  # two empty districts count as the same
                Coalesce("sub_district", Value("")),
                name="health_facility_one_name_place_uq",
                violation_error_message="There is already a facility with this name in this place.",
            ),
        ]

    def __str__(self):
        return self.name


class Cadre(models.TextChoices):
    DOCTOR = "doctor"
    MIDWIFE = "midwife"
    NURSE = "nurse"
    OTHER = "other"


class HealthWorker(BaseModel):
    full_name = models.CharField(max_length=200)
    cadre = models.CharField(max_length=20, choices=Cadre)
    telephone = models.CharField(max_length=30, null=True, blank=True)
    facility = models.ForeignKey(
        HealthFacility, models.PROTECT, null=True, blank=True, help_text="Current posting only"
    )

    class Meta:
        db_table = "health_worker"
        ordering = ["full_name"]
        constraints = [one_of("health_worker", "cadre", Cadre)]

    def __str__(self):
        return self.full_name
