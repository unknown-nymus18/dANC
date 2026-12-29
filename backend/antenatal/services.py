"""Values the book asks for that are worked out from the records. Of these, only the obstetric totals can be stored."""

from decimal import ROUND_HALF_UP, Decimal

from django.db.models import OuterRef, Subquery

from .models import BmiCategory, LabResult
from .models.birth import BIRTH_OUTCOMES, Outcome

OBSTETRIC_TOTALS = ["births", "spontaneous_abortions", "induced_abortions"]  # as the fields of Pregnancy


def by_12_weeks(visit):
    return visit.gestation_weeks is not None and 0 <= visit.gestation_weeks <= 12


def booking_bmi(registration):
    """BMI at the first visit and the desired weight range at EDD (guide p.16-17).

    Only when the first routine visit was by 12 weeks and weight and height are known.
    """
    visit = registration.visits.filter(visit_type="routine").order_by("visit_date").first()
    if visit is None or visit.weight_kg is None or registration.height_cm is None:
        return None
    if not by_12_weeks(visit):
        return None
    height_m = registration.height_cm / 100
    bmi = (visit.weight_kg / height_m**2).quantize(Decimal("0.1"), ROUND_HALF_UP)
    category = BmiCategory.for_bmi(bmi)
    return {
        "anc1_weight_kg": visit.weight_kg,
        "bmi": bmi,
        "category": category and category.name,
        "desired_weight_min_kg": category and visit.weight_kg + category.min_gain_kg,
        "desired_weight_max_kg": category and visit.weight_kg + category.max_gain_kg,
    }


def with_records(record):
    """The record and everything that hangs on it, in an order in which they can be deleted: itself last."""
    found = []
    for link in record._meta.related_objects:
        for child in link.related_model._base_manager.filter(**{link.field.name: record}):
            found += with_records(child)
    return [*found, record]


def how_it_ended(pregnancy):
    """Which total the pregnancy belongs to, or None when its outcome is not recorded. Twins are one birth."""
    delivery = getattr(pregnancy, "delivery", None)
    outcomes = {baby.outcome for baby in delivery.babies.all()} if delivery else set()
    if outcomes & set(BIRTH_OUTCOMES):
        return "births"
    if Outcome.MISCARRIAGE in outcomes:
        return "spontaneous_abortions"
    return "induced_abortions" if Outcome.INDUCED_ABORTION in outcomes else None


def recorded_totals(pregnancies):
    ended = [how_it_ended(pregnancy) for pregnancy in pregnancies]
    return {name: ended.count(name) for name in OBSTETRIC_TOTALS}


def obstetric_totals(earlier, current=None):
    """Births and abortions before `current`. `earlier` is in the order of the pregnancy numbers.

    What is stored on the pregnancy itself counts. Otherwise it goes on from the last earlier pregnancy that has a
    stored total, so that what the mother told then is not lost in her next pregnancy.
    """
    totals = {}
    for name in OBSTETRIC_TOTALS:
        total = 0
        for past in earlier:
            stored = getattr(past, name)
            total = (total if stored is None else stored) + (how_it_ended(past) == name)
        stored = getattr(current, name, None)
        totals[name] = total if stored is None else stored
    return totals


def obstetric_history(pregnancy):
    """The Obstetric History page of this pregnancy's book (guide p.13): only what came before this pregnancy.

    Every pregnancy has its own. `totals` are the ones stored on this pregnancy, see obstetric_totals. `recorded` only
    counts the pregnancies in the system, which can be fewer. The number of this pregnancy is also how many she has had.
    """
    earlier = list(
        pregnancy.mother.pregnancies.filter(pregnancy_no__lt=pregnancy.pregnancy_no)
        .select_related("registration", "delivery__facility", "delivery__attendant_worker")
        .prefetch_related("delivery__babies")
        .order_by("pregnancy_no")
    )
    known = {past.pregnancy_no for past in earlier if how_it_ended(past)}
    return {
        "totals": {"pregnancies": pregnancy.pregnancy_no, **obstetric_totals(earlier, pregnancy)},
        "recorded": recorded_totals(earlier),
        "not_recorded": [no for no in range(1, pregnancy.pregnancy_no) if no not in known],
        "previous_pregnancies": earlier,
    }


def obstetric_summary(pregnancy):
    """Only the totals at the top of that page."""
    return obstetric_history(pregnancy)["totals"]


def coc_card(registration):
    """Pregnancy side of the Continuum of Care card (guide p.10)."""
    visits = registration.visits.all()
    routine = visits.filter(visit_type="routine").order_by("visit_date")
    first = routine.first()
    done = LabResult.objects.filter(registration=registration).exclude(option=None, numeric_value=None)
    return {
        "anc_visits": routine.count(),
        "anc1_by_12_weeks": bool(first and by_12_weeks(first)),
        "ipt_doses": visits.filter(ipt_sp_given=True).count(),
        "td_doses": registration.pregnancy.mother.td_vaccinations.count(),
        "hb_tests": done.filter(test__code="HB").count(),
        "hiv_tests": done.filter(test__code="HIV").count(),
    }


def with_latest_hb(nutrition_records):
    """Add hb_value and hb_sampled_on: the latest haemoglobin up to the visit."""
    results = LabResult.objects.filter(
        registration=OuterRef("visit__registration"),
        test__code="HB",
        numeric_value__isnull=False,
        sampled_on__lte=OuterRef("visit__visit_date"),
    ).order_by("-sampled_on")
    return nutrition_records.annotate(
        hb_value=Subquery(results.values("numeric_value")[:1]),
        hb_sampled_on=Subquery(results.values("sampled_on")[:1]),
    )


def hb_category(hb):
    """Class of a haemoglobin value (guide p.23)."""
    return "normal" if hb >= 11 else "moderate_anaemia" if hb >= 7 else "severe_anaemia"
