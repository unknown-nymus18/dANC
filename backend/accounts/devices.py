"""Limits on wrong passwords and on texted codes, for each account.

A browser that has logged in to an account before is known there, and has a count of its own. All other browsers share
one count. So a stranger can use up the tries for strangers, but does not lock out the person whose account it is.

What a browser keeps is signed, holds no secret, and logs nobody in. The counts are in the memory of the one server process.
"""

import secrets

from django.core import signing
from django.core.cache import cache
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.throttling import SimpleRateThrottle

SALT = "accounts.devices"
KNOWN_FOR = 365 * 24 * 3600  # seconds
MAX_ACCOUNTS = 50  # on one shared computer

WRONG_PASSWORDS = 10
LOCKED_FOR = 15 * 60  # seconds, from the first wrong one
LOCKED = "Too many wrong passwords for this login. Wait 15 minutes and try again."


class TooMany(APIException):
    status_code = 429
    default_detail = LOCKED


class DeviceField(serializers.CharField):
    def __init__(self, **kwargs):
        kwargs = {"required": False, "allow_blank": True, "max_length": 5000, **kwargs}
        super().__init__(help_text="What the last login on this browser returned as `device`, if anything", **kwargs)


def _read(device):
    try:
        return signing.loads(device or "", salt=SALT, max_age=KNOWN_FOR)
    except signing.BadSignature:
        return {"id": secrets.token_urlsafe(9), "accounts": []}


def remember(account, device):
    """What the browser must keep, now that someone has logged in to this account on it."""
    known = _read(device)
    others = [name for name in known["accounts"] if name != account]
    return signing.dumps({"id": known["id"], "accounts": [*others, account][-MAX_ACCOUNTS:]}, salt=SALT)


def count_for(account, device):
    """The name of the count that this browser's tries belong to."""
    known = _read(device)
    return f"{account}:{known['id'] if account in known['accounts'] else 'strangers'}"


# ---- passwords


def try_password(count):
    """Counts a try before the password is checked, so that many at once are counted too."""
    key = f"passwords:{count}"
    cache.add(key, 0, LOCKED_FOR)
    try:
        tries = cache.incr(key)
    except ValueError:  # it ran out in between
        cache.set(key, 1, LOCKED_FOR)
        return
    if tries > WRONG_PASSWORDS:
        raise TooMany()


def password_was_right(count):
    cache.delete(f"passwords:{count}")


# ---- codes


class CodeThrottle(SimpleRateThrottle):
    def __init__(self, scope, count):
        self.scope, self.count = scope, count
        super().__init__()

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.count}


def limit_codes(request, view, count):
    for scope in ("code_per_number", "code_per_number_day"):
        throttle = CodeThrottle(scope, count)
        if not throttle.allow_request(request, view):
            minutes = int((throttle.wait() or 0) // 60) + 1
            raise TooMany(f"Too many codes were asked for this number. Try again in {minutes} minutes.")
