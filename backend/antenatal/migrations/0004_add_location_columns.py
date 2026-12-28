from django.db import migrations, models

REGIONS = [
    "Ahafo", "Ashanti", "Bono", "Bono East", "Central", "Eastern", "Greater Accra", "North East", "Northern", "Oti",
    "Savannah", "Upper East", "Upper West", "Volta", "Western", "Western North",
]  # fmt: skip


def columns(model):
    return [
        migrations.AddField(
            model,
            "region",
            models.CharField(blank=True, choices=[(r, r) for r in REGIONS], max_length=50, null=True),
        ),
        migrations.AddField(model, "district", models.CharField(blank=True, max_length=100, null=True)),
        migrations.AddField(
            model, "sub_district", models.CharField(blank=True, max_length=100, null=True, verbose_name="sub-district")
        ),
    ]


class Migration(migrations.Migration):
    dependencies = [("antenatal", "0003_one_current_spouse")]
    operations = [*columns("mother"), *columns("spouse"), *columns("healthfacility")]
