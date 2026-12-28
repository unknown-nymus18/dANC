"""Texting login codes. SMS_BACKEND names the function that does it: send(telephone, code)."""

import json
import logging
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

MNOTIFY_URL = "https://api.mnotify.com/api/send/otp"


class SmsError(Exception):
    pass


def console(telephone, code):
    """For developing only: shows the code in the terminal instead of sending it."""
    print(f"\nSMS to {telephone}: Your login code is {code}.\n", flush=True)


def mnotify(telephone, code):
    """Send through mNotify, which writes the message itself: 'Your [app] OTP is [code]. Do not share with anyone.'

    Guide: https://developer.bms.africa/#tag/OTP. It delivers to Ghanaian numbers, not to most foreign ones.
    """
    request = Request(
        f"{MNOTIFY_URL}?{urlencode({'key': settings.MNOTIFY_API_KEY})}",
        data=json.dumps({"recipient": telephone, "sender": settings.MNOTIFY_SENDER, "code": code}).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "sms-client/1.0"},
    )
    try:
        with urlopen(request, timeout=20) as response:
            status, body = response.status, response.read()
    except HTTPError as error:
        status, body = error.code, error.read()
    try:
        reply = json.loads(body)
    except ValueError:
        reply = None
    if not isinstance(reply, dict):
        raise SmsError(f"mNotify answered {status} without a readable reply")
    if status != 200 or reply.get("status") != "success":
        reason = str(reply.get("error") or reply.get("errors") or reply.get("message"))
        for secret in (code, settings.MNOTIFY_API_KEY):
            reason = reason.replace(secret, "***")
        raise SmsError(f"mNotify answered {status}: {reason[:300]}")


def _send(telephone, code):
    try:
        import_string(settings.SMS_BACKEND)(telephone, code)
    except Exception:
        logger.exception("A login code could not be sent")  # never with the code itself


def send_in_background(telephone, code):
    """Does not wait, so the reply takes as long for an unknown number as for a mother's."""
    Thread(target=_send, args=(telephone, code), daemon=True).start()
