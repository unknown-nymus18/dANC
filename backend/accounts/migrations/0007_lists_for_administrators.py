from django.db import migrations


def take_away(apps, schema_editor):
    """Whoever is in charge could add and edit facilities. Now only administrators change the lists."""
    Permission = apps.get_model("auth", "Permission")
    facility = Permission.objects.filter(
        content_type__app_label="antenatal",
        codename__in=["add_healthfacility", "change_healthfacility", "delete_healthfacility"],
    )
    for group in apps.get_model("auth", "Group").objects.filter(name="In charge"):
        group.permissions.remove(*facility)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0006_facility_access"), ("auth", "0012_alter_user_first_name_max_length")]

    operations = [migrations.RunPython(take_away, migrations.RunPython.noop)]
