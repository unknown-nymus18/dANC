"""Values the book asks for that are worked out from the records, never stored."""

from decimal import ROUND_HALF_UP, Decimal

from django.db.models import OuterRef, Subquery

from .models import BmiCategory, LabResult
from .models.birth import BIRTH_OUTCOMES, Outcome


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


def obstetric_summary(pregnancy):
    """Totals at the top of the Obstetric History (guide p.13). Twins count as one birth."""
    earlier = pregnancy.mother.pregnancies.filter(pregnancy_no__lt=pregnancy.pregnancy_no).prefetch_related(
        "delivery__babies"
    )
    totals = {"pregnancies": len(earlier) + 1, "births": 0, "spontaneous_abortions": 0, "induced_abortions": 0}
    for past in earlier:
        delivery = getattr(past, "delivery", None)
        outcomes = {baby.outcome for baby in delivery.babies.all()} if delivery else set()
        if outcomes & set(BIRTH_OUTCOMES):
            totals["births"] += 1
        elif Outcome.MISCARRIAGE in outcomes:
            totals["spontaneous_abortions"] += 1
        elif Outcome.INDUCED_ABORTION in outcomes:
            totals["induced_abortions"] += 1
    return totals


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
