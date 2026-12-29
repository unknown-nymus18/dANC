"""What a health worker should see at once when opening a mother.

Rules marked "guide" come from the MCH Record Book user guide. The other limits are common clinical ones and are set
here at the top. Have them confirmed against the national Safe Motherhood protocol before real use.

An alert is worked out from the records each time and never stored. No alerts does not mean that all is well, so
`not_checked` names what has not been measured or asked.
"""

import re

from django.utils import timezone

from . import services
from .limits import PROTECT_UNDER
from .models import ChecklistAnswer, LabResult
from .models.birth import BIRTH_OUTCOMES, DeliveryMode, Outcome, PresentHealth

HIGH = "high"  # act on it now
WATCH = "watch"  # keep in mind

SEVERE_BP = (160, 110)
HIGH_BP = (140, 90)
SEVERE_ANAEMIA = 7  # guide p.23
ANAEMIA = 11  # guide p.18
FETAL_HEART_RATE = (110, 160)
OVERDUE_DAYS = 287  # 41 weeks
PRESENTATION_FROM_DAYS = 252  # 36 weeks
YOUNG, OLDER = 18, 35  # under 18, and 35 or more
MANY_BIRTHS = 5
MISCARRIAGES = 2
PRETERM_WEEKS = 37
SMALL_BABY_KG, LARGE_BABY_KG = 2.5, 4
HEAVY_BLOOD_LOSS_ML = 500

POSITIVE = {"+", "++", "+++"}
NOTHING = {"", "-", "none", "nil", "no", "nad", "n/a", "na", "normal", "no abnormality detected", "no complications"}
SERIOUS_HISTORY = re.compile(
    r"\b(pph|aph|pih)\b|eclampsi|h(a)?emorrhage|hypertensi|ruptur|bleeding|obstructed|sepsis", re.IGNORECASE
)
DANGER_SIGNS = re.compile(  # guide p.19 names bleeding, contractions and oedema
    r"bleed|contraction|o?edema|swell|swollen|headache|blurr|convuls|seizure|fever|leak|not moving|reduced movement",
    re.IGNORECASE,
)
SERIOUS_ILLNESS = {"Hypertension", "Heart disease", "Sickle cell disease", "Diabetes", "Epilepsy", "TB"}

# Tests whose result stays true in a later pregnancy
LASTING_TESTS = {"RH", "SICKLING", "G6PD", "HIV", "HBSAG"}
HIGH_RESULTS = {("HIV", "279"), ("SYPHILIS", "positive"), ("MALARIA_BF", "positive"), ("HBSAG", "positive")}
HIGH_RESULTS |= {("SICKLING", code) for code in ("SS", "SC", "other_positive")}
REFER = "The guide says to refer her."


def says_something(text):
    return bool(text) and text.strip().lower().replace(".", "") not in NOTHING


def mother_alerts(mother):
    pregnancies = list(
        mother.pregnancies.select_related("registration", "delivery__facility")
        .prefetch_related("delivery__babies")
        .order_by("pregnancy_no")
    )
    # The one she is cared for now: her last pregnancy, as long as no ending is recorded
    last = pregnancies[-1] if pregnancies else None
    current = last if last and not hasattr(last, "delivery") else None
    found = Findings()
    if current and hasattr(current, "registration"):
        visits = list(current.registration.visits.order_by("-visit_date"))
        from_visits(found, current, visits)
        from_pregnancy(found, current)
        from_scans(found, current)
    elif current:
        found.not_checked.append("the pregnancy is not registered yet")
    from_labs(found, pregnancies, current)
    from_checklist(found, pregnancies, current)
    from_mother(found, mother, current)
    from_earlier(found, [p for p in pregnancies if p is not current], current)
    alerts = sorted(found.alerts, key=lambda a: (a["level"] != HIGH, a["group"] != "now"))
    return {"current_pregnancy": current and current.pk, "alerts": alerts, "not_checked": found.not_checked}


class Findings:
    def __init__(self):
        self.alerts = []
        self.not_checked = []

    def add(self, level, group, title, detail="", pregnancy=None, visit=None, day=None, value="", unit="", *, at):
        """`value` is the reading itself, so that it can stand out. `detail` does not repeat it.

        `at` is where it is written, so that a click can open it: (section, record, field). The section is the API path of
        the record, or "summary" or "history" for what is worked out. Record and field are None when there is not one.
        """
        section, record, field = at
        self.alerts.append(
            {
                "level": level,
                "group": group,
                "title": title,
                "value": str(value),
                "unit": unit,
                "detail": detail,
                "date": day or (visit and visit.visit_date),
                "pregnancy": pregnancy and pregnancy.pk,
                "pregnancy_no": pregnancy and pregnancy.pregnancy_no,
                "visit": visit and visit.pk,
                "section": section,
                "record": record,
                "field": field,
            }
        )


def from_visits(found, pregnancy, visits):
    def add(level, title, detail, visit, field, value="", unit=""):
        at = ("visits", visit.pk, field)
        found.add(level, "now", title, detail, pregnancy, visit, value=value, unit=unit, at=at)

    def pressure(visit):
        return f"{visit.bp_systolic}/{visit.bp_diastolic}"

    def reaches(visit, limit):
        return visit.bp_systolic >= limit[0] or visit.bp_diastolic >= limit[1]

    # Blood pressure and protein: the last reading, and an earlier abnormal one when the last is normal
    pressures = [v for v in visits if v.bp_systolic is not None]
    both = next((v for v in pressures if reaches(v, HIGH_BP) and v.urine_protein in POSITIVE), None)
    if both:
        detail = f"{pressure(both)} mmHg and protein {both.urine_protein} at the same visit."
        add(HIGH, "Possible pre-eclampsia", detail, both, "bp_systolic")
    if not pressures:
        found.not_checked.append("blood pressure")
    else:
        latest = pressures[0]
        if reaches(latest, SEVERE_BP):
            add(HIGH, "Severe high blood pressure", "", latest, "bp_systolic", pressure(latest), "mmHg")
        elif reaches(latest, HIGH_BP):
            add(HIGH, "High blood pressure", "", latest, "bp_systolic", pressure(latest), "mmHg")
        else:
            before = next((v for v in pressures if reaches(v, HIGH_BP)), None)
            if before:
                detail = f"{pressure(latest)} at the last reading."
                title = "High blood pressure earlier in this pregnancy"
                add(WATCH, title, detail, before, "bp_systolic", pressure(before), "mmHg")
    proteins = [v for v in visits if v.urine_protein]
    if not proteins:
        found.not_checked.append("urine protein")
    else:
        latest = proteins[0]
        if latest.urine_protein in POSITIVE:
            add(HIGH, "Protein in the urine", "", latest, "urine_protein", latest.urine_protein, "protein")
        else:
            before = next((v for v in proteins if v.urine_protein in POSITIVE), None)
            if before:
                detail = f"{latest.urine_protein.capitalize()} at the last test."
                title = "Protein in the urine earlier in this pregnancy"
                add(WATCH, title, detail, before, "urine_protein", before.urine_protein, "protein")

    sugar = next((v for v in visits if v.urine_sugar), None)
    if sugar and sugar.urine_sugar in POSITIVE:
        add(WATCH, "Sugar in the urine", "", sugar, "urine_sugar", sugar.urine_sugar, "sugar")
    heart = next((v for v in visits if v.fetal_heart_rate is not None), None)
    low, high = FETAL_HEART_RATE
    if heart and not low <= heart.fetal_heart_rate <= high:
        title = "No fetal heartbeat recorded" if heart.fetal_heart_rate == 0 else "Abnormal fetal heart rate"
        detail = f"Normal is {low} to {high}."
        add(HIGH, title, detail, heart, "fetal_heart_rate", heart.fetal_heart_rate, "beats/min")
    if visits and visits[0].complaints_remarks and DANGER_SIGNS.search(visits[0].complaints_remarks):
        remarks = visits[0].complaints_remarks
        add(HIGH, "Possible danger sign at the last visit", remarks, visits[0], "complaints_remarks")


def from_pregnancy(found, pregnancy):
    registration = pregnancy.registration
    today = timezone.localdate()
    days = registration.gestation_days_on(today)
    if days is None:
        found.not_checked.append("due date")
    elif days >= OVERDUE_DAYS:
        detail = "She was due on this date and no birth is recorded."
        day, weeks = registration.edd, days // 7
        at = ("summary", None, "edd")
        found.add(HIGH, "now", "Past 41 weeks", detail, pregnancy, day=day, value=weeks, unit="weeks", at=at)
    bmi = services.booking_bmi(registration)
    if bmi and bmi["category"] in ("obese", "underweight"):
        detail = "At the first visit." + (f" {REFER}" if bmi["category"] == "obese" else "")
        at = ("summary", None, "booking_bmi")
        found.add(WATCH, "now", bmi["category"].capitalize(), detail, pregnancy, value=bmi["bmi"], unit="BMI", at=at)


def from_scans(found, pregnancy):
    registration = pregnancy.registration
    scans = list(registration.ultrasoundscans.order_by("-scanned_on"))

    def add(level, title, detail, scan):
        found.add(level, "now", title, detail, pregnancy, day=scan.scanned_on, at=("scans", scan.pk, None))

    placenta = next((s for s in scans if s.placenta_location), None)
    if placenta and placenta.placenta_location == "low":
        add(HIGH, "Low placenta", "On the last scan that shows it.", placenta)
    fluid = next((s for s in scans if s.amniotic_fluid), None)
    if fluid and fluid.amniotic_fluid == "abnormal":
        add(HIGH, "Abnormal amount of amniotic fluid", "On the last scan that shows it.", fluid)
    for scan in scans:
        if says_something(scan.abnormality):
            add(HIGH, "Abnormality on a scan", scan.abnormality, scan)

    # The baby still turns before 36 weeks
    seen = [(s.scanned_on, s.presentation, None, ("scans", s.pk, None)) for s in scans if s.presentation]
    visits = registration.visits.exclude(presentation=None)
    seen += [(v.visit_date, v.presentation, v, ("visits", v.pk, "presentation")) for v in visits]
    if seen:
        day, presentation, visit, at = max(seen, key=lambda entry: entry[0])
        days = registration.gestation_days_on(day)
        if presentation != "cephalic" and days is not None and days >= PRESENTATION_FROM_DAYS:
            title, weeks = f"Baby lies {presentation}", days // 7
            found.add(HIGH, "now", title, "", pregnancy, visit, day, value=weeks, unit="weeks", at=at)


def from_labs(found, pregnancies, current):
    results = LabResult.objects.filter(registration__pregnancy__in=pregnancies).select_related("test", "option")
    latest = {}
    for result in results.order_by("sampled_on", "pk"):
        if result.is_pending:
            continue
        if (current and result.registration_id == current.pk) or result.test.code in LASTING_TESTS:
            latest[result.test.code] = result
    if current and hasattr(current, "registration"):
        for code, name in [("HB", "haemoglobin"), ("HIV", "HIV test"), ("SYPHILIS", "syphilis test"), ("RH", "Rh type")]:
            result = latest.get(code)
            if result is None or (code == "HIV" and result.registration_id != current.pk and not result.is_abnormal):
                found.not_checked.append(name)
    numbers = {p.pk: p for p in pregnancies}
    for code, result in latest.items():
        pregnancy = numbers[result.registration_id]
        group = "now" if pregnancy is current else "history"
        at = ("lab-results", result.pk, None)
        if code == "HB":
            hb = {"day": result.sampled_on, "value": f"{result.numeric_value.normalize():f}", "unit": "g/dl", "at": at}
            if result.numeric_value < SEVERE_ANAEMIA:
                found.add(HIGH, group, "Severe anaemia", REFER, pregnancy, **hb)
            elif result.numeric_value < ANAEMIA:
                detail = "The guide says to treat it and see her again in 2 weeks."
                found.add(WATCH, group, "Anaemia", detail, pregnancy, **hb)
        elif result.is_abnormal:
            outcome = result.option.option_code if result.option else f"{result.numeric_value} {result.test.unit or ''}"
            level = HIGH if (code, outcome) in HIGH_RESULTS else WATCH
            parts = [result.details if says_something(result.details) else ""]
            parts.append(REFER if code in ("SICKLING", "MALARIA_BF") else "")
            detail = " ".join(part for part in parts if part)
            shown = outcome.replace("_", " ").strip()
            title = f"{result.test.name} abnormal"
            found.add(level, group, title, detail, pregnancy, day=result.sampled_on, value=shown, at=at)


def from_checklist(found, pregnancies, current):
    registered = [p for p in pregnancies if hasattr(p, "registration")]
    answers = ChecklistAnswer.objects.filter(registration__pregnancy__in=registered).select_related("item")
    by_pregnancy = {}
    for answer in answers.order_by("item"):
        by_pregnancy.setdefault(answer.registration_id, []).append(answer)
    if current in registered and current.pk not in by_pregnancy:
        found.not_checked.append("first-visit history and examination")
    source = next((p for p in reversed(registered) if p.pk in by_pregnancy), None)
    if source is None:
        return
    where = "" if source is current else f"Answered in pregnancy {source.pregnancy_no}."
    known = {alert["title"] for alert in found.alerts}
    family = []
    for answer in by_pregnancy[source.pk]:
        name, category = answer.item.name, answer.item.category
        if not answer.is_flagged:
            continue
        detail = " ".join(part for part in [answer.details, where] if part)
        at = ("checklist-answers", answer.pk, None)
        if category == "family_history":
            family.append((f"{name} ({answer.details})" if answer.details else name, at))
        elif category == "physical_exam":
            if source is current:  # an old examination says nothing about today
                found.add(WATCH, "now", f"Examination, abnormal: {name}", detail, source, at=at)
        elif name == "HIV infection":
            if "HIV antibody abnormal" not in known:
                found.add(HIGH, "history", "HIV history", where, source, value="279", at=at)
        else:
            title = {"Alcohol": "Drinks alcohol", "Smoking": "Smokes"}.get(name, name)
            found.add(HIGH if name in SERIOUS_ILLNESS else WATCH, "history", title, detail, source, at=at)
    if family:
        detail = " ".join(part for part in [", ".join(name for name, _ in family) + ".", where] if part)
        found.add(WATCH, "history", "Illness in the family", detail, source, at=family[0][1])  # opens at the first one


def from_mother(found, mother, current):
    if current is None:
        return
    if mother.age is None:
        found.not_checked.append("age")
    elif mother.age < PROTECT_UNDER:
        detail = "Follow the child protection procedure of your facility. She does not see this reminder."
        at = ("mothers", None, "age")
        found.add(WATCH, "now", "Under 16", detail, current, value=mother.age, unit="years old", at=at)
    if mother.age is not None and (mother.age < YOUNG or mother.age >= OLDER):
        title = "Young mother" if mother.age < YOUNG else "Older mother"
        found.add(WATCH, "history", title, value=mother.age, unit="years old", at=("mothers", None, "age"))


def from_earlier(found, earlier, current):
    for past in earlier:
        def add(level, title, detail="", past=past, value="", unit="", *, at):
            found.add(level, "history", title, detail, past, value=value, unit=unit, at=at)

        def in_delivery(field, past=past):
            return ("deliveries", past.pk, field)

        def in_baby(baby):
            return ("babies", baby.pk, None)

        if says_something(past.pregnancy_problems):
            level = HIGH if SERIOUS_HISTORY.search(past.pregnancy_problems) else WATCH
            at = ("pregnancies", past.pk, None)
            add(level, "Problems in an earlier pregnancy", past.pregnancy_problems, at=at)
        delivery = getattr(past, "delivery", None)
        if delivery is None:
            continue
        if says_something(delivery.complications):
            level = HIGH if SERIOUS_HISTORY.search(delivery.complications) else WATCH
            at = in_delivery("complications")
            add(level, "Complications at an earlier delivery", delivery.complications, at=at)
        if delivery.blood_loss_ml and delivery.blood_loss_ml >= HEAVY_BLOOD_LOSS_ML:
            lost, at = delivery.blood_loss_ml, in_delivery("blood_loss_ml")
            add(HIGH, "Heavy blood loss at an earlier delivery", value=lost, unit="ml", at=at)
        babies = list(delivery.babies.all())
        outcomes = {baby.outcome: baby for baby in reversed(babies)}  # the first baby with each outcome
        born = [baby for baby in babies if baby.outcome in BIRTH_OUTCOMES]
        caesarean = next((baby for baby in babies if baby.delivery_mode == DeliveryMode.CAESAREAN), None)
        if caesarean:
            add(HIGH, "Earlier caesarean section", at=in_baby(caesarean))
        if Outcome.STILLBIRTH in outcomes:
            add(HIGH, "Earlier stillbirth", at=in_baby(outcomes[Outcome.STILLBIRTH]))
        if Outcome.EARLY_NEONATAL_DEATH in outcomes:
            add(HIGH, "Earlier baby died soon after birth", at=in_baby(outcomes[Outcome.EARLY_NEONATAL_DEATH]))
        else:
            alive_at_birth = [baby for baby in born if baby.outcome == Outcome.LIVE_BIRTH]
            died = next((baby for baby in alive_at_birth if baby.present_health == PresentHealth.DIED), None)
            if died:
                add(WATCH, "Earlier child has died", at=in_baby(died))
        weeks = delivery.gestation_weeks
        if born and weeks is not None and weeks < PRETERM_WEEKS:
            add(WATCH, "Earlier preterm birth", value=weeks, unit="weeks", at=in_delivery("gestation_weeks"))
        for baby in born:
            weight = baby.birth_weight_kg
            if weight is not None and (weight < SMALL_BABY_KG or weight >= LARGE_BABY_KG):
                title = "Earlier small baby" if weight < SMALL_BABY_KG else "Earlier large baby"
                add(WATCH, title, value=f"{weight.normalize():f}", unit="kg", at=in_baby(baby))
    # The higher one, in case a stored total was not updated
    totals, recorded = services.obstetric_totals(earlier, current), services.recorded_totals(earlier)
    births, miscarriages = (max(totals[name], recorded[name]) for name in ("births", "spontaneous_abortions"))
    if births >= MANY_BIRTHS:
        found.add(HIGH, "history", "Many births", value=births, unit="births", at=("history", None, None))
    if miscarriages >= MISCARRIAGES:
        at = ("history", None, None)
        found.add(HIGH, "history", "Repeated miscarriages", value=miscarriages, unit="miscarriages", at=at)
    if current:
        known = {p.pregnancy_no for p in earlier if hasattr(p, "delivery") and p.delivery.babies.all()}
        gaps = [str(no) for no in range(1, current.pregnancy_no) if no not in known]
        if gaps:
            found.not_checked.append(f"how pregnancy {', '.join(gaps)} ended")
