from django.db import migrations


def fill(apps, schema_editor):
    """The audit trail knows who added each mother. Older ones stay empty, and are found by their registration."""
    Mother, AuditEntry = apps.get_model("antenatal", "Mother"), apps.get_model("accounts", "AuditEntry")
    added = AuditEntry.objects.filter(table="mother", action="add", user__health_worker__facility__isnull=False)
    for pk, facility in added.values_list("record_id", "user__health_worker__facility"):
        Mother.objects.filter(pk=pk, added_by_facility=None).update(added_by_facility=facility)


class Migration(migrations.Migration):
    dependencies = [("antenatal", "0013_facility_access"), ("accounts", "0005_confirm_action")]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
