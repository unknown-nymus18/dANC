from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from antenatal import models as m

# Lists that only an administrator changes
REFERENCE = {
    m.HealthFacility,
    m.HealthWorker,
    m.ChecklistItem,
    m.CounsellingTopic,
    m.CounsellingTopicTrimester,
    m.LabTest,
    m.LabTestOption,
    m.BmiCategory,
}


class Command(BaseCommand):
    help = "Create or reset the 'Health worker' group: reads everything, adds and edits patient records."

    def handle(self, *args, **options):
        wanted = set()
        for name in m.__all__:
            model = getattr(m, name)
            actions = ["view"] if model in REFERENCE else ["view", "add", "change"]
            if model is m.VisitCounselling:
                actions.append("delete")  # the only way to undo a topic ticked by mistake
            wanted |= {f"{action}_{model._meta.model_name}" for action in actions}
        group, _ = Group.objects.get_or_create(name="Health worker")
        group.permissions.set(Permission.objects.filter(content_type__app_label="antenatal", codename__in=wanted))
        self.stdout.write(self.style.SUCCESS("'Health worker' group is ready."))
