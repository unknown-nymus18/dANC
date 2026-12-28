"""Short helpers for CHECK constraints, so the database refuses bad values too."""

from django.db.models import CheckConstraint, Q


def between(table, field, low, high):
    return CheckConstraint(
        name=f"{table}_{field}_range",
        condition=Q(**{f"{field}__range": (low, high)}),
        violation_error_message=f"{field} must be between {low} and {high}.",
    )


def one_of(table, field, choices):
    return CheckConstraint(
        name=f"{table}_{field}_valid",
        condition=Q(**{f"{field}__in": choices.values}),
        violation_error_message=f"{field} must be one of: {', '.join(map(str, choices.values))}.",
    )


def only_if(table, field, condition, message):
    """`field` may be filled only when `condition` holds."""
    return CheckConstraint(
        name=f"{table}_{field}_only_if",
        condition=Q(**{f"{field}__isnull": True}) | condition,
        violation_error_message=message,
    )
