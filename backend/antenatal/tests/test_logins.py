"""Guessing passwords, using up codes, ending logins, and the audit trail of logins."""

import gzip
import re
from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import Client, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditEntry, LoginCode, MotherToken, StaffCode
from antenatal import models as m

from .test_api import ApiTestCase
from .test_mother_login import PHONE as MOTHERS_PHONE
from .test_mother_login import MotherLoginTestCase, outbox
from .test_staff import PASSWORD, PHONE, StaffTestCase

LOGIN = {"username": "margaret", "password": "kotoku-2016"}


def from_address(number):
    return APIClient(REMOTE_ADDR=f"10.0.{number // 250}.{number % 250 + 1}")


def log_in(password="kotoku-2016", number=1, username="margaret", **extra):
    data = {"username": username, "password": password, **extra}
    return from_address(number).post("/api/login/", data, format="json")


class WrongPasswordsTest(ApiTestCase):
    def test_limit_for_one_account_from_any_address(self):
        codes = [log_in("wrong", number).status_code for number in range(12)]
        self.assertEqual(codes, [400] * 10 + [429] * 2)
        reply = log_in(number=50)  # also the right one, or a guesser would know that it was right
        self.assertEqual(reply.status_code, 429)
        self.assertIn("15 minutes", reply.data["detail"])
        get_user_model().objects.create_user("kofi", password="kotoku-2016")
        self.assertEqual(log_in(username="kofi").status_code, 200)

    def test_known_browser_is_not_locked_out(self):
        device = log_in().data["device"]
        for number in range(12):
            log_in("wrong", number)
        self.assertEqual(log_in(number=60).status_code, 429)
        self.assertEqual(log_in(number=60, device=device).status_code, 200)
        for number in range(10):
            log_in("wrong", number, device=device)  # it has a limit too
        self.assertEqual(log_in(number=60, device=device).status_code, 429)

    def test_known_only_for_its_own_account(self):
        get_user_model().objects.create_user("kofi", password="kotoku-2016")
        kofis = log_in(username="kofi").data["device"]
        for number in range(11):
            log_in("wrong", number)
        for device in (kofis, kofis[:-1] + "x", "nonsense", ""):
            self.assertEqual(log_in(number=60, device=device).status_code, 429, device)
        # A shared computer knows both, once both have logged in there
        self.assertEqual(log_in(username="kofi", number=61, device=kofis).status_code, 200)

    def test_right_password_starts_again(self):
        for _ in range(3):
            self.assertEqual([log_in("wrong", number).status_code for number in range(9)], [400] * 9)
            self.assertEqual(log_in(number=70).status_code, 200)

    def test_unknown_names_look_the_same(self):
        known = [log_in("wrong", number) for number in range(11)]
        unknown = [log_in("wrong", number, "nobody") for number in range(11)]
        self.assertEqual([(r.status_code, r.data) for r in known], [(r.status_code, r.data) for r in unknown])

    def test_phone_number_and_username_share_the_count(self):
        self.user.telephone = PHONE
        self.user.save()
        names = ["margaret", PHONE, "+233244000111", " margaret "]
        codes = [log_in("wrong", number, names[number % 4]).status_code for number in range(11)]
        self.assertEqual(codes[-1], 429)

    def test_admin_site_shares_the_count(self):
        get_user_model().objects.create_superuser("boss", password="boss-pass-1")
        data = {"username": "boss", "password": "wrong"}
        for number in range(10):
            Client(REMOTE_ADDR=f"10.9.0.{number + 1}").post("/admin/login/", data)
        right = {**data, "password": "boss-pass-1"}
        reply = Client(REMOTE_ADDR="10.9.1.1").post("/admin/login/", right)
        self.assertContains(reply, "Too many wrong passwords")
        self.assertEqual(log_in("boss-pass-1", 80, "boss").status_code, 429)

    def test_admin_site_login_works(self):
        get_user_model().objects.create_superuser("boss", password="boss-pass-1")
        for _ in range(3):
            client = Client(REMOTE_ADDR="10.9.1.2")
            client.post("/admin/login/", {"username": "boss", "password": "wrong"})
            client.post("/admin/login/", {"username": "boss", "password": "boss-pass-1"})
            self.assertEqual(client.get("/admin/").status_code, 200)


class OneLoginTest(ApiTestCase):
    def test_new_login_ends_the_old_one(self):
        clients = []
        for _ in range(2):
            client = APIClient()
            client.credentials(HTTP_AUTHORIZATION=f"Token {client.post('/api/login/', LOGIN).data['token']}")
            clients.append(client)
        self.assertEqual([c.get("/api/mothers/").status_code for c in clients], [401, 200])
        # And the first one logging out does not end the second
        self.assertEqual(clients[0].post("/api/logout/").status_code, 401)
        self.assertEqual(clients[1].get("/api/mothers/").status_code, 200)

    def test_wrong_password_ends_nothing(self):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Token {client.post('/api/login/', LOGIN).data['token']}")
        log_in("wrong")
        self.assertEqual(client.get("/api/mothers/").status_code, 200)


class CodesTest(MotherLoginTestCase):
    def later(self):
        for Code in (LoginCode, StaffCode):
            Code.objects.update(created=timezone.now() - timedelta(seconds=61))

    def test_second_text_within_a_minute_is_not_sent(self):
        first = self.code()
        self.assertEqual(self.ask().status_code, 202)
        self.assertEqual(len(outbox), 1)
        self.assertEqual(self.login(first).status_code, 200)  # a stranger who asks does not spoil it

    def test_new_text_at_once_after_too_many_wrong_tries(self):
        code = self.code()
        for _ in range(5):
            self.login(self.wrong(code))
        self.assertEqual(self.login(self.code()).status_code, 200)

    def test_strangers_do_not_use_up_her_codes(self):
        device = self.login(self.code()).data["device"]
        for _ in range(6):
            self.later()
            last = self.ask()
        self.assertEqual(last.status_code, 429)
        self.assertRegex(last.data["detail"], r"in \d+ minutes")
        self.later()
        sent = len(outbox)
        data = {"telephone": MOTHERS_PHONE, "device": device}
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.phone.post("/api/mother/request-code/", data, format="json").status_code, 202)
        self.assertEqual(len(outbox), sent + 1)
        self.assertEqual(self.login(outbox[-1][1]).status_code, 200)


class StaffLogTest(StaffTestCase):
    def entries(self, person):
        user = get_user_model().objects.get(health_worker=person["id"])
        return AuditEntry.objects.filter(table="accounts_user", record_id=user.pk).order_by("pk")

    def last(self, person):
        entry = self.entries(person).last()
        return entry.user, entry.changes

    def test_only_an_administrator_changes_a_number(self):
        other = self.add("Yaw", "0200999888")
        person, client = self.joined(in_charge=True)
        for target in (other, person):
            url = f"/api/staff/{target['id']}/"
            reply = client.patch(url, {"telephone": "0277123456"}, format="json")
            self.assertEqual((reply.status_code, list(reply.data)), (400, ["telephone"]))
            # The rest can be edited, also with the same number sent along
            data = {"cadre": "midwife", "telephone": target["telephone"]}
            self.assertEqual(client.patch(url, data, format="json").status_code, 200)
        # Not by way of removing someone either
        url = f"/api/staff/{other['id']}/"
        client.post(f"{url}remove-access/")
        self.assertEqual(client.patch(url, {"telephone": "0277123456"}, format="json").status_code, 400)
        self.assertEqual(client.post(f"{url}give-access/").status_code, 200)
        self.assertEqual(self.client.patch(url, {"telephone": "0277123456"}, format="json").status_code, 200)
        self.assertEqual(get_user_model().objects.get(health_worker=other["id"]).telephone, "0277123456")

    def test_in_charge_gives_a_first_number(self):
        worker = m.HealthWorker.objects.create(full_name="Ama", cadre="nurse", facility=self.facility)
        _, client = self.joined(in_charge=True)
        reply = client.patch(f"/api/staff/{worker.pk}/", {"telephone": "0277123456"}, format="json")
        self.assertEqual((reply.status_code, reply.data["login"]), (200, "waiting"))

    def test_every_change_is_written_down(self):
        person = self.add()
        url = f"/api/staff/{person['id']}/"
        first = self.entries(person).first()
        self.assertEqual((first.user, first.action, first.changes["telephone"]), (self.admin, "add", [None, PHONE]))
        self.client.patch(url, {"in_charge": True}, format="json")
        self.assertEqual(self.last(person), (self.admin, {"groups": [None, ["In charge"]]}))
        self.client.patch(url, {"in_charge": False}, format="json")
        self.assertEqual(self.last(person), (self.admin, {"groups": [["In charge"], None]}))
        self.client.patch(url, {"telephone": "0277123456"}, format="json")
        self.assertEqual(self.last(person), (self.admin, {"telephone": [PHONE, "0277123456"]}))
        self.client.post(f"{url}remove-access/")
        user, changes = self.last(person)
        self.assertEqual((user, changes["is_active"], changes["telephone"]), (self.admin, [True, False], ["0277123456", None]))
        self.client.post(f"{url}give-access/")
        self.assertEqual(self.last(person)[1]["is_active"], [False, True])
        before = self.entries(person).count()
        self.client.patch(url, {"cadre": "nurse"}, format="json")  # changes nothing
        self.assertEqual(self.entries(person).count(), before)

    def test_own_password_change_names_the_person_and_hides_the_password(self):
        person, _ = self.joined()
        user = get_user_model().objects.get(health_worker=person["id"])
        self.assertEqual(self.last(person), (user, {"password": [None, "changed"]}))
        written = str(list(AuditEntry.objects.values()))
        for secret in (user.password, PASSWORD, "pbkdf2"):
            self.assertNotIn(secret, written)
        before = self.entries(person).count()
        self.log_in()
        self.assertEqual(self.entries(person).count(), before)

    def test_admin_site_changes_are_written_down_and_shown(self):
        person = self.add()
        user = get_user_model().objects.get(health_worker=person["id"])
        client = Client()
        client.force_login(self.admin)
        form = client.get(f"/admin/accounts/user/{user.pk}/change/").context["adminform"].form
        data = {name: form[name].value() or "" for name in form.fields if name not in ("password", "last_login", "date_joined")}
        data |= {"date_joined_0": "2026-01-01", "date_joined_1": "10:00", "is_superuser": "on", "is_active": "on", "groups": [], "user_permissions": []}
        reply = client.post(f"/admin/accounts/user/{user.pk}/change/", {k: v for k, v in data.items() if v is not False})
        self.assertEqual(reply.status_code, 302, getattr(reply, "context", None) and reply.context["errors"])
        changes = [entry.changes for entry in self.entries(person) if entry.user == self.admin]
        self.assertIn([False, True], [change.get("is_superuser") for change in changes])
        self.assertIn({"groups": [["Health worker"], None]}, changes)
        page = client.get("/admin/accounts/auditentry/?table=accounts_user")
        self.assertContains(page, "is_superuser: False → True")
        self.assertContains(page, "Esi Owusu")

    def test_from_the_group_side(self):
        person = self.add()
        user = get_user_model().objects.get(health_worker=person["id"])
        group = user.groups.get()
        group.user_set.remove(user)
        self.assertEqual(self.last(person)[1], {"groups": [["Health worker"], None]})
        group.user_set.add(user)
        user.groups.clear()
        self.assertEqual(self.last(person)[1], {"groups": [["Health worker"], None]})

    def test_code_opens_a_locked_login(self):
        self.joined()
        for number in range(12):
            log_in("wrong", number, PHONE)
        self.assertEqual(log_in(PASSWORD, 90, PHONE).status_code, 429)
        self.ask()
        self.assertEqual(self.choose(outbox[-1][1], "another-Good-1").status_code, 200)
        self.assertEqual(log_in("another-Good-1", 90, PHONE).status_code, 200)

    def test_staff_codes_are_not_used_up(self):
        self.add()
        self.ask()
        device = self.choose(outbox[-1][1]).data["device"]
        for _ in range(6):
            StaffCode.objects.update(created=timezone.now() - timedelta(seconds=61))
            last = self.ask()
        self.assertEqual(last.status_code, 429)
        data = {"telephone": PHONE, "device": device}
        self.assertEqual(APIClient().post("/api/login/request-code/", data, format="json").status_code, 202)


class PrivacyTest(ApiTestCase):
    def test_nothing_from_the_api_is_kept_by_the_browser(self):
        for reply in (
            self.client.get("/api/mothers/"),
            self.client.get("/api/mothers/999/"),
            APIClient().get("/api/mothers/"),
            APIClient().post("/api/login/", LOGIN),
            self.client.options("/api/mothers/"),
        ):
            self.assertEqual(reply["Cache-Control"], "no-store")

    def test_who_may_delete(self):
        paths = ["mothers", "visits", "lab-results", "facilities", "visit-counselling"]
        found = {path: self.client.options(f"/api/{path}/").data["can_delete"] for path in paths}
        self.assertEqual(found, {**dict.fromkeys(paths, False), "visit-counselling": True})
        self.client.force_authenticate(get_user_model().objects.create_superuser("boss", password="x"))
        for path in paths:
            self.assertTrue(self.client.options(f"/api/{path}/").data["can_delete"], path)
        self.assertFalse(self.client.options("/api/staff/").data["can_delete"])

    def test_note_for_staff_only(self):
        mother, pregnancy = self.register()
        visit = self.visit(pregnancy, "2016-05-17")["id"]
        self.post("progress-notes", {"visit": visit, "note": "Eats well"})
        hidden = self.post("progress-notes", {"visit": visit, "note": "Bruises on her arm", "staff_only": True})
        m.Mother.objects.filter(pk=mother).update(telephone="0200111222")
        _, key = MotherToken.make(m.Mother.objects.get(pk=mother))
        read = lambda: APIClient().get("/api/mother/book/", HTTP_AUTHORIZATION=f"Mother {key}")  # noqa: E731
        notes = read().data["books"][0]["visits"][0]["progress_notes"]
        self.assertEqual([note["note"] for note in notes], ["Eats well"])
        self.assertNotIn("Bruises", read().content.decode())
        self.assertEqual(len(self.get("progress-notes", visit=visit)["results"]), 2)
        self.client.patch(f"/api/progress-notes/{hidden['id']}/", {"staff_only": False}, format="json")
        self.assertIn("Bruises", read().content.decode())


class AdminCautionTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        _, self.pregnancy = self.register()
        self.site = Client()
        self.boss = get_user_model().objects.create_superuser("boss", password="x")
        self.site.force_login(self.boss)

    def send(self, url, **data):
        page = self.site.get(url)
        fields = {}
        for form in [page.context["adminform"].form, *(f for s in page.context["inline_admin_formsets"] for f in [s.formset.management_form])]:
            for name in form.fields:
                value = form[name].value()
                if value is not None and value is not False:
                    fields[form.add_prefix(name)] = value
        return self.site.post(url, {**fields, **data})

    def test_visit(self):
        url = "/admin/antenatal/ancvisit/add/"
        data = {
            "registration": self.pregnancy, "visit_date": "2016-05-17", "facility": self.facility.pk,
            "health_worker": self.midwife.pk, "visit_type": "routine", "dewormer_given": "on",
        }  # fmt: skip
        self.assertContains(self.send(url, **data), "she is 8 weeks pregnant")
        self.assertFalse(m.AncVisit.objects.exists())
        self.assertEqual(self.send(url, **data, caution_reason="Seen in the paper book").status_code, 302)
        entry = AuditEntry.objects.get(action="confirm")
        self.assertEqual((entry.user, entry.changes["reason"][1]), (self.boss, "Seen in the paper book"))
        # Editing something else does not ask again
        visit = m.AncVisit.objects.get()
        self.assertEqual(self.send(f"/admin/antenatal/ancvisit/{visit.pk}/change/", weight_kg="61").status_code, 302)
        visit.refresh_from_db()
        self.assertEqual((visit.weight_kg, AuditEntry.objects.filter(action="confirm").count()), (61, 1))

    def test_mother(self):
        url, data = "/admin/antenatal/mother/add/", {"full_name": "Efua", "date_of_birth": "1950-01-01"}
        self.assertContains(self.send(url, **data), "Check the date")
        self.assertEqual(self.send(url, **data, caution_reason="Checked her card").status_code, 302)
        self.assertEqual(self.send(url, full_name="Akos", date_of_birth="1995-01-01").status_code, 302)
        # What can never be true is refused with a reason too
        self.assertEqual(self.send(url, full_name="Yaa", date_of_birth="2100-01-01", caution_reason="Yes").status_code, 200)

    def test_skipped_dose_is_told(self):
        url = f"/admin/antenatal/pregnancy/{self.pregnancy}/change/"
        reply = self.site.get(url)
        prefix = reply.context["inline_admin_formsets"][0].formset.prefix
        self.send(url, **{f"{prefix}-TOTAL_FORMS": 1, f"{prefix}-0-dose_no": 2, f"{prefix}-0-pregnancy": self.pregnancy})
        self.assertEqual(m.TdVaccination.objects.count(), 1)
        self.assertContains(self.site.get(url), "Not recorded in this pregnancy yet: dose 1")


class BackupTest(TransactionTestCase):
    # Emptying the tables cannot be rolled back on MySQL
    serialized_rollback = True

    def test_save_and_bring_back(self):
        facility = m.HealthFacility.objects.create(name="Kotoku", facility_type="chps", region="Ashanti", district="Kumasi")
        mother = m.Mother.objects.create(full_name="Akosua Ɔfɔri", telephone="0200111222", added_by_facility=facility)
        user = get_user_model().objects.create_superuser("boss", password="boss-pass-1")
        MotherToken.make(mother)
        tests = m.LabTest.objects.count()
        written = AuditEntry.objects.count()
        with TemporaryDirectory() as folder:
            strange = Path(folder, "holiday.json.gz")
            strange.touch()
            for day in range(1, 5):
                Path(folder, f"antenatal-2020-01-0{day}-000000.json.gz").touch()
            out = StringIO()
            call_command("backup", folder, keep=3, stdout=out)
            names = sorted(path.name for path in Path(folder).iterdir())
            self.assertEqual(names[:2] + names[3:], ["antenatal-2020-01-03-000000.json.gz", "antenatal-2020-01-04-000000.json.gz", strange.name])
            self.assertRegex(out.getvalue(), r"Saved \d+ records")
            self.assertTrue(re.fullmatch(r"antenatal-[\d-]+\.json\.gz", names[2]))
            path = Path(folder, names[2])
            self.assertNotIn("mothertoken", gzip.open(path, "rt", encoding="utf-8").read())
            call_command("flush", interactive=False, verbosity=0)
            self.assertFalse(m.Mother.objects.exists())
            call_command("loaddata", path, verbosity=0)
        self.assertEqual(m.Mother.objects.get().full_name, "Akosua Ɔfɔri")
        self.assertEqual((m.LabTest.objects.count(), AuditEntry.objects.count()), (tests, written))
        self.assertTrue(get_user_model().objects.get(pk=user.pk).check_password("boss-pass-1"))

    def test_missing_folder(self):
        with self.assertRaises(CommandError):
            call_command("backup", "no/such/folder")
