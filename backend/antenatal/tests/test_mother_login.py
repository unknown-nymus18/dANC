"""Mothers log in with a code sent to their phone."""

import json
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import sms
from accounts.models import AuditEntry, LoginCode, MotherToken
from antenatal import models as m

from .test_api import ApiTestCase

PHONE = "0200111222"
outbox = []


def fake_sms(telephone, code):
    outbox.append((telephone, code))


@override_settings(SMS_BACKEND=f"{__name__}.fake_sms")
class MotherLoginTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()
        outbox.clear()
        self.mother = m.Mother.objects.create(full_name="Ama", telephone=PHONE)
        self.phone = APIClient()
        # Send at once, and not from another thread
        patcher = patch("accounts.sms.send_in_background", sms._send)
        patcher.start()
        self.addCleanup(patcher.stop)

    def ask(self, telephone=PHONE):
        with self.captureOnCommitCallbacks(execute=True):
            return self.phone.post("/api/mother/request-code/", {"telephone": telephone}, format="json")

    def code(self):
        self.assertEqual(self.ask().status_code, 202)
        return outbox[-1][1]

    def login(self, code, telephone=PHONE):
        return self.phone.post("/api/mother/login/", {"telephone": telephone, "code": code}, format="json")

    def wrong(self, code):
        return f"{(int(code) + 1) % 1_000_000:06}"

    def me(self, token):
        return APIClient().get("/api/mother/me/", HTTP_AUTHORIZATION=f"Mother {token}")


class MotherLoginTest(MotherLoginTestCase):
    def test_login_and_logout(self):
        self.assertEqual(self.ask("+233 20 011 1222").status_code, 202)
        self.assertEqual(outbox[0][0], PHONE)
        reply = self.login(outbox[0][1], "020 011 1222")
        self.assertEqual(reply.status_code, 200)
        token = reply.data["token"]
        self.assertEqual(self.me(token).data, {"id": self.mother.pk, "full_name": "Ama", "telephone": PHONE})
        self.assertEqual(APIClient().post("/api/mother/logout/", HTTP_AUTHORIZATION=f"Mother {token}").status_code, 204)
        self.assertEqual(self.me(token).status_code, 401)

    def test_code_lasts_two_minutes(self):
        code = self.code()
        asked = LoginCode.objects.get().created
        with patch("accounts.models.timezone.now", return_value=asked + timedelta(seconds=120)):
            self.assertEqual(self.login(code).status_code, 400)
        with patch("accounts.models.timezone.now", return_value=asked + timedelta(seconds=119)):
            self.assertEqual(self.login(code).status_code, 200)

    def test_code_works_once(self):
        code = self.code()
        self.assertEqual(self.login(code).status_code, 200)
        self.assertEqual(self.login(code).status_code, 400)

    def test_wrong_tries_run_out(self):
        code = self.code()
        for _ in range(4):
            self.assertEqual(self.login(self.wrong(code)).status_code, 400)
        self.assertEqual(LoginCode.objects.get().wrong_tries, 4)
        self.login(self.wrong(code))
        self.assertEqual(self.login(code).status_code, 400)

    def test_new_code_replaces_the_old_one(self):
        with patch("accounts.models.secrets.randbelow", side_effect=[111111, 222222]):
            old = self.code()
            LoginCode.objects.update(created=timezone.now() - timedelta(seconds=61))
            new = self.code()
        self.assertEqual(self.login(old).status_code, 400)
        self.assertEqual(self.login(new).status_code, 200)

    def test_unknown_number_gets_the_same_reply(self):
        known, unknown = self.ask(), self.ask("0244000111")
        self.assertEqual((known.status_code, known.data), (unknown.status_code, unknown.data))
        self.assertEqual(len(outbox), 1)
        self.assertEqual(self.login("123456", "0244000111").data, self.login("123456", PHONE).data)

    def test_requests_per_number_are_limited(self):
        for number in (PHONE, "0244000111"):
            self.assertEqual([self.ask(number).status_code for _ in range(6)], [202] * 5 + [429])

    def test_nonsense_is_refused(self):
        for number in ("", "none", None, ["0200111222"]):
            self.assertEqual(self.ask(number).status_code, 400, number)
        for code in ("", "12345", "abcdef", "１２３４５６"):
            self.assertEqual(self.login(code).status_code, 400, code)

    def test_changed_number_ends_the_login(self):
        token = self.login(self.code()).data["token"]
        code = self.code()
        self.mother.telephone = "0244000111"
        self.mother.save()
        self.assertEqual(self.me(token).status_code, 401)
        self.assertEqual(self.login(code).status_code, 400)
        self.assertEqual(self.login(code, "0244000111").status_code, 400)

    def test_token_expires(self):
        token = self.login(self.code()).data["token"]
        MotherToken.objects.update(created=timezone.now() - timedelta(days=7))
        self.assertEqual(self.me(token).status_code, 401)

    def test_mothers_and_staff_are_kept_apart(self):
        token = self.login(self.code()).data["token"]
        for word in ("Mother", "Token"):
            for path in ("mothers", f"mothers/{self.mother.pk}", "lab-results", "schema"):
                reply = APIClient().get(f"/api/{path}/", HTTP_AUTHORIZATION=f"{word} {token}")
                self.assertIn(reply.status_code, (401, 403), path)
        staff = APIClient().post("/api/login/", {"username": "margaret", "password": "kotoku-2016"}).data["token"]
        self.assertEqual(self.me(staff).status_code, 401)

    def test_secrets_are_not_stored(self):
        code = self.code()
        self.assertNotIn(code, str(LoginCode.objects.values()))
        token = self.login(code).data["token"]
        self.assertNotIn(token, str(MotherToken.objects.values()))
        self.assertFalse(AuditEntry.objects.exclude(table__in=["mother", "health_facility", "health_worker", "accounts_user"]).exists())
        self.assertNotIn(self.user.password, str(AuditEntry.objects.values()))

    def test_failed_message_is_logged_without_the_code(self):
        with override_settings(SMS_BACKEND="accounts.no_such_module.send"), self.assertLogs("accounts.sms", "ERROR") as log:
            with patch("accounts.models.secrets.randbelow", return_value=987654):
                self.assertEqual(self.ask().status_code, 202)
        self.assertNotIn("987654", "".join(log.output))

    @override_settings(SMS_BACKEND="")
    def test_server_without_sms(self):
        self.assertEqual(self.ask().status_code, 503)


class FakeMnotify(BaseHTTPRequestHandler):
    """Answers as the mNotify guide says, on this computer."""

    reply = (200, "{}")
    received = None

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        type(self).received = (self.path, self.headers["Content-Type"], json.loads(body))
        status, text = self.reply
        self.send_response(status)
        self.end_headers()
        self.wfile.write(text.encode())

    def log_message(self, *args):
        pass


@override_settings(SMS_BACKEND="accounts.sms.mnotify", MNOTIFY_API_KEY="k&y", MNOTIFY_SENDER="Clinic")
class MnotifyTest(SimpleTestCase):
    def setUp(self):
        server = HTTPServer(("127.0.0.1", 0), FakeMnotify)
        Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        patcher = patch("accounts.sms.MNOTIFY_URL", f"http://127.0.0.1:{server.server_port}/api/send/otp")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_request_follows_the_guide(self):
        FakeMnotify.reply = (200, '{"status": "success", "code": "2000", "message": "sms otp sent successfully"}')
        with self.assertNoLogs("accounts.sms"):
            sms._send(PHONE, "012345")
        self.assertEqual(
            FakeMnotify.received,
            ("/api/send/otp?key=k%26y", "application/json", {"recipient": PHONE, "sender": "Clinic", "code": "012345"}),
        )

    def test_failures_are_logged_without_secrets(self):
        for reply, reason in (
            ((402, '{"status": "error", "error": "Insufficient SMS balance"}'), "402: Insufficient SMS balance"),
            ((422, '{"status": "error", "error": "Bad code 012345 for k&y"}'), "422: Bad code *** for ***"),
            ((200, '{"status": "error", "message": "No"}'), "200: No"),
            ((502, "<html>"), "502 without a readable reply"),
        ):
            FakeMnotify.reply = reply
            with self.assertLogs("accounts.sms", "ERROR") as log:
                sms._send(PHONE, "012345")
            text = "".join(log.output)
            self.assertIn(reason, text)
            for secret in ("012345", "k&y", "k%26y"):
                self.assertNotIn(secret, text)
