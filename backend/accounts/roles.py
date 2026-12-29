"""The two groups that staff can be in. They are made when they are first needed, or reset with `create_roles`."""

from django.contrib.auth.models import Group, Permission

from antenatal import models as m

HEALTH_WORKER = "Health worker"
IN_CHARGE = "In charge"  # on top of "Health worker"

# Lists that only administrators change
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


def _permissions(name):
    if name == IN_CHARGE:
        # Not change_healthworker: whoever has that may sign with another person's name
        return Permission.objects.filter(content_type__app_label="accounts", codename="manage_staff")
    wanted = set()
    for model_name in m.__all__:
        model = getattr(m, model_name)
        actions = ["view"] if model in REFERENCE else ["view", "add", "change"]
        if model is m.VisitCounselling:
            actions.append("delete")  # the only way to undo a topic ticked by mistake
        wanted |= {f"{action}_{model._meta.model_name}" for action in actions}
    return Permission.objects.filter(content_type__app_label="antenatal", codename__in=wanted)


def role(name, reset=False):
    group, is_new = Group.objects.get_or_create(name=name)
    if is_new or reset:
        group.permissions.set(_permissions(name))
    return group
