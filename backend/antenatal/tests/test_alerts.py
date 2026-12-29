"""The alerts a health worker sees when opening a mother."""

from datetime import timedelta

from django.contrib.auth.models import Permission
from django.utils import timezone

from antenatal import models as m

from .test_api import ApiTestCase


class AlertsTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.start = self.today - timedelta(weeks=38)
        self.mother, self.current = self.register(
            book_issued_on=str(self.day(8)), lmp_date=str(self.start), height_cm="160"
        )
        m.Mother.objects.filter(pk=self.mother).update(date_of_birth=self.today - timedelta(days=365 * 25))
        m.Pregnancy.objects.filter(pk=self.current).update(pregnancy_no=1)

    def day(self, weeks):
        return self.start + timedelta(weeks=weeks)

    def alerts(self):
        self.reply = self.get(f"mothers/{self.mother}/alerts")
        return {alert["title"]: alert for alert in self.reply["alerts"]}

    def place(self, alert):
        return alert["section"], alert["record"], alert["field"]

    def seen(self, weeks, **values):
        return self.visit(self.current, str(self.day(weeks)), **values)["id"]

    def lab(self, code, weeks=10, option=None, value=None):
        test = m.LabTest.objects.get(code=code)
        data = {"registration": self.current, "test": test.pk, "sampled_on": str(self.day(weeks))}
        if option:
            data["option"] = test.options.get(option_code=option).pk
        if value:
            data["numeric_value"] = value
        self.post("lab-results", data)

    def past(self, number, baby=None, **extra):
        self.post(f"pregnancies/{self.current}/history", {"pregnancy_no": number, "babies": [baby or {"outcome": "live_birth"}], **extra})

    def test_all_well(self):
        self.seen(8, weight_kg="60", bp_systolic=110, bp_diastolic=70, urine_protein="negative", urine_sugar="negative", fetal_heart_rate=140)
        self.lab("HB", value="12")
        self.lab("HIV", option="280")
        self.lab("SYPHILIS", option="negative")
        self.lab("RH", option="positive")
        item = m.ChecklistItem.objects.first().pk
        self.post("checklist-answers", {"registration": self.current, "item": item, "is_flagged": False})
        self.assertEqual(self.alerts(), {})
        self.assertEqual(self.reply["not_checked"], [])

    def test_nothing_measured_is_not_all_well(self):
        self.assertEqual(self.alerts(), {})
        for name in ["blood pressure", "urine protein", "haemoglobin", "HIV test", "first-visit history and examination"]:
            self.assertIn(name, self.reply["not_checked"])

    def test_protein_and_blood_pressure(self):
        visit = self.seen(30, bp_systolic=150, bp_diastolic=85, urine_protein="++")
        found = self.alerts()
        self.assertEqual(set(found), {"High blood pressure", "Protein in the urine", "Possible pre-eclampsia"})
        self.assertEqual({a["level"] for a in found.values()}, {"high"})
        self.assertEqual((found["Protein in the urine"]["visit"], found["Protein in the urine"]["value"]), (visit, "++"))
        self.assertEqual((found["High blood pressure"]["value"], found["High blood pressure"]["unit"]), ("150/85", "mmHg"))
        self.assertEqual(self.place(found["High blood pressure"]), ("visits", visit, "bp_systolic"))
        # Normal later on: still shown, as something to watch, and the two together stay serious
        self.seen(32, bp_systolic=120, bp_diastolic=80, urine_protein="negative")
        found = self.alerts()
        self.assertEqual(found["High blood pressure earlier in this pregnancy"]["level"], "watch")
        self.assertEqual(found["Protein in the urine earlier in this pregnancy"]["level"], "watch")
        self.assertIn("Possible pre-eclampsia", found)
        self.seen(33, bp_systolic=130, bp_diastolic=110)
        self.assertIn("Severe high blood pressure", self.alerts())

    def test_a_trace_of_protein_is_no_alert(self):
        self.seen(30, urine_protein="trace")
        self.assertEqual(self.alerts(), {})

    def test_anaemia_follows_the_last_result(self):
        for weeks, value, expected in [(10, "6.9", "Severe anaemia"), (20, "7.0", "Anaemia"), (30, "10.9", "Anaemia"), (36, "11.0", None)]:
            self.lab("HB", weeks, value=value)
            self.assertEqual(list(self.alerts()), [expected] if expected else [])

    def test_lab_results(self):
        self.lab("RH", option="negative")
        self.lab("SICKLING", option="SS")
        self.lab("MALARIA_BF", option="positive")
        self.lab("HIV", option="279")
        found = self.alerts()
        self.assertEqual(found["Rh typing abnormal"]["level"], "watch")
        self.assertEqual(found["Sickling abnormal"]["level"], "high")
        self.assertIn("refer", found["BF for malaria abnormal"]["detail"])
        self.assertEqual(found["HIV antibody abnormal"]["value"], "279")  # the book's code, never the word
        self.lab("MALARIA_BF", 12, option="negative")
        self.assertNotIn("BF for malaria abnormal", self.alerts())

    def test_baby_and_scans(self):
        self.seen(34, presentation="breech", fetal_heart_rate=100, complaints_remarks="Some bleeding since Monday")
        found = self.alerts()
        self.assertEqual(set(found), {"Abnormal fetal heart rate", "Possible danger sign at the last visit"})
        self.seen(37, presentation="breech", fetal_heart_rate=140, complaints_remarks="Feels well")
        scan = {"registration": self.current, "scanned_on": str(self.day(20)), "placenta_location": "low", "abnormality": "N.A.D."}
        self.post("scans", scan)
        self.assertEqual(set(self.alerts()), {"Baby lies breech", "Low placenta"})

    def test_overdue(self):
        m.AntenatalRegistration.objects.update(lmp_date=self.today - timedelta(days=286))
        self.assertEqual(self.alerts(), {})
        m.AntenatalRegistration.objects.update(lmp_date=self.today - timedelta(days=287))
        self.assertIn("Past 41 weeks", self.alerts())

    def test_risky_history(self):
        self.past(1, {"outcome": "stillbirth", "delivery_mode": "caesarean", "birth_weight_kg": "2.1"}, pregnancy_problems="PIH", delivery={"reported_gestation_weeks": 34, "complications": "None"})
        self.past(2, {"outcome": "miscarriage"})
        self.past(3, {"outcome": "miscarriage"})
        found = self.alerts()
        self.assertEqual(
            set(found),
            {"Earlier caesarean section", "Earlier stillbirth", "Earlier small baby", "Earlier preterm birth", "Problems in an earlier pregnancy", "Repeated miscarriages"},
        )
        self.assertEqual(found["Problems in an earlier pregnancy"]["level"], "high")
        small = found["Earlier small baby"]
        self.assertEqual((small["value"], small["unit"], small["pregnancy_no"]), ("2.1", "kg", 1))
        baby = m.Baby.objects.get(outcome="stillbirth")
        self.assertEqual(self.place(small), ("babies", baby.pk, None))
        self.assertEqual(self.place(found["Earlier stillbirth"]), ("babies", baby.pk, None))
        self.assertEqual(self.place(found["Earlier preterm birth"]), ("deliveries", baby.delivery_id, "gestation_weeks"))
        self.assertEqual(self.place(found["Problems in an earlier pregnancy"]), ("pregnancies", baby.delivery_id, None))
        self.assertEqual(self.place(found["Repeated miscarriages"]), ("history", None, None))
        levels = [alert["level"] for alert in self.reply["alerts"]]
        self.assertEqual(levels, sorted(levels))  # high before watch

    def test_many_births(self):
        for number in range(1, 6):
            self.past(number)
        self.assertEqual(list(self.alerts()), ["Many births"])

    def test_checklist_and_age(self):
        m.Mother.objects.filter(pk=self.mother).update(date_of_birth=self.today - timedelta(days=365 * 17))
        for category, name, details in [("medical_surgical", "Diabetes", None), ("medical_surgical", "HIV infection", None), ("social_risk", "Smoking", "5 a day"), ("family_history", "Hypertension", None)]:
            item = m.ChecklistItem.objects.get(category=category, name=name).pk
            self.post("checklist-answers", {"registration": self.current, "item": item, "is_flagged": True, "details": details})
        found = self.alerts()
        self.assertEqual(set(found), {"Diabetes", "HIV history", "Smokes", "Illness in the family", "Young mother"})
        self.assertEqual((found["Diabetes"]["level"], found["Smokes"]["detail"]), ("high", "5 a day"))
        answer = m.ChecklistAnswer.objects.get(item__name="Diabetes")
        self.assertEqual(self.place(found["Diabetes"]), ("checklist-answers", answer.pk, None))
        self.assertEqual(self.place(found["Young mother"]), ("mothers", None, "age"))

    def test_what_carries_over_to_the_next_pregnancy(self):
        self.seen(30, bp_systolic=170, bp_diastolic=100, urine_protein="+++")
        self.lab("HB", value="6")
        self.lab("RH", option="negative")
        item = m.ChecklistItem.objects.get(category="medical_surgical", name="Epilepsy").pk
        self.post("checklist-answers", {"registration": self.current, "item": item, "is_flagged": True})
        self.post("deliveries", {"pregnancy": self.current, "blood_loss_ml": 900})
        self.post("babies", {"delivery": self.current, "outcome": "live_birth"})
        self.post("pregnancies", {"mother": self.mother, "pregnancy_no": 2})
        found = self.alerts()
        self.assertEqual(set(found), {"Rh typing abnormal", "Epilepsy", "Heavy blood loss at an earlier delivery"})
        self.assertEqual({a["group"] for a in found.values()}, {"history"})

    def test_mother_without_pregnancies(self):
        mother = self.post("mothers", {"full_name": "Esi"})["id"]
        self.assertEqual(self.get(f"mothers/{mother}/alerts"), {"current_pregnancy": None, "alerts": [], "not_checked": []})

    def test_needs_permission_to_read_all_of_it(self):
        self.user.groups.get().permissions.remove(Permission.objects.get(codename="view_labresult"))
        self.client.force_authenticate(type(self.user).objects.get(pk=self.user.pk))
        self.assertEqual(self.client.get(f"/api/mothers/{self.mother}/alerts/").status_code, 403)
