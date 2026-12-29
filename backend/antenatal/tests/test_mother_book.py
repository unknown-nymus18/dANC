"""A mother reads her own MCH Record Book. She sees nobody else's, and changes nothing."""

import json
import re
from datetime import timedelta
from pathlib import Path

from django.apps import apps
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditEntry, MotherToken
from antenatal import alerts
from antenatal import models as m
from antenatal.mother_dangers import PRIVATE, STAFF_ONLY, WORDS

from .test_api import ApiTestCase

BOOK = "/api/mother/book/"


class MotherBookTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.mother, self.registration = self.book("Ama", "0200111222", serial="705")
        self.phone = self.log_in(self.mother)

    def book(self, name, telephone, serial, number=1, mother=None):
        mother = mother or m.Mother.objects.create(full_name=name, telephone=telephone)
        pregnancy = m.Pregnancy.objects.create(mother=mother, pregnancy_no=number)
        registration = m.AntenatalRegistration.objects.create(
            pregnancy=pregnancy, facility=self.facility, register_serial_no=serial, height_cm="152.6",
            book_issued_on=self.today - timedelta(days=60), lmp_date=self.today - timedelta(days=120),
        )  # fmt: skip
        return mother, registration

    def log_in(self, mother):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Mother {MotherToken.make(mother)[1]}")
        return client

    def visit(self, registration, days_ago, **extra):
        return m.AncVisit.objects.create(
            registration=registration, visit_date=self.today - timedelta(days=days_ago), facility=self.facility,
            health_worker=self.midwife, **extra,
        )  # fmt: skip

    def result(self, code, option=None, **extra):
        test = m.LabTest.objects.get(code=code)
        option = option and test.options.get(option_code=option)
        return m.LabResult.objects.create(
            registration=self.registration, test=test, option=option, sampled_on=self.today - timedelta(days=60), **extra
        )

    def read(self, client=None):
        reply = (client or self.phone).get(BOOK)
        self.assertEqual(reply.status_code, 200, reply.data)
        return json.loads(reply.content)

    def test_the_whole_book(self):
        m.Spouse.objects.create(mother=self.mother, full_name="Kofi", telephone="0244000111")
        m.Spouse.objects.create(mother=self.mother, full_name="Earlier", is_current=False)
        m.TdVaccination.objects.create(pregnancy=self.registration.pregnancy, dose_no=1)
        first = self.visit(self.registration, 60, weight_kg="60", bp_systolic=110, bp_diastolic=70, urine_protein="+")
        last = self.visit(self.registration, 30, ipt_sp_given=True, next_visit_date=self.today + timedelta(days=5))
        m.ProgressNote.objects.create(visit=first, health_worker=self.midwife, note="All well")
        m.NutritionCounselling.objects.create(visit=first, health_worker=self.midwife, agreed_actions="Eat beans")
        m.VisitCounselling.objects.create(visit=first, topic=m.CounsellingTopic.objects.first())
        self.result("HB", numeric_value="10.50")
        self.result("G6PD", "no_defect")
        self.result("SICKLING")
        m.UltrasoundScan.objects.create(registration=self.registration, scanned_on=self.today, presentation="breech")
        for name, category, flagged in [("Asthma", "medical_surgical", True), ("Heart", "physical_exam", False)]:
            item = m.ChecklistItem.objects.get(name=name, category=category)
            m.ChecklistAnswer.objects.create(registration=self.registration, item=item, is_flagged=flagged)

        data = self.read()
        self.assertEqual((data["full_name"], data["spouse"]["full_name"]), ("Ama", "Kofi"))
        [book] = data["books"]
        self.assertEqual(book["td_vaccinations"][0]["dose_no"], 1)
        self.assertEqual((book["register_serial_no"], book["facility"]), ("705", "Kotoku Health Centre"))
        self.assertEqual(book["edd"], str(self.today + timedelta(days=160)))
        self.assertEqual(book["next_visit_date"], str(last.next_visit_date))
        one, two = book["visits"]
        self.assertEqual((one["anc_no"], one["bp_systolic"], one["urine_protein"], one["visit_type"]), (1, 110, "+", "Routine"))
        self.assertEqual(one["health_worker"], "Margaret Awuni (Midwife)")
        self.assertEqual((one["progress_notes"][0]["note"], one["nutrition"]["agreed_actions"]), ("All well", "Eat beans"))
        self.assertEqual(one["counselling"], ["How to use the MCH Record Book"])
        self.assertEqual((two["ipt_dose_no"], two["gestation_weeks"], two["nutrition"]), (1, 12, None))
        results = {r["test"]: (r["result"], r["is_abnormal"]) for r in book["lab_results"]}
        self.assertEqual(results["G6PD"], ("no defect", False))
        self.assertEqual(results["Sickling"], (None, None))
        self.assertIn(("10.5 g/dl", True), [(r and r.lower(), bad) for r, bad in results.values()])
        self.assertEqual(book["scans"][0]["presentation"], "Breech")
        self.assertEqual([(a["name"], a["answer"]) for a in book["checklist"]], [("Asthma", "Yes"), ("Heart", "Normal")])
        self.assertIsNone(book["delivery"])

    def test_hiv_is_written_as_a_code(self):
        item = m.ChecklistItem.objects.get(name="HIV infection")
        m.ChecklistAnswer.objects.create(registration=self.registration, item=item, is_flagged=True)
        self.result("HIV", "279")
        [book] = self.read()["books"]
        self.assertEqual((book["checklist"][0]["answer"], book["lab_results"][0]["result"]), ("279", "279"))

    def test_one_book_for_each_pregnancy(self):
        delivery = m.Delivery.objects.create(pregnancy=self.registration.pregnancy, place_type="home")
        m.Baby.objects.create(delivery=delivery, outcome="live_birth", sex="female")
        self.visit(self.registration, 30, next_visit_date=self.today + timedelta(days=5))
        self.book("Ama", None, "900", number=2, mother=self.mother)
        new, old = self.read()["books"]
        self.assertEqual([new["pregnancy_no"], old["pregnancy_no"]], [2, 1])
        self.assertEqual(new["history"]["totals"]["births"], 1)
        self.assertEqual(new["history"]["previous_pregnancies"][0]["delivery"]["place"], "Home")
        self.assertEqual(old["history"]["previous_pregnancies"], [])
        self.assertEqual((old["delivery"]["babies"][0]["sex"], old["next_visit_date"]), ("Female", None))

    def test_only_her_own(self):
        other, registration = self.book("Esi", "0244000111", serial="SECRET-1")
        visit = self.visit(registration, 30, complaints_remarks="SECRET-2")
        m.ProgressNote.objects.create(visit=visit, health_worker=self.midwife, note="SECRET-3")
        for address in (BOOK, f"{BOOK}?mother={other.pk}&id={other.pk}"):
            reply = self.phone.get(address)
            self.assertNotIn("SECRET", reply.content.decode())
            self.assertNotIn("Esi", reply.content.decode())
        self.assertEqual(self.read(self.log_in(other))["books"][0]["register_serial_no"], "SECRET-1")

    def test_she_changes_nothing(self):
        visit = self.visit(self.registration, 30)

        def everything():
            models = [model for model in apps.get_app_config("antenatal").get_models()]
            return {model.__name__: list(model.objects.order_by("pk").values()) for model in models}

        before, entries = everything(), AuditEntry.objects.count()
        for method in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(self.phone, method)(BOOK, {"full_name": "X"}, format="json").status_code, 405, method)
        mine = {
            "mothers": self.mother.pk, "pregnancies": self.registration.pk, "registrations": self.registration.pk,
            "visits": visit.pk,
        }  # fmt: skip
        for path, pk in mine.items():
            self.assertEqual(self.phone.post(f"/api/{path}/", {}, format="json").status_code, 401, path)
            for method in ("get", "put", "patch", "delete"):
                reply = getattr(self.phone, method)(f"/api/{path}/{pk}/", {"full_name": "X"}, format="json")
                self.assertEqual(reply.status_code, 401, f"{method} {path}")
        self.assertEqual((everything(), AuditEntry.objects.count()), (before, entries))

    def test_needs_a_mothers_login(self):
        self.assertEqual(APIClient().get(BOOK).status_code, 401)
        staff = APIClient().post("/api/login/", {"username": "margaret", "password": "kotoku-2016"}).data["token"]
        for word in ("Token", "Mother"):
            self.assertEqual(APIClient().get(BOOK, HTTP_AUTHORIZATION=f"{word} {staff}").status_code, 401)

    def test_dangers_in_her_words(self):
        visit = self.visit(self.registration, 1, bp_systolic=170, bp_diastolic=115, urine_protein="++")
        self.result("HB", numeric_value="6.5")
        self.result("SICKLING", "SS")
        dangers = self.read()["dangers"]
        found = {d["title"]: d for d in dangers}
        pressure = found["Very high blood pressure"]
        self.assertEqual((pressure["level"], pressure["group"], pressure["value"]), ("danger", "now", "170/115"))
        self.assertEqual(pressure["date"], str(visit.visit_date))
        self.assertEqual((pressure["section"], pressure["record"], pressure["field"]), ("visits", visit.pk, "bp_systolic"))
        self.assertIn("Your blood is very low (severe anaemia)", found)
        self.assertIn("Sickling: a result to talk about", found)
        self.assertNotRegex(json.dumps(dangers), r"refer|\bher\b|\bshe\b|guide")

    def test_hiv_is_not_named_among_the_dangers(self):
        self.result("HIV", "279", details="On treatment")
        dangers = self.read()["dangers"]
        self.assertEqual([d["title"] for d in dangers], ["A lab result to talk about"])
        self.assertEqual((dangers[0]["section"], dangers[0]["record"]), ("lab-results", None))  # does not point at it
        self.assertNotRegex(json.dumps(dangers), "HIV|279|treatment")

    def test_every_alert_has_words_for_her(self):
        """A new alert for staff needs a wording here too."""
        source = Path(alerts.__file__).read_text(encoding="utf8")
        titles = set(re.findall(r"""(?:add\(|title = |if .* else )[^"\n]*"([A-Z][^"]+)\"""", source))
        titles |= set(re.findall(r'title = "([^"]+)"', source)) - {""}
        titles = {t for t in titles if "{" not in t} - {"Alcohol"}  # sentences with a value, and a checklist item
        self.assertGreater(len(titles), 25)
        self.assertEqual({t for t in titles if t not in WORDS and t not in PRIVATE | STAFF_ONLY}, set())

    def test_not_kept_by_the_browser(self):
        self.assertEqual(self.phone.get(BOOK)["Cache-Control"], "no-store")

    def test_without_a_book(self):
        mother = m.Mother.objects.create(full_name="Yaa", telephone="0244000222")
        m.Pregnancy.objects.create(mother=mother, pregnancy_no=1)
        self.assertEqual(self.read(self.log_in(mother))["books"], [])

    def test_more_visits_do_not_mean_more_queries(self):
        def queries():
            from django.db import connection
            from django.test.utils import CaptureQueriesContext

            with CaptureQueriesContext(connection) as found:
                self.read()
            return len(found)

        self.visit(self.registration, 50)
        few = queries()
        for days in (40, 30, 20, 10):
            self.visit(self.registration, days)
        self.assertEqual(queries(), few)
