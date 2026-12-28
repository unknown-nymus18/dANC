"""Date rules shared by the models. They depend on today's date, so the database cannot check them."""

from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.utils import timezone

EARLIEST = date(1900, 1, 1)


def check_past(record, *fields):
    """Each date must be today or earlier, and not absurdly old."""
    errors = {}
    for field in fields:
        value = getattr(record, field)
        if value is None:
            continue
        day = timezone.localtime(value).date() if isinstance(value, datetime) else value
        if day > timezone.localdate():
            errors[field] = "This date is in the future."
        elif day < EARLIEST:
            errors[field] = "This date is too long ago."
    if errors:
        raise ValidationError(errors)
