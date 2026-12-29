"""The alerts of alerts.py as the mother reads them: the same rules, in words for her.

HIV is not named here, because these stand at the top of her screen and a phone is often shared. The result itself is
among her lab results, as 279 or 280, like in the paper book. Have the wording checked by a midwife before real use.
"""

from .alerts import HIGH, REFER, mother_alerts

TELL = "Make sure your midwife knows about this."
PRESSURE = "This can be dangerous for you and your baby."

# title for staff: (title for her, what it means). Without a meaning, she reads what was written down.
WORDS = {
    "Possible pre-eclampsia": ("High blood pressure and protein in your urine", f"Together these can be a sign of pre-eclampsia. {PRESSURE}"),
    "Severe high blood pressure": ("Very high blood pressure", PRESSURE),
    "High blood pressure": ("High blood pressure", PRESSURE),
    "High blood pressure earlier in this pregnancy": ("Your blood pressure was high before", "It was lower at the last check. Have it checked at every visit."),
    "Protein in the urine": ("Protein in your urine", "This can be a sign of a problem with your blood pressure or kidneys."),
    "Protein in the urine earlier in this pregnancy": ("There was protein in your urine before", "It was gone at the last test. Have it tested at every visit."),
    "Sugar in the urine": ("Sugar in your urine", "Ask your midwife if you need a test for diabetes."),
    "No fetal heartbeat recorded": ("Your baby's heartbeat needs to be checked", "It was not found at your last check."),
    "Abnormal fetal heart rate": ("Your baby's heartbeat needs to be checked", "It was faster or slower than usual."),
    "Possible danger sign at the last visit": ("A possible danger sign at your last visit", None),
    "Past 41 weeks": ("Your baby is late", "Your due date has passed. If your baby is already born, tell the health facility."),
    "Obese": ("Your weight at the first visit was high", "Ask your midwife about food and exercise that are good for you."),
    "Underweight": ("Your weight at the first visit was low", "Ask your midwife about food that is good for you."),
    "Low placenta": ("Your placenta lies low", "Go to the health facility at once if you bleed."),
    "Abnormal amount of amniotic fluid": ("The amount of water around your baby is unusual", "This was seen on a scan."),
    "Abnormality on a scan": ("Something unusual on a scan", None),
    "Severe anaemia": ("Your blood is very low (severe anaemia)", "You need treatment."),
    "Anaemia": ("Your blood is low (anaemia)", "Take your iron and folic acid tablets, and have your blood tested again."),
    "Illness in the family": ("Illness in your family", None),
    "Drinks alcohol": ("Alcohol", "Alcohol can harm your baby. Your midwife can help you to stop."),
    "Smokes": ("Smoking", "Smoking can harm your baby. Your midwife can help you to stop."),
    "Young mother": ("You are a young mother", "Young mothers need some extra care."),
    "Older mother": ("You are 35 or older", "Mothers of 35 and older need some extra care."),
    "Problems in an earlier pregnancy": ("Problems in an earlier pregnancy", None),
    "Complications at an earlier delivery": ("Problems at an earlier birth", None),
    "Heavy blood loss at an earlier delivery": ("You lost much blood at an earlier birth", f"Plan to give birth in a health facility. {TELL}"),
    "Earlier caesarean section": ("An earlier birth by operation (caesarean)", f"Plan to give birth in a hospital. {TELL}"),
    "Earlier stillbirth": ("An earlier baby was stillborn", TELL),
    "Earlier baby died soon after birth": ("An earlier baby died soon after birth", TELL),
    "Earlier child has died": ("An earlier child has died", TELL),
    "Earlier preterm birth": ("An earlier baby came too soon", TELL),
    "Earlier small baby": ("An earlier baby was small", TELL),
    "Earlier large baby": ("An earlier baby was large", TELL),
    "Many births": ("You have given birth many times", "Plan to give birth in a health facility."),
    "Repeated miscarriages": ("You have had more than one miscarriage", TELL),
}  # fmt: skip
STAFF_ONLY = {"Under 16"}  # never on her phone
PRIVATE = {"HIV antibody abnormal", "HIV history"}


def dangers(mother):
    """What she should know: `now` in this pregnancy, `history` what asks for extra care."""
    found = []
    for alert in mother_alerts(mother)["alerts"]:
        title, value, unit = alert["title"], alert["value"], alert["unit"]
        if title in STAFF_ONLY:
            continue
        record, field = alert["record"], alert["field"]
        written = alert["detail"].replace(REFER, "").strip()
        if title in PRIVATE:
            title, text, value = "A lab result to talk about", "Ask your midwife about it when you are alone together.", ""
            record = field = None  # opens the list, without pointing at the HIV result in it
        elif title in WORDS:
            title, text = WORDS[title]
            text = written if text is None else text
        elif title.endswith(" abnormal"):
            title, text = f"{title.removesuffix(' abnormal')}: a result to talk about", written
        elif title.startswith("Baby lies "):
            title, text = "Your baby does not lie head down", "Ask your midwife where it is safe for you to give birth."
        else:
            title, text = title.replace("Examination, abnormal: ", "Seen at your examination: "), written or TELL
        found.append(
            {
                "level": "danger" if alert["level"] == HIGH else "watch",
                "group": alert["group"],
                "title": title,
                "value": value,
                "unit": unit,
                "text": text,
                "date": alert["date"],
                "pregnancy_no": alert["pregnancy_no"],
                "pregnancy": alert["pregnancy"],
                "section": alert["section"],
                "record": record,
                "field": field,
            }
        )
    return found
