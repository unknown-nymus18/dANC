"""Fill the reference lists from the MCH Record Book user guide (September 2021)."""

from django.db import migrations

CHECKLIST = {
    "medical_surgical": [
        "Hypertension", "Heart disease", "Sickle cell disease", "Diabetes", "Epilepsy", "HIV infection", "Asthma",
        "Respiratory disease", "TB", "Mental illness", "Previous surgery", "Allergies (drug/food)",
        "Medication history", "Other",
    ],
    "social_risk": ["Alcohol", "Smoking"],
    "family_history": [
        "Hypertension", "Heart disease", "Sickle cell disease", "Diabetes", "Multiple pregnancies", "Birth defects",
        "Mental health disorder", "Other",
    ],
    "physical_exam": ["General condition", "Face", "Head & neck", "Breasts", "Abdomen", "Heart", "Lung", "Other"],
}  # fmt: skip

NEG_POS = [("negative", False), ("positive", True)]
RE = [("nad", False), ("abnormal", True)]

# code, name, options as (code, is_abnormal)
CODED_TESTS = [
    ("BLOOD_GROUP", "Blood group", [("A", False), ("B", False), ("O", False), ("AB", False)]),
    ("RH", "Rh typing", [("positive", False), ("negative", True)]),
    ("HBSAG", "HBsAg", NEG_POS),
    ("SICKLING", "Sickling",
     [("negative", False), ("AS", True), ("SS", True), ("SC", True), ("AC", True), ("other_positive", True)]),
    ("G6PD", "G6PD", [("no_defect", False), ("partial_defect", True), ("full_defect", True)]),
    ("SYPHILIS", "VDRL/Syphilis", NEG_POS),
    ("HIV", "HIV antibody", [("280", False), ("279", True)]),
    ("MALARIA_BF", "BF for malaria", NEG_POS),
    ("URINE_RE", "Urine RE", RE),
    ("STOOL_RE", "Stool RE", RE),
]  # fmt: skip

# topic, trimesters
TOPICS = [
    ("How to use the MCH Record Book", [1]),
    ("Importance of CoC, how to use CoC card", [1]),
    ("Purpose of antenatal care", [1]),
    ("Diet and nutrition / anaemia / IFA supplementation", [1, 2, 3]),
    ("Malaria prevention", [1]),
    ("Rest and exercise", [1]),
    ("Personal hygiene", [1]),
    ("Mother to child transmission of HIV", [1]),
    ("Danger signs in pregnancy", [1]),
    ("Drugs and substance abuse", [1]),
    ("Pregnancy induced hypertension", [2]),
    ("Sexual activity and safe sex", [2]),
    ("Birth preparedness, complication readiness and support person", [2]),
    ("Signs for labour and progress of delivery", [3]),
    ("Neonatal care and danger signs in newborn", [3]),
    ("Immunization schedule for baby", [3]),
    ("Importance of postnatal care", [3]),
    ("Breastfeeding and breast care", [3]),
]

BMI = [("underweight", 0, "12.5", 18), ("normal", "18.5", "11.5", 16), ("overweight", 25, 7, "11.5"), ("obese", 30, 5, 9)]


def load(apps, schema_editor):
    def model(name):
        return apps.get_model("antenatal", name).objects

    for category, names in CHECKLIST.items():
        for name in names:
            model("ChecklistItem").create(category=category, name=name)
    for code, name, options in CODED_TESTS:
        test = model("LabTest").create(code=code, name=name, result_type="coded")
        for option, is_abnormal in options:
            model("LabTestOption").create(test=test, option_code=option, is_abnormal=is_abnormal)
    model("LabTest").create(code="HB", name="Haemoglobin", result_type="numeric", unit="g/dl", lower_limit=11)
    for name, trimesters in TOPICS:
        topic = model("CounsellingTopic").create(name=name)
        for trimester in trimesters:
            model("CounsellingTopicTrimester").create(topic=topic, trimester=trimester)
    for name, bmi_from, min_gain, max_gain in BMI:
        model("BmiCategory").create(name=name, bmi_from=bmi_from, min_gain_kg=min_gain, max_gain_kg=max_gain)


class Migration(migrations.Migration):
    dependencies = [("antenatal", "0001_initial")]
    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
