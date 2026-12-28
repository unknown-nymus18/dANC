"""Copy the region, district and sub-district names from the area table onto each record."""

from django.db import migrations

LEVELS = {1: "region", 2: "district", 3: "sub_district"}


def region_name(name, choices):
    """Match what was typed to the official name: 'greater accra region' becomes 'Greater Accra'."""
    typed = name.strip().casefold().removesuffix("region").strip()
    return next((choice for choice in choices if choice.casefold() == typed), name[:50])


def copy(apps, schema_editor):
    AdminArea = apps.get_model("antenatal", "AdminArea")
    choices = [value for value, _ in apps.get_model("antenatal", "Mother")._meta.get_field("region").choices]
    areas = AdminArea.objects.in_bulk()
    for name in ("Mother", "Spouse", "HealthFacility"):
        for record in apps.get_model("antenatal", name).objects.exclude(area=None):
            area = areas.get(record.area_id)
            while area:
                value = region_name(area.name, choices) if area.level == 1 else area.name[:100]
                setattr(record, LEVELS[area.level], value)
                area = areas.get(area.parent_area_id)
            record.save(update_fields=list(LEVELS.values()))


class Migration(migrations.Migration):
    dependencies = [("antenatal", "0004_add_location_columns")]
    operations = [migrations.RunPython(copy, migrations.RunPython.noop)]
