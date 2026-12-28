from django.db import migrations, models

from antenatal.phones import standard_phone


def standardise(apps, schema_editor):
    """Write existing numbers in the standard form, so that the same number typed in two ways is noticed."""
    Mother = apps.get_model("antenatal", "Mother")
    owners = {}
    for mother in Mother.objects.exclude(telephone=None).order_by("pk"):
        number = standard_phone(mother.telephone) or None
        if number:
            owners.setdefault(number, []).append(mother.pk)
        if number != mother.telephone:
            Mother.objects.filter(pk=mother.pk).update(telephone=number)
    shared = [ids for ids in owners.values() if len(ids) > 1]
    if shared:
        raise RuntimeError(f"These mothers share a phone number. Correct them, then migrate again. Mother ids: {shared}")


class Migration(migrations.Migration):
    dependencies = [("antenatal", "0007_facility_place_unique")]
    operations = [
        migrations.RunPython(standardise, migrations.RunPython.noop),
        migrations.AddConstraint(
            "mother",
            models.UniqueConstraint(
                fields=["telephone"],
                name="mother_telephone_uq",
                violation_error_message="Another mother already has this phone number.",
            ),
        ),
    ]
