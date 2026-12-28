"""One way to write each phone number, so that the same number is always recognised."""

import re


def standard_phone(text):
    """'+233 20 011 1222', '00233200111222' and '020-011-1222' all become '0200111222'."""
    number = re.sub(r"[\s\-().]", "", text)
    number = re.sub(r"^00", "+", number)
    return re.sub(r"^\+?2330?(\d{9})$", r"0\1", number)


def is_phone(number):
    """A Ghanaian number (0 and nine digits) or a foreign one (+ and the country code), in the standard form."""
    return re.fullmatch(r"0[0-9]{9}|\+[0-9]{7,15}", number) is not None


def standard_search(text):
    """What to search for: a phone number in its standard form, and anything else as typed."""
    number = standard_phone(text)
    return number if is_phone(number) else text
