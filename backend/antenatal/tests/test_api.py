"""The guide's Nancy Mensah example, entered through the API as a midwife would."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from antenatal import models as m


# The real password hash is slow on purpose, which only wastes time here
@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ApiTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("create_roles", stdout=StringIO())
        cls.facility = m.HealthFacility.objects.create(
            name="Kotoku Health Centre", facility_type="health_centre", region="Greater Accra", district="Ablekuma South"
        )
        cls.midwife = m.HealthWorker.objects.create(
            full_name="Margaret Awuni", cadre="midwife", facility=cls.facility
        )
        cls.user = get_user_model().objects.create_user("margaret", password="kotoku-2016", health_worker=cls.midwife)
        cls.user.groups.add(Group.objects.get(name="Health worker"))

    def setUp(self):
        cache.clear()  # the login limit is counted in the cache
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def post(self, path, data, expect=201):
        response = self.client.post(f"/api/{path}/", data, format="json")
        self.assertEqual(response.status_code, expect, response.data)
        return response.data

    def get(self, path, **params):
        response = self.client.get(f"/api/{path}/", params)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def register(self, **extra):
        """A mother with one registered pregnancy. Returns the ids."""
        mother = self.post("mothers", {"full_name": "Nancy Mensah", "date_of_birth": "1987-02-22"})["id"]
        pregnancy = self.post("pregnancies", {"mother": mother, "pregnancy_no": 3})["id"]
        self.post(
            "registrations",
            {
                "pregnancy": pregnancy,
                "facility": self.facility.pk,
                "register_serial_no": "705",
                "facility_registration_no": "501/16",
                "book_issued_on": "2016-05-17",
                "lmp_date": "2016-03-20",
                "edd_method": "lmp",
                "height_cm": "152.6",
                **extra,
            },
        )
        return mother, pregnancy

    def visit(self, pregnancy, day, expect=201, **extra):
        data = {
            "registration": pregnancy,
            "visit_date": day,
            "facility": self.facility.pk,
            "health_worker": self.midwife.pk,
            **extra,
        }
        return self.post("visits", data, expect)


class NancyTest(ApiTestCase):
    def test_full_story(self):
        mother, pregnancy = self.register()
        self.post("spouses", {"mother": mother, "full_name": "Felix Mensah", "telephone": "0200111222"})
        self.client.patch(f"/api/mothers/{mother}/", {"emergency_contact_is_spouse": True}, format="json")
        self.assertEqual(
            self.get(f"mothers/{mother}")["emergency_contact"], {"name": "Felix Mensah", "phone": "0200111222"}
        )

        # Past pregnancies: one birth, one miscarriage
        first = self.post("pregnancies", {"mother": mother, "pregnancy_no": 1})["id"]
        self.post("deliveries", {"pregnancy": first, "reported_gestation_weeks": 38, "place_type": "health_centre"})
        self.post("babies", {"delivery": first, "outcome": "live_birth", "delivery_mode": "assisted_vaginal"})
        second = self.post("pregnancies", {"mother": mother, "pregnancy_no": 2})["id"]
        self.post("deliveries", {"pregnancy": second, "reported_gestation_weeks": 12, "place_type": "home"})
        self.post("babies", {"delivery": second, "outcome": "miscarriage"})

        # First-visit checklists, sent as one list
        items = self.get("checklist-items")["results"]
        answers = [{"registration": pregnancy, "item": item["id"], "is_flagged": False} for item in items]
        self.assertEqual(len(self.post("checklist-answers", answers)), 32)

        visits = [
            ("2016-05-17", "50", False),
            ("2016-06-14", "51.5", False),
            ("2016-07-20", "53", True),
            ("2016-08-17", "55", True),
            ("2016-09-21", "56.5", False),
            ("2016-10-19", "58", True),
        ]
        for day, weight, ipt in visits:
            created = self.visit(pregnancy, day, weight_kg=weight, ipt_sp_given=ipt)
        self.assertEqual((created["anc_no"], created["ipt_dose_no"]), (6, 3))
        rows = self.get("visits", registration=pregnancy)["results"]
        self.assertEqual([r["gestation_weeks"] for r in rows], [8, 12, 17, 21, 26, 30])
        self.assertEqual([r["trimester"] for r in rows], [1, 1, 2, 2, 2, 3])
        self.assertEqual([r["anc_no"] for r in rows], [1, 2, 3, 4, 5, 6])
        self.assertEqual([r["ipt_dose_no"] for r in rows], [None, None, 1, 2, None, 3])

        hb = m.LabTest.objects.get(code="HB")
        for day, value, abnormal in [("2016-05-17", 12, False), ("2016-10-04", 11, False), ("2016-11-29", 10.5, True)]:
            result = self.post(
                "lab-results", {"registration": pregnancy, "test": hb.pk, "sampled_on": day, "numeric_value": value}
            )
            self.assertIs(result["is_abnormal"], abnormal)
        nutrition = self.post("nutrition-counselling", {"visit": created["id"], "health_worker": self.midwife.pk})
        self.assertEqual(nutrition["haemoglobin"]["value"], "11.00")
        self.assertEqual(nutrition["haemoglobin"]["category"], "normal")

        summary = self.get(f"registrations/{pregnancy}/summary")
        self.assertEqual(summary["edd"], "2016-12-25")
        self.assertEqual(
            summary["booking_bmi"],
            {
                "anc1_weight_kg": "50.0",
                "bmi": "21.5",
                "category": "normal",
                "desired_weight_min_kg": "61.5",
                "desired_weight_max_kg": "66.0",
            },
        )
        self.assertEqual(
            summary["obstetric_history"],
            {"pregnancies": 3, "births": 1, "spontaneous_abortions": 1, "induced_abortions": 0},
        )
        self.assertEqual(summary["coc_card"]["anc_visits"], 6)
        self.assertTrue(summary["coc_card"]["anc1_by_12_weeks"])
        self.assertEqual(summary["coc_card"]["hb_tests"], 3)

        # The birth, with twins to check that they stay one delivery
        self.post(
            "deliveries", {"pregnancy": pregnancy, "facility": self.facility.pk, "attendant_worker": self.midwife.pk}
        )
        for number in (1, 2):
            self.post(
                "babies",
                {"delivery": pregnancy, "baby_no": number, "outcome": "live_birth", "outcome_date": "2016-12-13"},
            )
        delivery = self.get(f"deliveries/{pregnancy}")
        self.assertEqual(delivery["gestation_weeks"], 38)
        self.assertEqual(delivery["number_of_babies"], 2)
        self.assertEqual((delivery["place"], delivery["attendant"]), ("health_centre", "midwife"))


class RulesTest(ApiTestCase):
    def test_visit_needs_a_registered_pregnancy(self):
        mother = self.post("mothers", {"full_name": "Ama"})["id"]
        past = self.post("pregnancies", {"mother": mother, "pregnancy_no": 1})["id"]
        self.assertIn("registration", self.visit(past, "2016-05-17", expect=400))

    def test_visit_rules(self):
        _, pregnancy = self.register()
        self.visit(pregnancy, "2016-05-17", expect=400, bp_systolic=110)
        self.visit(pregnancy, "2016-05-17", expect=400, bp_systolic=70, bp_diastolic=110)
        self.visit(pregnancy, "2016-05-17", expect=400, next_visit_date="2016-05-01")
        self.visit(pregnancy, "2016-05-17", expect=400, weight_kg="5")
        self.visit(pregnancy, "2016-05-17")
        self.visit(pregnancy, "2016-05-17", expect=400)

    def test_lab_result_must_fit_the_test(self):
        _, pregnancy = self.register()
        hb, hiv = m.LabTest.objects.get(code="HB"), m.LabTest.objects.get(code="HIV")
        rh_positive = m.LabTestOption.objects.get(test__code="RH", option_code="positive")
        base = {"registration": pregnancy, "sampled_on": "2016-05-17"}
        self.assertIn("option", self.post("lab-results", {**base, "test": hiv.pk, "option": rh_positive.pk}, 400))
        self.assertIn("numeric_value", self.post("lab-results", {**base, "test": hiv.pk, "numeric_value": 5}, 400))
        pending = self.post("lab-results", {**base, "test": hb.pk})
        self.assertTrue(pending["is_pending"])

    def test_one_current_spouse(self):
        mother = self.post("mothers", {"full_name": "Ama"})["id"]
        first = self.post("spouses", {"mother": mother, "full_name": "Kofi"})["id"]
        self.post("spouses", {"mother": mother, "full_name": "Yaw"}, 400)
        self.client.patch(f"/api/spouses/{first}/", {"is_current": False}, format="json")
        self.post("spouses", {"mother": mother, "full_name": "Yaw"})

    def test_edd_method_needs_its_date(self):
        mother = self.post("mothers", {"full_name": "Ama"})["id"]
        pregnancy = self.post("pregnancies", {"mother": mother, "pregnancy_no": 1})["id"]
        self.post(
            "registrations",
            {
                "pregnancy": pregnancy,
                "facility": self.facility.pk,
                "register_serial_no": "1",
                "book_issued_on": "2016-05-17",
                "edd_method": "scan",
            },
            400,
        )

    def test_registration_cannot_move_to_another_pregnancy(self):
        mother, pregnancy = self.register()
        other = m.Pregnancy.objects.create(mother_id=mother, pregnancy_no=4).pk
        response = self.client.patch(f"/api/registrations/{pregnancy}/", {"pregnancy": other}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(m.AntenatalRegistration.objects.count(), 1)

    def test_each_pregnancy_has_its_own_td_doses(self):
        mother, pregnancy = self.register()
        other = self.post("pregnancies", {"mother": mother, "pregnancy_no": 2})["id"]
        self.post("td-vaccinations", {"pregnancy": pregnancy, "dose_no": 1, "given_on": "2016-05-17", "batch_no": "A1"})
        self.post("td-vaccinations", {"pregnancy": pregnancy, "dose_no": 1}, 400)
        self.post("td-vaccinations", {"pregnancy": other, "dose_no": 1})
        self.post("td-vaccinations", {"pregnancy": other, "dose_no": 2})
        self.assertEqual(self.get("td-vaccinations", pregnancy=pregnancy)["count"], 1)
        self.assertEqual(self.get("td-vaccinations", pregnancy__mother=mother)["count"], 3)
        self.assertEqual(self.get(f"registrations/{pregnancy}/summary")["coc_card"]["td_doses"], 1)

    def test_malaria_prevention_and_deworming(self):
        """Parts 8 and 9 of the follow-up pages, with the dates of the guide's example."""
        _, pregnancy = self.register()
        self.visit(pregnancy, "2016-05-17", llin_supplied=True)
        for day in ("2016-07-26", "2016-08-23"):
            self.visit(pregnancy, day, ipt_sp_given=True)
        self.visit(pregnancy, "2016-10-04", ipt_sp_given=True, dewormer_given=True)
        test = m.LabTest.objects.get(code="G6PD")
        self.assertEqual({o.option_code for o in test.options.all()}, {"no_defect", "partial_defect", "full_defect"})
        option = test.options.get(option_code="no_defect").pk
        self.post("lab-results", {"registration": pregnancy, "test": test.pk, "sampled_on": "2016-05-17", "option": option})
        visits = self.get("visits", registration=pregnancy)["results"]
        ipt = {v["ipt_dose_no"]: (str(v["visit_date"]), v["gestation_weeks"]) for v in visits if v["ipt_sp_given"]}
        self.assertEqual(ipt, {1: ("2016-07-26", 18), 2: ("2016-08-23", 22), 3: ("2016-10-04", 28)})
        self.assertEqual([str(v["visit_date"]) for v in visits if v["llin_supplied"]], ["2016-05-17"])
        self.assertEqual([str(v["visit_date"]) for v in visits if v["dewormer_given"]], ["2016-10-04"])

    def test_empty_text_is_stored_as_null(self):
        for name in ("Ama", "Esi"):  # two mothers without an NHIS number must not clash
            mother = self.post("mothers", {"full_name": name, "nhis_no": ""})["id"]
            self.assertIsNone(m.Mother.objects.get(pk=mother).nhis_no)

    def test_repeated_entry_in_a_list_saves_nothing(self):
        _, pregnancy = self.register()
        answer = {"registration": pregnancy, "item": m.ChecklistItem.objects.first().pk, "is_flagged": True}
        self.post("checklist-answers", [answer, answer], 400)
        self.assertEqual(m.ChecklistAnswer.objects.count(), 0)

    def test_database_refuses_bad_values_on_its_own(self):
        mother = m.Mother.objects.create(full_name="Ama")
        pregnancy = m.Pregnancy.objects.create(mother=mother, pregnancy_no=1)
        for dose in (0, 6):
            with self.assertRaises(IntegrityError), transaction.atomic():
                m.TdVaccination.objects.create(pregnancy=pregnancy, dose_no=dose)
        delivery = m.Delivery.objects.create(pregnancy=pregnancy)
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.Baby.objects.create(delivery=delivery, outcome="unknown")
        m.Spouse.objects.create(mother=mother, full_name="Kofi", is_current=False)
        m.Spouse.objects.create(mother=mother, full_name="Kwame", is_current=False)
        m.Spouse.objects.create(mother=mother, full_name="Yaw")
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.Spouse.objects.create(mother=mother, full_name="Kojo")

    def test_address_is_stored_on_the_mother(self):
        address = {"region": "Greater Accra", "district": "Ablekuma South", "sub_district": ""}
        mother = self.post("mothers", {"full_name": "Nancy Mensah", "house_address": "A5, Dansoman", **address})
        self.assertEqual((mother["region"], mother["district"]), ("Greater Accra", "Ablekuma South"))
        self.assertEqual(self.get("mothers", region="Greater Accra")["count"], 1)
        self.post("mothers", {"full_name": "Ama", "region": "Accra"}, 400)

    def test_record_in_use_cannot_be_deleted(self):
        self.client.force_authenticate(get_user_model().objects.create_superuser("admin", password="x"))
        self.assertEqual(self.client.delete(f"/api/facilities/{self.facility.pk}/").status_code, 409)


class AccessTest(ApiTestCase):
    def test_login_is_required(self):
        anonymous = APIClient()
        for path in ("mothers", "visits", "docs", "schema"):
            self.assertIn(anonymous.get(f"/api/{path}/").status_code, (401, 403), path)

    def test_login_logout(self):
        client = APIClient()
        self.assertEqual(client.post("/api/login/", {"username": "margaret", "password": "no"}).status_code, 400)
        reply = client.post("/api/login/", {"username": "margaret", "password": "kotoku-2016"})
        self.assertEqual(reply.data["health_worker"], self.midwife.pk)
        client.credentials(HTTP_AUTHORIZATION=f"Token {reply.data['token']}")
        self.assertEqual(client.get("/api/mothers/").status_code, 200)
        self.assertEqual(client.post("/api/logout/").status_code, 204)
        self.assertEqual(client.get("/api/mothers/").status_code, 401)

    def test_login_attempts_are_limited(self):
        client = APIClient()
        codes = [client.post("/api/login/", {"username": "x", "password": "y"}).status_code for _ in range(11)]
        self.assertEqual(codes[-1], 429)

    def test_health_worker_limits(self):
        mother, _ = self.register()
        self.assertEqual(self.client.delete(f"/api/mothers/{mother}/").status_code, 403)
        self.post("facilities", {"name": "New", "facility_type": "chps"}, 403)

    def test_user_without_a_role_sees_nothing(self):
        self.client.force_authenticate(get_user_model().objects.create_user("new", password="x"))
        self.assertEqual(self.client.get("/api/mothers/").status_code, 403)


class PagesTest(ApiTestCase):
    def test_admin_and_docs_open(self):
        self.register()
        admin = get_user_model().objects.create_superuser("admin", password="x")
        self.client.force_authenticate(None)
        self.client.force_login(admin)
        self.assertEqual(self.client.get("/api/docs/").status_code, 200)
        self.assertEqual(self.client.get("/api/schema/").status_code, 200)
        from django.contrib import admin as site

        for model in site.site._registry:
            base = f"/admin/{model._meta.app_label}/{model._meta.model_name}/"
            self.assertEqual(self.client.get(base).status_code, 200, base)
            if model._meta.app_label == "antenatal":
                self.assertEqual(self.client.get(base + "add/").status_code, 200, base)
                self.assertEqual(self.client.get(base + "?q=a").status_code, 200, base)
