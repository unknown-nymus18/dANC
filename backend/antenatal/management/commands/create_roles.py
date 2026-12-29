from django.core.management.base import BaseCommand

from accounts.roles import HEALTH_WORKER, IN_CHARGE, role


class Command(BaseCommand):
    help = "Create or reset the groups: 'Health worker' (patient records) and 'In charge' (staff)."

    def handle(self, *args, **options):
        for name in (HEALTH_WORKER, IN_CHARGE):
            role(name, reset=True)
            self.stdout.write(self.style.SUCCESS(f"'{name}' group is ready."))
