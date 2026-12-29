from datetime import timedelta

import django.db.models.deletion
from django.db import migrations, models

LONGEST = timedelta(days=315)
PREGNANCY = timedelta(days=280)


def check(apps, schema_editor):
    """Before anything is changed: every dose needs a pregnancy to go to."""
    doses = apps.get_model("antenatal", "TdVaccination").objects.filter(mother__pregnancies=None)
    mothers = sorted(set(doses.values_list("mother_id", flat=True)))
    if mothers:
        raise RuntimeError(
            f"These mothers have Td doses but no pregnancy. Add their pregnancy, then migrate again. Mother ids: {mothers}"
        )


def move(apps, schema_editor):
    """Each dose goes to the pregnancy that it was given in, or to the latest book when the dates do not tell."""
    Dose, Pregnancy, Registration, Baby = (
        apps.get_model("antenatal", name) for name in ("TdVaccination", "Pregnancy", "AntenatalRegistration", "Baby")
    )

    def days(pregnancy, book):
        """First and last possible day, or None when nothing is known."""
        ended = Baby.objects.filter(delivery_id=pregnancy.pk).aggregate(day=models.Max("outcome_date"))["day"]
        if book and book.edd_method == "lmp" and book.lmp_date:
            start = book.lmp_date
        elif book and book.edd_method == "scan" and book.edd_by_scan:
            start = book.edd_by_scan - PREGNANCY
        elif book:
            return book.book_issued_on - LONGEST, ended or book.book_issued_on + LONGEST
        else:
            return ended and (ended - LONGEST, ended)
        return start, ended or start + LONGEST

    for dose in Dose.objects.all():
        pregnancies = list(Pregnancy.objects.filter(mother_id=dose.mother_id).order_by("-pregnancy_no"))
        books = {book.pk: book for book in Registration.objects.filter(pregnancy__in=pregnancies)}
        fitting = []
        for pregnancy in pregnancies:
            span = days(pregnancy, books.get(pregnancy.pk))
            if dose.given_on and span and span[0] <= dose.given_on <= span[1]:
                fitting.append(pregnancy)
        # When two fit, the book that was already open on that day
        in_use = [p for p in fitting if p.pk in books and books[p.pk].book_issued_on <= dose.given_on]
        registered = [p for p in pregnancies if p.pk in books]
        dose.pregnancy_id = (in_use or fitting or registered or pregnancies)[0].pk
        dose.save(update_fields=["pregnancy"])


class Migration(migrations.Migration):
    dependencies = [("antenatal", "0010_breastfeeding_labels")]
    operations = [
        migrations.RunPython(check, migrations.RunPython.noop),
        migrations.AddField(
            "tdvaccination",
            "pregnancy",
            models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="td_vaccinations",
                to="antenatal.pregnancy",
            ),
        ),
        migrations.RunPython(move),
        migrations.AlterModelOptions(
            "tdvaccination", {"ordering": ["pregnancy", "dose_no"], "verbose_name": "tetanus-diphtheria vaccination"}
        ),
        migrations.RemoveConstraint("tdvaccination", "td_vaccination_dose_uq"),
        migrations.RemoveField("tdvaccination", "mother"),
        migrations.AlterField(
            "tdvaccination",
            "pregnancy",
            models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="td_vaccinations",
                to="antenatal.pregnancy",
            ),
        ),
        migrations.AlterField(
            "tdvaccination",
            "given_on",
            models.DateField(blank=True, help_text="Empty when the date is unknown", null=True),
        ),
        migrations.AddConstraint(
            "tdvaccination",
            models.UniqueConstraint(fields=["pregnancy", "dose_no"], name="td_vaccination_dose_uq"),
        ),
    ]
