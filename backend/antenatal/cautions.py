"""What is unusual about a record but can be true. The API saves it only with a reason, see RecordSerializer.

What can never be true is refused by the models themselves, in clean(). The limits are in limits.py.
"""

from . import limits
from .models import AncVisit, LabResult, Mother, TdVaccination


def cautions(record, mothers=None):
    """`mothers` are the ones to compare a new mother with. A person must not learn here whom other facilities know."""
    if isinstance(record, Mother):
        return _mother(record, Mother.objects.all() if mothers is None else mothers)
    check = {AncVisit: _visit, TdVaccination: _dose}.get(type(record))
    return check(record) if check else []


def latest_result(mother_id, code):
    """The option of her last coded result for a test, in any pregnancy, or None."""
    results = LabResult.objects.filter(registration__pregnancy__mother=mother_id, test__code=code, option__isnull=False)
    result = results.select_related("option").order_by("sampled_on", "pk").last()
    return result and result.option.option_code


def _mother(mother, mothers):
    found = []
    age = mother.age
    if age is not None and not limits.CHECK_AGE_UNDER <= age <= limits.CHECK_AGE_OVER:
        found.append(f"With this date of birth she is {age} years old. Check the date.")
    if mother.date_of_birth and mother.full_name:
        same = mothers.filter(full_name__iexact=mother.full_name.strip(), date_of_birth=mother.date_of_birth)
        if same.exclude(pk=mother.pk).exists():
            found.append("A mother with this name and date of birth is already recorded. Is this the same person? Search for her first.")
    return found


def _visit(visit):
    found = []
    registration, weeks = visit.registration, visit.gestation_weeks

    def too_early(what, limit):
        if weeks is None:
            found.append(f"{what}: the due date is unknown. Make sure that she is at least {limit} weeks pregnant.")
        elif weeks < limit:
            found.append(f"{what}: she is {weeks} weeks pregnant on this date. It is normally given from {limit} weeks.")

    if visit.dewormer_given:
        too_early("Deworming", limits.DEWORMING_FROM_WEEKS)
    if not visit.ipt_sp_given:
        return found
    too_early("IPTp", limits.IPT_FROM_WEEKS)
    others = registration.visits.filter(ipt_sp_given=True).exclude(pk=visit.pk).values_list("visit_date", flat=True)
    gaps = [(abs((visit.visit_date - day).days), day) for day in others]
    if gaps and min(gaps)[0] < limits.IPT_GAP_DAYS:
        days, day = min(gaps)
        found.append(f"IPTp: only {days} days from the dose of {day}. Doses are normally at least {limits.IPT_GAP_DAYS // 7} weeks apart.")
    mother = registration.pregnancy.mother_id
    g6pd = latest_result(mother, "G6PD")
    if g6pd in ("partial_defect", "full_defect"):
        found.append(f"IPTp: her G6PD result is {g6pd.replace('_', ' ')}. SP may be dangerous for her. Ask a doctor first.")
    if registration.on_co_trimoxazole:
        found.append("IPTp: she takes co-trimoxazole. SP is normally not given with it.")
    elif registration.on_co_trimoxazole is None and latest_result(mother, "HIV") == "279":
        found.append("IPTp: her HIV result is 279, and it is not recorded whether she takes co-trimoxazole. SP is normally not given with it.")
    return found


def _dose(dose):
    known = set(TdVaccination.objects.filter(pregnancy=dose.pregnancy_id).exclude(pk=dose.pk).values_list("dose_no", flat=True))
    missing = [str(number) for number in range(1, dose.dose_no) if number not in known]
    if not missing:
        return []
    return [f"Not recorded in this pregnancy yet: dose {' and '.join(missing)}. Add an earlier dose first, also when its date is unknown."]
