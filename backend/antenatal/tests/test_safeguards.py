"""Impossible dates, mixed-up patients, signing, the audit trail and logins."""

from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import AuditEntry
from antenatal import models as m

from .test_api import ApiTestCase


class DatesTest(ApiTestCase):
    def test_visit_must_fall_in_the_pregnancy(self):
        _, pregnancy = self.register()  # last period on 2016-03-20
        tomorrow = str(timezone.localdate() + timedelta(days=1))
        for day in ("2015-03-20", "2016-03-19", "2017-01-30", "2035-01-01", tomorrow):
            self.assertIn("visit_date", self.visit(pregnancy, day, expect=400), day)
        self.visit(pregnancy, "2016-03-20")
        self.visit(pregnancy, "2017-01-29")

    def test_visit_without_a_due_date_must_be_near_the_book(self):
        _, pregnancy = self.register(lmp_date=None, edd_method=None)
        self.visit(pregnancy, "2010-01-01", expect=400)
        self.visit(pregnancy, "2016-06-01")

    def test_other_dates(self):
        mother, pregnancy = self.register()
        self.post("mothers", {"full_name": "Z", "date_of_birth": "2090-01-01"}, 400)
        self.post("mothers", {"full_name": "Z", "date_of_birth": "0016-01-01"}, 400)
        self.post("td-vaccinations", {"pregnancy": pregnancy, "dose_no": 1, "given_on": "2090-01-01"}, 400)
        self.post("td-vaccinations", {"pregnancy": pregnancy, "dose_no": 1, "given_on": "2015-01-01"}, 400)
        self.post("scans", {"registration": pregnancy, "scanned_on": "2015-01-01"}, 400)
        hb = m.LabTest.objects.get(code="HB").pk
        self.post("lab-results", {"registration": pregnancy, "test": hb, "sampled_on": "2090-01-01"}, 400)
        self.post("deliveries", {"pregnancy": pregnancy})
        self.post("babies", {"delivery": pregnancy, "outcome": "live_birth", "outcome_date": "2016-01-01"}, 400)
        past = self.post("pregnancies", {"mother": mother, "pregnancy_no": 1})["id"]
        self.post("deliveries", {"pregnancy": past})
        self.post("babies", {"delivery": past, "outcome": "live_birth", "outcome_date": "1980-01-01"}, 400)
        self.post("babies", {"delivery": past, "outcome": "live_birth", "outcome_date": "2010-01-01"})

    def test_registration_dates(self):
        _, pregnancy = self.register()
        self.visit(pregnancy, "2016-05-17")
        url = f"/api/registrations/{pregnancy}/"
        for change in (
            {"lmp_date": "2016-06-01"},  # after the book
            {"lmp_date": "2014-01-01"},
            {"lmp_date": "2090-01-01"},
            {"lmp_date": None},
            {"edd_method": "scan", "edd_by_scan": "9999-12-31"},
            {"edd_method": "scan", "edd_by_scan": "0001-01-01"},
            {"book_issued_on": "2016-08-01", "lmp_date": "2016-06-01"},  # leaves the visit before the pregnancy
        ):
            self.assertEqual(self.client.patch(url, change, format="json").status_code, 400, change)
        self.assertEqual(self.client.patch(url, {"lmp_date": "2016-03-25"}, format="json").status_code, 200)

    def test_edd_method_follows_the_only_date(self):
        _, pregnancy = self.register(edd_method=None)
        self.assertEqual(self.get(f"registrations/{pregnancy}")["edd"], date(2016, 12, 25))
        both = {"edd_method": None, "edd_by_scan": "2016-12-20"}
        reply = self.client.patch(f"/api/registrations/{pregnancy}/", both, format="json")
        self.assertIn("edd_method", reply.data)


class MixUpTest(ApiTestCase):
    def test_records_stay_with_their_mother(self):
        mother, pregnancy = self.register()
        other = self.post("mothers", {"full_name": "Ama"})["id"]
        second = self.post("pregnancies", {"mother": other, "pregnancy_no": 1})["id"]
        self.post(
            "registrations",
            {"pregnancy": second, "facility": self.facility.pk, "register_serial_no": "9", "book_issued_on": "2016-05-17"},
        )
        for number in (pregnancy, second):
            self.post("deliveries", {"pregnancy": number})
        visit = self.visit(pregnancy, "2016-05-17")["id"]
        other_visit = self.visit(second, "2016-05-18")["id"]
        reg = {"registration": pregnancy}
        hb = m.LabTest.objects.get(code="HB").pk
        for path, data, link, target in (
            ("pregnancies", None, "mother", other),
            ("visits", None, "registration", second),
            ("spouses", {"mother": mother, "full_name": "Kofi"}, "mother", other),
            ("td-vaccinations", {"pregnancy": pregnancy, "dose_no": 1}, "pregnancy", second),
            ("checklist-answers", {**reg, "item": 1, "is_flagged": True}, "registration", second),
            ("lab-results", {**reg, "test": hb, "sampled_on": "2016-05-17"}, "registration", second),
            ("scans", {**reg, "scanned_on": "2016-05-17"}, "registration", second),
            ("babies", {"delivery": pregnancy, "outcome": "live_birth"}, "delivery", second),
            ("progress-notes", {"visit": visit, "note": "Well"}, "visit", other_visit),
            ("visit-counselling", {"visit": visit, "topic": 1}, "visit", other_visit),
            ("nutrition-counselling", {"visit": visit}, "visit", other_visit),
        ):
            if data and "item" in data:
                data["item"] = m.ChecklistItem.objects.first().pk
            if data and "topic" in data:
                data["topic"] = m.CounsellingTopic.objects.first().pk
            created = self.post(path, data) if data else {"id": {"pregnancies": pregnancy, "visits": visit}[path]}
            url = f"/api/{path}/{created.get('id', visit)}/"
            reply = self.client.patch(url, {link: target}, format="json")
            self.assertEqual((reply.status_code, list(reply.data)), (400, [link]), path)
            self.assertEqual(self.client.patch(url, {}, format="json").status_code, 200, path)

    def test_same_facility_twice(self):
        self.client.force_authenticate(get_user_model().objects.create_superuser("admin", password="x"))
        for place in ({}, {"district": "D"}, {"district": "D", "sub_district": "S"}):
            self.post("facilities", {"name": "New", "facility_type": "chps", **place})
            self.post("facilities", {"name": "New", "facility_type": "chps", **place}, 400)

    def test_two_saves_at_once(self):
        mother = self.post("mothers", {"full_name": "Ama"})["id"]
        self.post("spouses", {"mother": mother, "full_name": "Kofi"})
        with patch("antenatal.models.Spouse.validate_constraints"):  # as if Kofi was saved just after the check
            self.post("spouses", {"mother": mother, "full_name": "Yaw"}, 409)
        self.assertEqual(m.Spouse.objects.count(), 1)


class SigningTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.doctor = m.HealthWorker.objects.create(full_name="Dr Owusu", cadre="doctor", facility=self.facility)
        _, self.pregnancy = self.register()

    def test_people_sign_as_themselves(self):
        self.visit(self.pregnancy, "2016-05-17", expect=400, health_worker=self.doctor.pk)
        visit = self.post(
            "visits", {"registration": self.pregnancy, "visit_date": "2016-05-17", "facility": self.facility.pk}
        )
        self.assertEqual(visit["health_worker"], self.midwife.pk)

    def test_correcting_a_visit_keeps_its_signature(self):
        visit = self.visit(self.pregnancy, "2016-05-17")["id"]
        user = get_user_model().objects.create_user("owusu", password="x", health_worker=self.doctor)
        user.groups.set(self.user.groups.all())
        self.client.force_authenticate(user)
        url = f"/api/visits/{visit}/"
        self.assertEqual(self.client.patch(url, {"weight_kg": "50"}, format="json").data["health_worker"], self.midwife.pk)
        self.assertEqual(self.client.patch(url, {"health_worker": self.doctor.pk}, format="json").status_code, 400)

    def test_login_without_a_health_worker_cannot_sign(self):
        self.client.force_authenticate(get_user_model().objects.create_superuser("clerk", password="x"))
        reply = self.visit(self.pregnancy, "2016-05-17", expect=400, health_worker=None)
        self.assertIn("health_worker", reply)

    def test_administrator_may_name_anyone(self):
        self.client.force_authenticate(get_user_model().objects.create_superuser("admin", password="x"))
        visit = self.visit(self.pregnancy, "2016-05-17", health_worker=self.doctor.pk)
        self.assertEqual(visit["health_worker"], self.doctor.pk)


class AuditTest(ApiTestCase):
    def test_api_changes_are_recorded(self):
        mother = self.post("mothers", {"full_name": "Ama"})["id"]
        url = f"/api/mothers/{mother}/"
        self.client.patch(url, {"telephone": "0200111222"}, format="json")
        self.client.patch(url, {"telephone": "0200111222"}, format="json")  # changes nothing
        self.client.patch(url, {"region": "Nowhere"}, format="json")  # refused
        change, add = AuditEntry.objects.filter(table="mother", record_id=str(mother))
        self.assertEqual((add.action, add.user, add.changes["full_name"]), ("add", self.user, [None, "Ama"]))
        self.assertEqual((change.action, change.changes), ("change", {"telephone": [None, "0200111222"]}))

    def test_token_login_is_recorded(self):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=self.user).key}")
        client.post("/api/mothers/", {"full_name": "Ama"}, format="json")
        self.assertEqual(AuditEntry.objects.get(table="mother").user, self.user)

    def test_admin_site_changes_are_recorded(self):
        mother = m.Mother.objects.create(full_name="Ama")
        self.assertIsNone(AuditEntry.objects.get(table="mother").user)
        admin = get_user_model().objects.create_superuser("admin", password="x")
        client = Client()
        client.force_login(admin)
        client.post("/admin/antenatal/mother/", {"action": "delete_selected", "_selected_action": mother.pk, "post": "yes"})
        entry = AuditEntry.objects.filter(table="mother").first()
        self.assertEqual((entry.action, entry.user, entry.record_id), ("delete", admin, str(mother.pk)))
        self.assertEqual(client.get(f"/admin/accounts/auditentry/{entry.pk}/change/").status_code, 200)
        self.assertEqual(client.get("/admin/accounts/auditentry/add/").status_code, 403)
        self.assertEqual(client.post(f"/admin/accounts/auditentry/{entry.pk}/delete/", {"post": "yes"}).status_code, 403)

    def test_registration_opens_in_the_admin_site(self):
        _, pregnancy = self.register()
        client = Client()
        client.force_login(get_user_model().objects.create_superuser("admin", password="x"))
        page = client.get(f"/admin/antenatal/antenatalregistration/{pregnancy}/change/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="pregnancy"')

    def test_birth_entered_in_the_admin_site(self):
        mother = m.Mother.objects.create(full_name="Ama")
        pregnancy = m.Pregnancy.objects.create(mother=mother, pregnancy_no=1)
        client = Client()
        client.force_login(get_user_model().objects.create_superuser("admin", password="x"))
        data = {
            "babies-TOTAL_FORMS": 1, "babies-INITIAL_FORMS": 0, "babies-0-baby_no": 1,
            "babies-0-outcome": "live_birth", "babies-0-outcome_date": "2016-01-01",
        }  # fmt: skip
        url = "/admin/antenatal/delivery/add/"
        self.assertEqual(client.post(url, data).status_code, 200)  # no pregnancy chosen: an error, not a crash
        self.assertEqual(client.post(url, {**data, "pregnancy": pregnancy.pk}).status_code, 302)
        self.assertEqual(m.Baby.objects.count(), 1)


class LoginTest(ApiTestCase):
    def test_forged_address_does_not_dodge_the_limit(self):
        client = APIClient()
        codes = [
            client.post("/api/login/", {"username": "x", "password": "y"}, HTTP_X_FORWARDED_FOR=f"1.1.1.{i}").status_code
            for i in range(11)
        ]
        self.assertEqual(codes[-1], 429)

    def test_admin_login_is_limited(self):
        client = Client()
        codes = [client.post("/admin/login/", {"username": "x", "password": "y"}).status_code for _ in range(11)]
        self.assertEqual((codes[0], codes[-1]), (200, 429))
        self.assertEqual(client.get("/admin/login/").status_code, 200)

    def test_token_expires(self):
        login = {"username": "margaret", "password": "kotoku-2016"}
        client = APIClient()
        old = client.post("/api/login/", login).data["token"]
        self.assertEqual(client.post("/api/login/", login).data["token"], old)
        Token.objects.update(created=timezone.now() - timedelta(hours=13))
        client.credentials(HTTP_AUTHORIZATION=f"Token {old}")
        self.assertEqual(client.get("/api/mothers/").status_code, 401)
        self.assertNotEqual(APIClient().post("/api/login/", login).data["token"], old)


class SpeedTest(ApiTestCase):
    def test_nutrition_list_does_not_query_per_row(self):
        _, pregnancy = self.register()
        for day in range(1, 6):
            self.post("nutrition-counselling", {"visit": self.visit(pregnancy, f"2016-06-0{day}")["id"]})
        # The count, the rows, a savepoint opened and closed around the request, and three for the log of who saw whom
        with self.assertNumQueries(7):
            self.assertEqual(self.get("nutrition-counselling")["count"], 5)


class PhoneTest(ApiTestCase):
    SPELLINGS = ("0200111222", "020 011 1222", "020-011-1222", "+233200111222", "+233 (0)20 011 1222", "00233200111222")

    def test_no_two_mothers_share_a_number(self):
        mother = self.post("mothers", {"full_name": "Ama", "telephone": "+233 20 011 1222"})
        self.assertEqual(mother["telephone"], "0200111222")
        for number in self.SPELLINGS:
            self.assertIn("telephone", self.post("mothers", {"full_name": "Esi", "telephone": number}, 400), number)
        other = self.post("mothers", {"full_name": "Esi", "telephone": "0244000111"})["id"]
        url = f"/api/mothers/{other}/"
        self.assertEqual(self.client.patch(url, {"telephone": "0200111222"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"telephone": "024 400 0111"}, format="json").status_code, 200)

    def test_number_may_be_unknown_but_not_nonsense(self):
        for name in ("Ama", "Esi"):
            self.post("mothers", {"full_name": name, "telephone": ""})
        for number in ("none", "0200", "0200111222 / 0244000111"):
            self.post("mothers", {"full_name": "Yaa", "telephone": number}, 400)
        self.post("mothers", {"full_name": "Yaa", "telephone": "+44 7700 900123"})

    def test_database_refuses_a_shared_number(self):
        m.Mother.objects.create(full_name="Ama", telephone="0200111222")
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.Mother.objects.create(full_name="Esi", telephone="+233200111222")

    def test_search_finds_every_spelling(self):
        mother = self.post("mothers", {"full_name": "Ama Owusu", "telephone": "0200111222"})["id"]
        self.post("mothers", {"full_name": "Esi", "telephone": "0244000111"})
        admin = Client()
        admin.force_login(get_user_model().objects.create_superuser("admin", password="x"))
        for text in (*self.SPELLINGS, "0111222", "ama owusu"):
            found = self.get("mothers", search=text)["results"]
            self.assertEqual([row["id"] for row in found], [mother], text)
            page = admin.get("/admin/antenatal/mother/", {"q": text})
            self.assertEqual([row.pk for row in page.context["cl"].queryset], [mother], text)
