"""What is refused because it cannot be true, and what is saved only with a reason because it is unusual."""

from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditEntry, MotherToken
from antenatal import models as m

from .test_api import ApiTestCase


class CautionsTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.mother, self.pregnancy = self.register()  # last period on 2016-03-20: 16 weeks on 2016-07-10

    def send(self, path, data, method="post", **extra):
        return getattr(self.client, method)(f"/api/{path}/", {**data, **extra}, format="json")

    def cautions(self, path, data, method="post"):
        reply = self.send(path, data, method)
        self.assertEqual((reply.status_code, list(reply.data)), (400, ["cautions"]), reply.data)
        return reply.data["cautions"]

    def seen(self, day, **values):
        return {"registration": self.pregnancy, "visit_date": day, "facility": self.facility.pk, **values}

    def result(self, code, option, day="2016-05-17"):
        test = m.LabTest.objects.get(code=code)
        option = test.options.get(option_code=option)
        m.LabResult.objects.create(registration_id=self.pregnancy, test=test, option=option, sampled_on=day)

    def test_saved_only_with_a_reason(self):
        early = self.seen("2016-07-09", ipt_sp_given=True)
        [text] = self.cautions("visits", early)
        self.assertIn("15 weeks", text)
        for answer in (
            {"caution_reason": "Doctor's order"},
            {"confirmed_cautions": [text]},
            {"confirmed_cautions": [text], "caution_reason": " "},
            {"confirmed_cautions": ["Something else"], "caution_reason": "Doctor's order"},
            {"confirmed_cautions": text, "caution_reason": "Doctor's order"},
        ):
            self.assertEqual(self.send("visits", early, **answer).status_code, 400, answer)
        self.assertEqual(m.AncVisit.objects.count(), 0)
        reply = self.send("visits", early, confirmed_cautions=[text], caution_reason="Doctor's order")
        self.assertEqual(reply.status_code, 201)
        entry = AuditEntry.objects.get(action="confirm")
        self.assertEqual((entry.table, entry.record_id, entry.user), ("anc_visit", str(reply.data["id"]), self.user))
        self.assertEqual(entry.changes, {"cautions": [None, [text]], "reason": [None, "Doctor's order"]})
        # An edit of something else does not ask again, a new caution does
        url = f"visits/{reply.data['id']}"
        self.assertEqual(self.send(url, {"weight_kg": "60"}, "patch").status_code, 200)
        self.assertEqual(len(self.cautions(url, {"dewormer_given": True}, "patch")), 1)

    def test_malaria_medicine(self):
        self.visit(self.pregnancy, "2016-07-10", ipt_sp_given=True, dewormer_given=True)
        self.visit(self.pregnancy, "2016-08-07", ipt_sp_given=True)  # 4 weeks later
        [text] = self.cautions("visits", self.seen("2016-09-03", ipt_sp_given=True))
        self.assertIn("27 days", text)
        self.visit(self.pregnancy, "2016-09-03")
        later = self.seen("2016-10-04", ipt_sp_given=True)
        self.result("G6PD", "no_defect")
        self.result("HIV", "280")
        self.result("G6PD", "full_defect", "2016-06-01")
        [text] = self.cautions("visits", later)
        self.assertIn("full defect", text)
        self.result("G6PD", "no_defect", "2016-06-02")
        self.result("HIV", "279", "2016-06-01")
        self.assertIn("not recorded", self.cautions("visits", later)[0])
        registration = m.AntenatalRegistration.objects.filter(pk=self.pregnancy)
        registration.update(on_co_trimoxazole=True)
        self.assertIn("she takes", self.cautions("visits", later)[0])
        self.assertEqual(
            self.get(f"registrations/{self.pregnancy}/summary")["malaria"], {"g6pd": "no_defect", "on_co_trimoxazole": True}
        )
        registration.update(on_co_trimoxazole=False)
        self.assertEqual(self.send("visits", later).status_code, 201)

    def test_unknown_due_date_is_mentioned(self):
        m.AntenatalRegistration.objects.update(lmp_date=None, edd_method=None)
        both = self.cautions("visits", self.seen("2016-09-01", ipt_sp_given=True, dewormer_given=True))
        self.assertEqual(["due date is unknown" in text for text in both], [True, True])

    def test_no_visit_after_the_birth(self):
        self.visit(self.pregnancy, "2016-12-10")
        self.post("deliveries", {"pregnancy": self.pregnancy})
        baby = {"delivery": self.pregnancy, "outcome": "live_birth"}
        self.assertIn("outcome_date", self.post("babies", {**baby, "outcome_date": "2016-12-09"}, 400))
        self.post("babies", {**baby, "outcome_date": "2016-12-20"})
        self.assertIn("visit_date", self.visit(self.pregnancy, "2016-12-21", expect=400))
        self.visit(self.pregnancy, "2016-12-20")

    def test_lab_results_fit_the_pregnancy(self):
        def sample(code, day, expect):
            test = m.LabTest.objects.get(code=code).pk
            return self.post("lab-results", {"registration": self.pregnancy, "test": test, "sampled_on": day}, expect)

        self.assertIn("sampled_on", sample("HB", "2016-03-19", 400))
        sample("HB", "2016-03-20", 201)
        for code in ("BLOOD_GROUP", "RH", "SICKLING", "G6PD"):  # these never change
            sample(code, "2010-01-01", 201)

    def test_doses_in_order(self):
        def dose(number, day=None):
            return {"pregnancy": self.pregnancy, "dose_no": number, "given_on": day}

        self.assertIn("dose 1 and 2", self.cautions("td-vaccinations", dose(3, "2016-06-01"))[0])
        self.post("td-vaccinations", dose(1))
        self.post("td-vaccinations", dose(2, "2016-06-01"))
        self.assertIn("given_on", self.post("td-vaccinations", dose(3, "2016-05-31"), 400))
        self.post("td-vaccinations", dose(3, "2016-07-01"))
        first = m.TdVaccination.objects.get(dose_no=1).pk
        self.assertIn("given_on", self.send(f"td-vaccinations/{first}", {"given_on": "2016-06-02"}, "patch").data)
        self.assertEqual(self.send(f"td-vaccinations/{first}", {"given_on": "2016-05-01"}, "patch").status_code, 200)

    def test_one_open_pregnancy(self):
        fourth = {"mother": self.mother, "pregnancy_no": 4}
        self.assertIn("pregnancy 3", str(self.post("pregnancies", fourth, 400)["pregnancy_no"]))
        self.post("pregnancies", {"mother": self.mother, "pregnancy_no": 1})  # an earlier one, still to be completed
        self.post("deliveries", {"pregnancy": self.pregnancy})  # nothing else is known
        self.post("deliveries", {"pregnancy": m.Pregnancy.objects.get(pregnancy_no=1).pk})
        self.post("pregnancies", fourth)

    def test_age_of_the_mother(self):
        def born(years):
            today = timezone.localdate()
            return {"full_name": f"Ama {years}", "date_of_birth": str(today - timedelta(days=int(365.25 * years) + 2))}

        for years in (2, 9):
            self.assertIn("date_of_birth", self.post("mothers", born(years), 400))
        for years in (10, 14, 51):
            self.assertIn(f"{years} years", self.cautions("mothers", born(years))[0])
        for years in (15, 50):
            self.post("mothers", born(years))

    def test_same_mother_twice(self):
        nancy = {"full_name": "nancy mensah", "date_of_birth": "1987-02-22"}
        [text] = self.cautions("mothers", nancy)
        self.assertNotIn("Nancy", text)
        self.post("mothers", {**nancy, "date_of_birth": "1987-02-23"})
        self.assertEqual(self.send(f"mothers/{self.mother}", {"occupation": "Trader"}, "patch").status_code, 200)

    def test_under_16_is_for_staff_only(self):
        today = timezone.localdate()
        m.Mother.objects.update(date_of_birth=today - timedelta(days=365 * 15), telephone="0200111222")
        self.assertIn("Under 16", [a["title"] for a in self.get(f"mothers/{self.mother}/alerts")["alerts"]])
        phone = APIClient()
        phone.credentials(HTTP_AUTHORIZATION=f"Mother {MotherToken.make(m.Mother.objects.get())[1]}")
        book = phone.get("/api/mother/book/").content.decode()
        for word in ("Under 16", "protection", "trimoxazole"):
            self.assertNotIn(word, book)

    def test_check_records_lists_without_names(self):
        def check():
            out = StringIO()
            call_command("check_records", stdout=out)
            return out.getvalue()

        self.assertEqual(check(), "0 found.\n")
        m.Pregnancy.objects.create(mother_id=self.mother, pregnancy_no=4)
        hb = m.LabTest.objects.get(code="HB")
        m.LabResult.objects.create(registration_id=self.pregnancy, test=hb, sampled_on="2001-01-01")
        m.AncVisit.objects.create(
            registration_id=self.pregnancy, visit_date="2016-05-01", facility=self.facility, health_worker=self.midwife, ipt_sp_given=True
        )
        found = check()
        self.assertIn("3 found.", found)
        self.assertNotIn("Nancy", found)
