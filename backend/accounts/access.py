"""Which patient records someone on the staff can open, and the log of who opened them.

A mother belongs to every facility that added her, or that registered, saw or delivered her in a pregnancy. Its staff see
her whole record. Someone from another facility opens it with her exact number and a reason, for OPEN_FOR. After that they
only keep it when their own facility has recorded care. Administrators see everyone.
"""

from datetime import timedelta

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from antenatal import models as m

from .models import AccessEntry

OPEN_FOR = timedelta(hours=24)
LOG_AGAIN_AFTER = timedelta(hours=1)  # one page asks for many records of the same mother

# How each table with patient data leads to the mother. test_access.py fails when a table is missing here
TO_MOTHER = {
    m.Mother: "pk",
    m.Spouse: "mother",
    m.Pregnancy: "mother",
    m.TdVaccination: "pregnancy__mother",
    m.AntenatalRegistration: "pregnancy__mother",
    m.Delivery: "pregnancy__mother",
    m.Baby: "delivery__pregnancy__mother",
    m.ChecklistAnswer: "registration__pregnancy__mother",
    m.AncVisit: "registration__pregnancy__mother",
    m.LabResult: "registration__pregnancy__mother",
    m.UltrasoundScan: "registration__pregnancy__mother",
    m.ProgressNote: "visit__registration__pregnancy__mother",
    m.VisitCounselling: "visit__registration__pregnancy__mother",
    m.NutritionCounselling: "visit__registration__pregnancy__mother",
}


def facility_of(user):
    """The id of the facility where someone works, or None."""
    worker = getattr(user, "health_worker", None)
    return worker and worker.facility_id


def mothers_of(user):
    """The mothers whose records this person can open."""
    mothers = m.Mother.objects.order_by()
    if getattr(user, "is_superuser", False):
        return mothers
    facility = facility_of(user)
    if facility is None:
        return mothers.none()
    hers = OuterRef("pk")
    opened = AccessEntry.objects.filter(
        mother=hers, user=user, how=AccessEntry.How.REASON, at__gt=timezone.now() - OPEN_FOR
    )
    # A birth counts only in a registered pregnancy. The place of an earlier birth is often just what she told someone
    births = m.Delivery.objects.filter(
        pregnancy__mother=hers, facility=facility, pregnancy__registration__isnull=False
    )
    return mothers.filter(
        Q(added_by_facility=facility)
        | Exists(m.AntenatalRegistration.objects.filter(pregnancy__mother=hers, facility=facility))
        | Exists(m.AncVisit.objects.filter(registration__pregnancy__mother=hers, facility=facility))
        | Exists(births)
        | Exists(opened)
    )


def own_visits(visits, user):
    """The visits that someone signed, or wrote a note or nutrition counselling for. All, for whoever is in charge."""
    if user.has_perm("accounts.manage_staff"):
        return visits
    own = {"visit": OuterRef("pk"), "health_worker": user.health_worker_id}
    return visits.filter(
        Q(health_worker=user.health_worker_id)
        | Exists(m.ProgressNote.objects.filter(**own))
        | Exists(m.NutritionCounselling.objects.filter(**own))
    )


def visible(records, user):
    """Leaves out the records of mothers whom this person cannot open. Lists without patient data stay as they are."""
    if records.model not in TO_MOTHER or getattr(user, "is_superuser", False):
        return records
    return records.filter(**{f"{TO_MOTHER[records.model]}__in": mothers_of(user).values("pk")})


def log(user, records, how):
    """Write down whose records someone sees, at most once an hour for each mother."""
    model = type(records[0]) if records else None
    if model not in TO_MOTHER:
        return
    found = model._base_manager.filter(pk__in=[record.pk for record in records])
    mothers = set(found.order_by().values_list(TO_MOTHER[model], flat=True))
    recent = AccessEntry.objects.filter(user=user, mother__in=mothers, at__gt=timezone.now() - LOG_AGAIN_AFTER)
    if how != AccessEntry.How.LIST:
        recent = recent.exclude(how=AccessEntry.How.LIST)  # opening her says more than having seen her in a list
    new = mothers - set(recent.values_list("mother_id", flat=True))
    AccessEntry.objects.bulk_create([AccessEntry(user=user, mother_id=pk, how=how) for pk in sorted(new)])
