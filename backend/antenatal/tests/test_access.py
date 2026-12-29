"""Staff only reach the mothers of their own facility, and every opening is written down."""

import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import access
from accounts.models import AccessEntry
from antenatal import models as m
from antenatal.api.urls import router
from antenatal.api.views import PatientViewSet

from .test_api import ApiTestCase

NAME, PHONE, NHIS = "Nancy Mensah", "0200111222", "NH-77812"
HOW = AccessEntry.How


class AccessTestCase(ApiTestCase):
    """Nancy belongs to Kotoku (self.client). self.other works at Tema."""

    def setUp(self):
        super().setUp()
        self.tema = m.HealthFacility.objects.create(name="Tema Hospital", facility_type="hospital")
        self.kofi = self.person("kofi", self.tema)
        self.other = self.login(self.kofi)
        self.mother, self.pregnancy = self.register()
        m.Mother.objects.filter(pk=self.mother).update(telephone=PHONE, nhis_no=NHIS)
        AccessEntry.objects.all().delete()

    def person(self, name, facility, *groups):
        worker = m.HealthWorker.objects.create(full_name=name.title(), cadre="midwife", facility=facility)
        user = get_user_model().objects.create_user(name, password="x", health_worker=worker)
        user.groups.set(Group.objects.filter(name__in=["Health worker", *groups]))
        return user

    def login(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def ask(self, number=PHONE, reason="Referred to us", client=None):
        return (client or self.other).post("/api/mothers/open/", {"number": number, "reason": reason}, format="json")

    def sees(self, client=None):
        client = client or self.other
        found = client.get(f"/api/mothers/{self.mother}/").status_code == 200
        self.assertEqual(client.get("/api/mothers/").data["count"], int(found))
        return found

    def fill(self):
        """One record of every kind for Nancy. Returns the ids by the path in the API."""
        visit = self.visit(self.pregnancy, "2016-06-14")["id"]
        item, topic = m.ChecklistItem.objects.first().pk, m.CounsellingTopic.objects.first().pk
        hiv = m.LabTest.objects.get(code="HIV")
        lab = {"test": hiv.pk, "option": hiv.options.get(option_code="279").pk, "sampled_on": "2016-05-17"}
        book = {"registration": self.pregnancy}
        return {
            "mothers": self.mother,
            "pregnancies": self.pregnancy,
            "registrations": self.pregnancy,
            "visits": visit,
            "spouses": self.post("spouses", {"mother": self.mother, "full_name": "Felix"})["id"],
            "td-vaccinations": self.post("td-vaccinations", {"pregnancy": self.pregnancy, "dose_no": 1})["id"],
            "checklist-answers": self.post("checklist-answers", {**book, "item": item, "is_flagged": True})["id"],
            "progress-notes": self.post("progress-notes", {"visit": visit, "note": "Private words"})["id"],
            "visit-counselling": self.post("visit-counselling", {"visit": visit, "topic": topic})["id"],
            "nutrition-counselling": self.post("nutrition-counselling", {"visit": visit})["visit"],
            "lab-results": self.post("lab-results", {**book, **lab})["id"],
            "scans": self.post("scans", {**book, "scanned_on": "2016-06-14"})["id"],
            "deliveries": self.post("deliveries", {"pregnancy": self.pregnancy})["pregnancy"],
            "babies": self.post("babies", {"delivery": self.pregnancy, "outcome": "live_birth"})["id"],
        }


class OtherFacilityTest(AccessTestCase):
    def test_nothing_was_forgotten(self):
        """A new table with patient data must be added to TO_MOTHER, and its endpoint must be a PatientViewSet."""

        def leads_to_mother(model, seen=()):
            links = [f.related_model for f in model._meta.fields if f.is_relation]
            return model is m.Mother or any(leads_to_mother(n, (*seen, n)) for n in links if n not in seen)

        tables = {getattr(m, name) for name in m.__all__}
        self.assertEqual({t for t in tables if leads_to_mother(t)}, set(access.TO_MOTHER))
        for path, view, _ in router.registry:
            if view.queryset.model in access.TO_MOTHER:
                self.assertTrue(issubclass(view, PatientViewSet), path)

    def test_every_record_is_closed(self):
        ids = self.fill()
        patients = {path for path, view, _ in router.registry if view.queryset.model in access.TO_MOTHER}
        self.assertEqual(set(ids), patients)
        for path, pk in ids.items():
            url = f"/api/{path}/{pk}/"
            self.assertEqual(self.client.get(url).status_code, 200, path)
            self.assertEqual(self.client.get(f"/api/{path}/").data["count"], 1, path)
            for reply in (self.other.get(url), self.other.patch(url, {}, format="json"), self.other.put(url, {}, format="json")):
                self.assertEqual(reply.status_code, 404, path)
                self.assertNotIn("Nancy", json.dumps(reply.data))
            self.assertIn(self.other.delete(url).status_code, (403, 404), path)
            self.assertEqual(self.other.get(f"/api/{path}/").data["results"], [], path)
        for url in (f"mothers/{self.mother}/alerts", f"pregnancies/{self.pregnancy}/history", f"registrations/{self.pregnancy}/summary"):
            self.assertEqual(self.client.get(f"/api/{url}/").status_code, 200, url)
            self.assertEqual(self.other.get(f"/api/{url}/").status_code, 404, url)
        self.assertEqual(self.other.post(f"/api/pregnancies/{self.pregnancy}/history/", {}, format="json").status_code, 404)

    def test_filters_and_searches_give_nothing(self):
        self.fill()
        for query in (
            f"mothers/?search={NAME}", f"mothers/?search={PHONE}", f"mothers/?nhis_no={NHIS}", "mothers/?search=705",
            "registrations/?search=Nancy", f"registrations/?facility={self.facility.pk}",
            f"registrations/?pregnancy__mother={self.mother}", f"visits/?facility={self.facility.pk}",
            f"visits/?registration={self.pregnancy}", f"lab-results/?registration={self.pregnancy}",
            "lab-results/?test__code=HIV", f"deliveries/?pregnancy__mother={self.mother}",
        ):  # fmt: skip
            self.assertEqual(self.client.get(f"/api/{query}").data["count"], 1, query)
            self.assertEqual(self.other.get(f"/api/{query}").data["count"], 0, query)

    def test_nothing_can_be_added_to_her(self):
        ids = self.fill()
        hb = m.LabTest.objects.get(code="HB").pk
        item, topic = m.ChecklistItem.objects.last().pk, m.CounsellingTopic.objects.last().pk
        place = {"facility": self.tema.pk}
        tries = [
            ("spouses", "mother", {"mother": self.mother, "full_name": "X", "is_current": False}),
            ("pregnancies", "mother", {"mother": self.mother, "pregnancy_no": 4}),
            ("registrations", "pregnancy", {"pregnancy": self.pregnancy, "register_serial_no": "1", "book_issued_on": "2016-05-17", **place}),
            ("td-vaccinations", "pregnancy", {"pregnancy": self.pregnancy, "dose_no": 2}),
            ("visits", "registration", {"registration": self.pregnancy, "visit_date": "2016-07-14", **place}),
            ("lab-results", "registration", {"registration": self.pregnancy, "test": hb, "sampled_on": "2016-07-14", "numeric_value": 12}),
            ("scans", "registration", {"registration": self.pregnancy, "scanned_on": "2016-07-14"}),
            ("checklist-answers", "registration", {"registration": self.pregnancy, "item": item, "is_flagged": False}),
            ("progress-notes", "visit", {"visit": ids["visits"], "note": "X"}),
            ("visit-counselling", "visit", {"visit": ids["visits"], "topic": topic}),
            ("nutrition-counselling", "visit", {"visit": ids["visits"]}),
            ("deliveries", "pregnancy", {"pregnancy": self.pregnancy, **place}),
            ("babies", "delivery", {"delivery": self.pregnancy, "outcome": "live_birth"}),
        ]  # fmt: skip
        self.assertEqual({path for path, *_ in tries} | {"mothers"}, set(ids))
        for path, link, data in tries:
            count = self.client.get(f"/api/{path}/").data["count"]
            reply = self.other.post(f"/api/{path}/", data, format="json")
            self.assertEqual(reply.status_code, 400, path)
            self.assertIn("does not exist", str(reply.data[link]), path)
            missing = self.other.post(f"/api/{path}/", {**data, link: 999999}, format="json")
            self.assertEqual(str(missing.data).replace("999999", str(data[link])), str(reply.data), path)  # tells nothing
            self.assertEqual(self.client.get(f"/api/{path}/").data["count"], count, path)
        for path, link in (("checklist-answers", "registration"), ("visit-counselling", "visit")):  # as a list
            data = next(d for p, _, d in tries if p == path)
            reply = self.other.post(f"/api/{path}/", [data], format="json")
            self.assertIn("does not exist", str(reply.data), path)

    def test_her_history_cannot_be_reached_through_another_mother(self):
        own = self.other.post("/api/mothers/", {"full_name": "Ama"}, format="json").data["id"]
        pregnancy = self.other.post("/api/pregnancies/", {"mother": own, "pregnancy_no": 5}, format="json").data["id"]
        data = {"pregnancy": self.pregnancy, "babies": [{"outcome": "live_birth"}]}
        reply = self.other.post(f"/api/pregnancies/{pregnancy}/history/", data, format="json")
        self.assertIn("does not exist", str(reply.data))

    def test_forms_do_not_list_her(self):
        for path in ("mothers", "spouses", "visits", "pregnancies"):
            self.assertNotIn("Nancy", str(self.other.options(f"/api/{path}/").data))
            for client in (self.other, self.client):
                reply = client.get(f"/api/{path}/", HTTP_ACCEPT="text/html,*/*")
                self.assertEqual(reply["Content-Type"], "application/json")

    def test_same_name_is_only_noticed_at_the_own_facility(self):
        data = {"full_name": NAME, "date_of_birth": "1987-02-22"}
        self.assertIn("cautions", self.post("mothers", data, 400))
        self.assertEqual(self.other.post("/api/mothers/", data, format="json").status_code, 201)

    def test_number_in_use(self):
        for data in ({"telephone": PHONE}, {"nhis_no": NHIS}):
            reply = self.other.post("/api/mothers/", {"full_name": "X", **data}, format="json")
            self.assertIn("search for this number", str(reply.data))
            self.assertNotIn("Nancy", str(reply.data))


class WhoseMotherTest(AccessTestCase):
    def test_colleagues_see_her(self):
        self.assertTrue(self.sees(self.login(self.person("esi", self.facility))))

    def test_the_facility_that_added_her(self):
        mother = self.other.post("/api/mothers/", {"full_name": "Ama", "added_by_facility": self.facility.pk}, format="json").data
        self.assertEqual(mother["added_by_facility"], self.tema.pk)  # not as sent
        url = f"/api/mothers/{mother['id']}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        reply = self.other.patch(url, {"added_by_facility": self.facility.pk}, format="json")
        self.assertEqual(reply.data["added_by_facility"], self.tema.pk)

    def test_care_gives_lasting_access(self):
        m.Mother.objects.update(added_by_facility=None)
        self.assertFalse(self.sees())
        registration = m.AntenatalRegistration.objects.filter(pk=self.pregnancy)
        registration.update(facility=self.tema)
        self.assertTrue(self.sees())
        self.assertFalse(self.sees(self.client))
        registration.update(facility=self.facility)
        visit = m.AncVisit.objects.create(
            registration_id=self.pregnancy, visit_date="2016-06-14", facility=self.tema, health_worker=self.kofi.health_worker
        )
        self.assertTrue(self.sees())
        self.assertTrue(self.sees(self.client))  # both facilities
        visit.delete()
        self.assertFalse(self.sees())
        m.Delivery.objects.create(pregnancy_id=self.pregnancy, facility=self.tema)
        self.assertTrue(self.sees())

    def test_an_earlier_birth_there_is_not_enough(self):
        earlier = m.Pregnancy.objects.create(mother_id=self.mother, pregnancy_no=1)
        m.Delivery.objects.create(pregnancy=earlier, facility=self.tema)
        self.assertFalse(self.sees())

    def test_whoever_moves_sees_the_new_facility(self):
        self.assertTrue(self.sees(self.client))
        m.HealthWorker.objects.filter(pk=self.midwife.pk).update(facility=self.tema)
        self.assertFalse(self.sees(self.login(get_user_model().objects.get(pk=self.user.pk))))

    def test_without_a_facility(self):
        client = self.login(self.person("nobody", None))
        self.assertFalse(self.sees(client))
        self.assertEqual(self.ask(client=client).status_code, 403)
        self.assertIn("no facility", str(client.post("/api/mothers/", {"full_name": "X"}, format="json").data))

    def test_administrators_see_everyone(self):
        admin = get_user_model().objects.create_superuser("boss", password="x")
        self.assertTrue(self.sees(self.login(admin)))
        self.assertTrue(AccessEntry.objects.filter(user=admin, mother=self.mother, how=HOW.OPEN).exists())

    def test_saving_a_visit_for_another_facility(self):
        """The one who saves it may lose sight of her by it, which must not end in an error."""
        self.ask()
        data = {"registration": self.pregnancy, "visit_date": "2016-06-14", "facility": self.tema.pk}
        visit = self.other.post("/api/visits/", data, format="json").data["id"]
        AccessEntry.objects.all().delete()
        reply = self.other.patch(f"/api/visits/{visit}/", {"facility": self.facility.pk}, format="json")
        self.assertEqual(reply.status_code, 200)
        self.assertFalse(self.sees())


class OwnVisitsTest(AccessTestCase):
    def setUp(self):
        super().setUp()
        self.esi = self.person("esi", self.facility)
        self.hers = self.login(self.esi)
        self.old = self.visit(self.pregnancy, "2016-05-17")["id"]  # Margaret's
        data = {"registration": self.pregnancy, "visit_date": "2016-06-14", "facility": self.facility.pk}
        self.new = self.hers.post("/api/visits/", data, format="json").data["id"]

    def listed(self, client, **params):
        return [row["id"] for row in client.get("/api/visits/", params).data["results"]]

    def test_only_own_visits_in_the_list(self):
        self.assertEqual(self.listed(self.client), [self.old])
        self.assertEqual(self.listed(self.hers), [self.new])
        for params in ({"visit_date__gte": "2016-01-01"}, {"facility": self.facility.pk}, {"registration": ""}):
            self.assertEqual(self.listed(self.hers, **params), [self.new], params)

    def test_a_note_or_counselling_counts(self):
        for path, data in (("progress-notes", {"note": "Seen"}), ("nutrition-counselling", {})):
            reply = self.hers.post(f"/api/{path}/", {"visit": self.old, **data}, format="json")
            self.assertEqual(self.listed(self.hers), [self.old, self.new])
            model = m.ProgressNote if data else m.NutritionCounselling
            model.objects.filter(visit=reply.data["visit"]).delete()
            self.assertEqual(self.listed(self.hers), [self.new])

    def test_the_record_of_a_mother_is_complete(self):
        self.assertEqual(self.listed(self.hers, registration=self.pregnancy), [self.old, self.new])
        self.assertEqual(self.hers.get(f"/api/visits/{self.old}/").status_code, 200)
        self.assertEqual(self.listed(self.other, registration=self.pregnancy), [])

    def test_in_charge_and_administrators_see_all(self):
        boss = self.login(self.person("adwoa", self.facility, "In charge"))
        elsewhere = self.login(self.person("yaw", self.tema, "In charge"))
        admin = self.login(get_user_model().objects.create_superuser("boss", password="x"))
        self.assertEqual(self.listed(boss), [self.old, self.new])
        self.assertEqual(self.listed(admin), [self.old, self.new])
        self.assertEqual(self.listed(elsewhere), [])


class ListsTest(AccessTestCase):
    def test_only_administrators_change_the_lists(self):
        facility = {"name": "New", "facility_type": "chps"}
        boss = self.login(self.person("adwoa", self.facility, "In charge"))
        admin = self.login(get_user_model().objects.create_superuser("boss", password="x"))
        for path in ("facilities", "lab-tests", "checklist-items", "counselling-topics", "bmi-categories", "health-workers"):
            row = self.get(path)["results"][0]
            url = f"/api/{path}/{row.get('id') or row['name']}/"
            for client in (self.client, boss):
                self.assertEqual(client.get(f"/api/{path}/").status_code, 200, path)
                self.assertNotIn("actions", client.options(f"/api/{path}/").data, path)  # so the website has no buttons
                for reply in (
                    client.post(f"/api/{path}/", facility, format="json"), client.patch(url, {"name": "X"}, format="json"),
                    client.put(url, facility, format="json"), client.delete(url),
                ):  # fmt: skip
                    self.assertEqual(reply.status_code, 403, path)
            self.assertIn("POST", admin.options(f"/api/{path}/").data["actions"], path)
        self.assertEqual(admin.post("/api/facilities/", facility, format="json").status_code, 201)

    def test_the_upgrade_takes_it_from_those_in_charge(self):
        from importlib import import_module

        from django.apps import apps
        from django.contrib.auth.models import Permission

        group = Group.objects.get(name="In charge")
        group.permissions.add(*Permission.objects.filter(codename__in=["add_healthfacility", "change_healthfacility"]))
        import_module("accounts.migrations.0007_lists_for_administrators").take_away(apps, None)
        self.assertEqual([p.codename for p in group.permissions.all()], ["manage_staff"])


class OpenTest(AccessTestCase):
    def later(self, hours):
        return patch("accounts.access.timezone.now", return_value=timezone.now() + timedelta(hours=hours))

    def test_with_her_number_and_a_reason(self):
        for number in (PHONE, "+233 20 011 1222", NHIS, NHIS.lower()):
            AccessEntry.objects.all().delete()
            self.assertFalse(self.sees())
            reply = self.ask(number)
            self.assertEqual((reply.status_code, reply.data["id"], reply.data["full_name"]), (200, self.mother, NAME))
            self.assertTrue(self.sees())
        self.assertEqual(self.other.get(f"/api/pregnancies/{self.pregnancy}/").status_code, 200)
        self.assertEqual(self.other.get(f"/api/mothers/{self.mother}/alerts/").status_code, 200)

    def test_only_an_exact_number(self):
        for number in ("0200111", "Nancy", NAME, "NH-778", "%", "705", "0200111223"):
            reply = self.ask(number)
            self.assertEqual(reply.status_code, 404, number)
            self.assertNotIn("Nancy", str(reply.data))
        for number, reason in ((PHONE, ""), (PHONE, "    "), (PHONE, "x"), ("", "Referred"), (PHONE, "a" * 501)):
            self.assertEqual(self.ask(number, reason).status_code, 400)
        self.assertEqual(self.other.post("/api/mothers/open/", {"number": PHONE}, format="json").status_code, 400)
        self.assertFalse(AccessEntry.objects.exists())
        self.assertFalse(self.sees())

    def test_for_one_person_and_one_day(self):
        self.ask()
        self.assertFalse(self.sees(self.login(self.person("yaw", self.tema))))
        with self.later(23):
            self.assertTrue(self.sees())
        with self.later(25):
            self.assertFalse(self.sees())

    def test_looking_does_not_make_it_longer(self):
        self.ask()
        with self.later(23):
            self.sees()
        with self.later(25):
            self.assertFalse(self.sees())

    def test_care_makes_it_last(self):
        self.ask()
        data = {"registration": self.pregnancy, "visit_date": "2016-06-14", "facility": self.tema.pk}
        self.assertEqual(self.other.post("/api/visits/", data, format="json").status_code, 201)
        with self.later(24 * 400):
            self.assertTrue(self.sees())
            self.assertTrue(self.sees(self.login(self.person("yaw", self.tema))))

    def test_needs_a_role(self):
        stranger = self.login(get_user_model().objects.create_user("new", password="x"))
        self.assertEqual(self.ask(client=stranger).status_code, 403)
        self.assertEqual(self.ask(client=APIClient()).status_code, 401)

    def test_numbers_cannot_be_tried_out(self):
        codes = [self.ask(f"02440001{n:02}").status_code for n in range(21)]
        self.assertEqual((codes[19], codes[20]), (404, 429))
        self.assertEqual(self.other.get("/api/mothers/").status_code, 200)  # only this is limited
        self.assertEqual(self.ask(client=self.login(self.person("yaw", self.tema))).status_code, 200)


class LogTest(AccessTestCase):
    def entries(self, user=None):
        found = AccessEntry.objects.filter(user=user or self.user).order_by("pk")
        return [(entry.mother_id, entry.how) for entry in found]

    def test_opening_is_written_down_once_an_hour(self):
        for _ in range(3):
            self.get(f"mothers/{self.mother}")
            self.get(f"mothers/{self.mother}/alerts")
            self.get(f"pregnancies/{self.pregnancy}")
        self.assertEqual(self.entries(), [(self.mother, "open")])
        self.get("visits")
        with patch("accounts.access.timezone.now", return_value=timezone.now() + timedelta(minutes=61)):
            self.get(f"registrations/{self.pregnancy}/summary")
        self.assertEqual(self.entries(), [(self.mother, "open")] * 2)

    def test_every_way_to_read_a_record_counts(self):
        for path, pk in self.fill().items():
            for url, how in ((f"{path}/{pk}", "open"), (path, "list")):
                AccessEntry.objects.all().delete()
                self.get(url)
                self.assertEqual(self.entries(), [(self.mother, how)], url)
            AccessEntry.objects.all().delete()
            self.assertEqual(self.client.patch(f"/api/{path}/{pk}/", {}, format="json").status_code, 200, path)
            self.assertEqual(self.entries(), [(self.mother, "open")], path)

    def test_opening_after_a_list(self):
        self.get("mothers")
        self.get(f"mothers/{self.mother}")
        self.get("mothers")
        self.assertEqual(self.entries(), [(self.mother, "list"), (self.mother, "open")])

    def test_the_reason_is_kept(self):
        self.ask(reason="Bleeding, came at night")
        self.other.get(f"/api/mothers/{self.mother}/")
        entry = AccessEntry.objects.get()
        self.assertEqual((entry.user, entry.mother_id, entry.how), (self.kofi, self.mother, "reason"))
        self.assertEqual(entry.reason, "Bleeding, came at night")

    def test_refused_and_empty_requests_leave_nothing(self):
        self.sees()
        self.get("facilities")
        self.get("mothers", search="nobody")
        self.assertFalse(AccessEntry.objects.exists())

    def test_a_long_list_costs_no_more_queries(self):
        for number in range(30):
            m.Mother.objects.create(full_name=f"M{number}", added_by_facility=self.facility)
        self.get("mothers")
        self.assertEqual(len(self.entries()), 31)
        with self.assertNumQueries(7):  # a savepoint and its end, the count, the rows, their spouses, and two for the log
            self.get("mothers")

    def test_the_log_outlives_her(self):
        admin = self.login(get_user_model().objects.create_superuser("boss", password="x"))
        mother = self.post("mothers", {"full_name": "Ama"})["id"]
        self.get(f"mothers/{mother}")
        self.assertEqual(admin.delete(f"/api/mothers/{mother}/").status_code, 204)
        self.assertEqual(self.entries(), [(mother, "open")])
        site = Client()
        site.force_login(get_user_model().objects.get(username="boss"))
        page = site.get("/admin/accounts/accessentry/")
        self.assertContains(page, "opened")

    def test_the_admin_site(self):
        boss = get_user_model().objects.create_superuser("boss", password="x")
        site = Client()
        site.force_login(boss)
        self.assertEqual(site.get(f"/admin/antenatal/mother/{self.mother}/change/").status_code, 200)
        self.assertEqual(self.entries(boss), [(self.mother, "open")])
        entry = AccessEntry.objects.get()
        self.assertEqual(site.post(f"/admin/accounts/accessentry/{entry.pk}/delete/", {"post": "yes"}).status_code, 403)
        self.assertEqual(site.get("/admin/accounts/accessentry/?q=Nancy").status_code, 200)

    def test_the_admin_site_is_for_administrators(self):
        self.user.is_staff = True
        self.user.save()
        site = Client()
        site.force_login(self.user)
        for url in ("", "antenatal/mother/", f"antenatal/mother/{self.mother}/change/", "accounts/accessentry/", "antenatal/pregnancy/autocomplete/"):
            self.assertNotIn(b"Nancy", site.get(f"/admin/{url}").content, url)
            self.assertNotEqual(site.get(f"/admin/{url}").status_code, 200, url)


class StaffOfOneFacilityTest(AccessTestCase):
    """Whoever is in charge could otherwise make themselves a login at any facility."""

    def setUp(self):
        super().setUp()
        self.boss = self.login(self.person("adwoa", self.tema, "In charge"))
        self.admin = self.login(get_user_model().objects.create_superuser("boss", password="x"))

    def test_only_own_staff(self):
        url = f"/api/staff/{self.midwife.pk}/"
        self.assertEqual({p["full_name"] for p in self.boss.get("/api/staff/").data["results"]}, {"Kofi", "Adwoa"})
        for reply in (
            self.boss.get(url), self.boss.patch(url, {"telephone": "0200999888"}, format="json"),
            self.boss.post(f"{url}remove-access/"), self.boss.post(f"{url}give-access/"),
        ):  # fmt: skip
            self.assertEqual(reply.status_code, 404)
        self.assertEqual(self.admin.get(url).status_code, 200)

    def test_the_facility_is_their_own(self):
        data = {"full_name": "Yaw", "telephone": "0200999888", "cadre": "nurse", "facility": self.facility.pk}
        person = self.boss.post("/api/staff/", data, format="json").data
        self.assertEqual(person["facility"], self.tema.pk)
        url = f"/api/staff/{person['id']}/"
        self.assertEqual(self.boss.patch(url, {"facility": self.facility.pk}, format="json").data["facility"], self.tema.pk)
        own = f"/api/staff/{self.boss.handler._force_user.health_worker_id}/"
        self.assertEqual(self.boss.patch(own, {"facility": self.facility.pk}, format="json").data["facility"], self.tema.pk)
        self.assertTrue(self.boss.options("/api/staff/").data["actions"]["POST"]["facility"]["read_only"])
        self.assertFalse(self.admin.options("/api/staff/").data["actions"]["POST"]["facility"]["read_only"])
        self.assertEqual(self.admin.patch(url, {"facility": self.facility.pk}, format="json").data["facility"], self.facility.pk)

    def test_everyone_needs_a_facility(self):
        data = {"full_name": "Yaw", "telephone": "0200999888", "cadre": "nurse"}
        self.assertIn("facility", self.admin.post("/api/staff/", data, format="json").data)
        self.assertIn("facility", self.admin.patch(f"/api/staff/{self.midwife.pk}/", {"facility": None}, format="json").data)
        lost = self.login(self.person("lost", None, "In charge"))
        self.assertEqual(lost.get("/api/staff/").status_code, 403)
        self.assertEqual(lost.post("/api/staff/", data, format="json").status_code, 403)

    def test_moving_ends_the_login(self):
        phone = APIClient()
        reply = phone.post("/api/login/", {"username": "margaret", "password": "kotoku-2016"}).data
        self.assertEqual((reply["facility"], reply["facility_name"]), (self.facility.pk, "Kotoku Health Centre"))
        self.assertFalse(reply["sees_everyone"])
        phone.credentials(HTTP_AUTHORIZATION=f"Token {reply['token']}")
        url = f"/api/staff/{self.midwife.pk}/"
        self.admin.patch(url, {"facility": self.facility.pk, "cadre": "nurse"}, format="json")
        self.assertEqual(phone.get("/api/mothers/").status_code, 200)
        self.admin.patch(url, {"facility": self.tema.pk}, format="json")
        self.assertEqual(phone.get("/api/mothers/").status_code, 401)
