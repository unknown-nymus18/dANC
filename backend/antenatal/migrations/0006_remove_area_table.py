from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("antenatal", "0005_copy_areas")]

    operations = [
        migrations.RemoveConstraint("healthfacility", "health_facility_name_area_uq"),
        migrations.RemoveField("healthfacility", "area"),
        migrations.RemoveField("spouse", "area"),
        migrations.RemoveField("mother", "area"),
        migrations.DeleteModel("AdminArea"),
        migrations.AddConstraint(
            "healthfacility",
            models.UniqueConstraint(
                fields=("name", "district", "sub_district"), name="health_facility_name_place_uq"
            ),
        ),
    ]
