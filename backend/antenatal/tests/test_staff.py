"""Adding staff with one form, and logging in with a phone number and password."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import override_settings
from rest_framework.test import APIClient

from accounts import sms
from accounts.models import StaffCode
from antenatal import models as m

from .test_api import ApiTestCase
from .test_mother_login import fake_sms, outbox

PHONE = "0244000111"
PASSWORD = "sunny-Kotoku-41"


@override_settings(SMS_BACKEND=f"{fake_sms.__module__}.fake_sms")
class StaffTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()
        outbox.clear()
        patcher = patch("accounts.sms.send_in_background", sms._send)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.admin = get_user_model().objects.create_superuser("boss", password="boss-pass-1")
        self.client.force_authenticate(self.admin)

    def add(self, name="Esi Owusu", telephone=PHONE, expect=201, **extra):
        data = {"full_name": name, "telephone": telephone, "cadre": "nurse", "facility": self.facility.pk, **extra}
        return self.post("staff", data, expect)

    def ask(self, telephone=PHONE):
        with self.captureOnCommitCallbacks(execute=True):
            return APIClient().post("/api/login/request-code/", {"telephone": telephone}, format="json")

    def choose(self, code, password=PASSWORD, telephone=PHONE):
        data = {"telephone": telephone, "code": code, "password": password}
        return APIClient().post("/api/login/set-password/", data, format="json")

    def log_in(self, name=PHONE, password=PASSWORD):
        return APIClient().post("/api/login/", {"username": name, "password": password}, format="json")

    def joined(self, **extra):
        """Someone who was added and has chosen a password: their record and a client that is logged in."""
        person = self.add(**extra)
        self.ask()
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Token {self.choose(outbox[-1][1]).data['token']}")
        return person, client


class StaffTest(StaffTestCase):
    def test_from_one_form_to_a_signed_visit(self):
        Group.objects.all().delete()  # nobody ran create_roles
        person = self.add(telephone="+233 24 400 0111")
        self.assertEqual((person["telephone"], person["login"], person["in_charge"]), (PHONE, "waiting", False))
        self.assertEqual(self.log_in(password="").status_code, 400)
        self.assertEqual(self.ask("024 400 0111").status_code, 202)
        reply = self.choose(outbox[-1][1])
        self.assertEqual((reply.status_code, reply.data["name"], reply.data["manages_staff"]), (200, "Esi Owusu", False))
        self.assertEqual(self.get(f"staff/{person['id']}")["login"], "active")
        reply = self.log_in("+233244000111")
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {reply.data['token']}")
        _, pregnancy = self.register()
        visit = {"registration": pregnancy, "visit_date": "2016-05-17", "facility": self.facility.pk}
        self.assertEqual(self.post("visits", visit)["health_worker"], person["id"])

    def test_health_workers_do_not_manage_staff(self):
        person, client = self.joined()
        for phone in (client, APIClient()):
            self.assertIn(phone.get("/api/staff/").status_code, (401, 403))
            self.assertIn(phone.post("/api/staff/", {}, format="json").status_code, (401, 403))
            url = f"/api/staff/{person['id']}/"
            self.assertIn(phone.patch(url, {"in_charge": True}, format="json").status_code, (401, 403))
            self.assertIn(phone.post(f"{url}remove-access/").status_code, (401, 403))

    def test_in_charge(self):
        person, client = self.joined(in_charge=True)
        data = {"full_name": "Yaw", "telephone": "0200999888", "cadre": "midwife"}
        self.assertEqual(client.post("/api/staff/", data, format="json").status_code, 201)
        self.assertEqual(client.post("/api/facilities/", {"name": "New", "facility_type": "chps"}).status_code, 403)
        own = f"/api/staff/{person['id']}/"
        self.assertEqual(client.patch(own, {"in_charge": False}, format="json").status_code, 400)
        self.assertEqual(client.post(f"{own}remove-access/").status_code, 400)
        # Does not reach administrators, nor sign for others
        self.admin.health_worker = m.HealthWorker.objects.create(full_name="Boss", cadre="doctor", facility=self.facility)
        self.admin.save()
        boss = f"/api/staff/{self.admin.health_worker_id}/"
        self.assertEqual(client.patch(boss, {"cadre": "nurse"}, format="json").status_code, 403)
        self.assertEqual(client.patch(boss, {"telephone": "0200777666"}, format="json").status_code, 400)
        self.assertEqual(client.post(f"{boss}remove-access/").status_code, 403)
        self.assertEqual(client.patch(f"/api/health-workers/{self.midwife.pk}/", {"full_name": "X"}).status_code, 403)

    def test_remove_and_give_back(self):
        person, client = self.joined()
        self.ask()
        code = outbox[-1][1]
        self.assertEqual(self.client.post(f"/api/staff/{person['id']}/remove-access/").data["login"], "removed")
        self.assertEqual(client.get("/api/mothers/").status_code, 401)
        self.assertEqual(self.log_in().status_code, 400)
        self.assertEqual(self.choose(code).status_code, 400)
        sent = len(outbox)
        self.ask()
        self.assertEqual(len(outbox), sent)
        # Editing does not let them in again
        reply = self.client.patch(f"/api/staff/{person['id']}/", {"full_name": "Esi O.", "telephone": PHONE}, format="json")
        self.assertEqual(reply.data["login"], "removed")
        self.assertEqual(self.client.post(f"/api/staff/{person['id']}/give-access/").data["login"], "waiting")
        self.assertEqual(self.log_in().status_code, 400)  # not with the old password
        self.ask()
        self.assertEqual(self.choose(outbox[-1][1]).status_code, 200)

    def test_one_number_for_one_person(self):
        first = self.add()
        self.assertIn("telephone", self.add("Yaw", expect=400))
        self.add("Yaw", "12", expect=400)
        self.client.post(f"/api/staff/{first['id']}/remove-access/")
        self.add("Yaw")  # the number has a new owner
        reply = self.client.post(f"/api/staff/{first['id']}/give-access/")
        self.assertEqual((reply.status_code, list(reply.data)), (400, ["telephone"]))

    def test_someone_already_on_the_list_gets_a_login(self):
        worker = m.HealthWorker.objects.create(full_name="Ama", cadre="nurse")
        self.assertEqual(self.get(f"staff/{worker.pk}")["login"], "none")
        data = {"telephone": PHONE, "facility": self.facility.pk}
        reply = self.client.patch(f"/api/staff/{worker.pk}/", data, format="json")
        self.assertEqual(reply.data["login"], "waiting")
        # And who had a username can go on using it
        self.client.patch(f"/api/staff/{self.midwife.pk}/", {"telephone": "0200111222"}, format="json")
        for name in ("margaret", "0200111222"):
            self.assertEqual(self.log_in(name, "kotoku-2016").status_code, 200)

    def test_new_password_ends_older_logins(self):
        _, client = self.joined()
        self.ask()
        code = outbox[-1][1]
        self.assertIn("password", self.choose(code, "12345678").data)
        self.assertEqual(client.get("/api/mothers/").status_code, 200)
        self.assertEqual(self.choose(code, "another-Good-1").status_code, 200)
        self.assertEqual(self.choose(code, "another-Good-2").status_code, 400)
        self.assertEqual(client.get("/api/mothers/").status_code, 401)
        self.assertEqual(self.log_in().status_code, 400)
        self.assertEqual(self.log_in(password="another-Good-1").status_code, 200)

    def test_codes_run_out(self):
        self.add()
        self.ask()
        code = outbox[-1][1]
        with patch("accounts.models.timezone.now", return_value=StaffCode.objects.get().created + timedelta(seconds=600)):
            self.assertEqual(self.choose(code).status_code, 400)
        for _ in range(5):
            self.choose(f"{(int(code) + 1) % 1_000_000:06}")
        self.assertEqual(self.choose(code).status_code, 400)

    def test_changed_number_ends_the_code(self):
        person = self.add()
        self.ask()
        self.client.patch(f"/api/staff/{person['id']}/", {"telephone": "0200999888"}, format="json")
        self.assertEqual(self.choose(outbox[-1][1]).status_code, 400)

    def test_strangers_learn_nothing(self):
        self.add()
        known, unknown = self.ask(), self.ask("0200999888")
        self.assertEqual((known.status_code, known.data), (unknown.status_code, unknown.data))
        self.assertEqual(len(outbox), 1)
        self.assertEqual(self.choose("123456", "x").data, self.choose("123456", "x", "0200999888").data)

    def test_a_phone_does_not_open_an_administrator(self):
        self.admin.telephone = PHONE
        self.admin.health_worker = m.HealthWorker.objects.create(full_name="Boss", cadre="doctor")
        self.admin.save()
        self.ask()
        self.assertEqual(outbox, [])
        self.assertEqual(self.log_in(password="boss-pass-1").status_code, 200)

    def test_mothers_codes_are_separate(self):
        m.Mother.objects.create(full_name="Esi", telephone=PHONE)
        self.add()
        with self.captureOnCommitCallbacks(execute=True):
            APIClient().post("/api/mother/request-code/", {"telephone": PHONE}, format="json")
        self.assertEqual(self.choose(outbox[-1][1]).status_code, 400)
