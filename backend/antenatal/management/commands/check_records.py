from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand
from django.db.models import Q

from antenatal import models as m
from antenatal.cautions import cautions

PAGES = {
    m.Mother: lambda r: f"#/mothers/{r.pk}",
    m.AncVisit: lambda r: f"#/visits/{r.pk}",
    m.LabResult: lambda r: f"#/pregnancies/{r.registration_id}",
    m.TdVaccination: lambda r: f"#/pregnancies/{r.pregnancy_id}",
    m.Baby: lambda r: f"#/pregnancies/{r.delivery_id}",
}


class Command(BaseCommand):
    help = "List the saved records that break a rule or are unusual, with their page on the website. Changes nothing."

    def handle(self, *args, **options):
        total = 0

        def show(kind, page, problem):
            nonlocal total
            total += 1
            self.stdout.write(f"{kind:<9} {page:<22} {problem}")

        for model, page in PAGES.items():
            for record in model.objects.iterator():
                try:
                    record.clean()
                except ValidationError as error:
                    for message in error.messages:
                        show("WRONG", page(record), message)
                for message in cautions(record):
                    show("UNUSUAL", page(record), message)
        for mother in m.Mother.objects.prefetch_related("pregnancies__delivery"):
            still_open = [str(p.pregnancy_no) for p in mother.pregnancies.all() if not hasattr(p, "delivery")]
            if len(still_open) > 1:
                show("WRONG", f"#/mothers/{mother.pk}", f"Pregnancies {', '.join(still_open)} have no ending recorded.")
        cared_for = Q(pregnancies__registration__isnull=False) | Q(added_by_facility__isnull=False)
        for mother in m.Mother.objects.exclude(pk__in=m.Mother.objects.filter(cared_for).values("pk")):
            show("HIDDEN", f"#/mothers/{mother.pk}", "Belongs to no facility, so only administrators see her. Register her.")
        for worker in m.HealthWorker.objects.filter(facility=None, user__is_active=True, user__is_superuser=False):
            show("HIDDEN", "#/staff", f"Health worker {worker.pk} has no facility, and so sees no mothers.")
        self.stdout.write(f"{total} found.")
