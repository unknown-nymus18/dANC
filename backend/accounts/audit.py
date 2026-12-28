"""Writes an AuditEntry whenever an antenatal record is added, changed or deleted, in the API or the admin site.

QuerySet.update() and bulk_create() send no signals, so do not use them on patient records.
"""

from contextvars import ContextVar

from django.db.models.signals import post_delete, post_save, pre_save

from antenatal.models.base import BaseModel

from .models import AuditEntry, User

current_request = ContextVar("current_request", default=None)


class AuditMiddleware:
    """Remembers the request, so the signals can tell who is making the change."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = current_request.set(request)
        try:
            return self.get_response(request)
        finally:
            current_request.reset(token)


def values(record):
    return {field.attname: getattr(record, field.attname) for field in record._meta.concrete_fields}


def write(record, action, changes):
    # The API sets request.user too, once it has checked the token
    user = getattr(current_request.get(), "user", None)
    AuditEntry.objects.create(
        user=user if isinstance(user, User) else None,
        action=action,
        table=record._meta.db_table,
        record_id=str(record.pk),
        changes=changes,
    )


def before_save(sender, instance, raw=False, **kwargs):
    if issubclass(sender, BaseModel) and not raw:
        stored = sender._base_manager.filter(pk=instance.pk).first() if instance.pk is not None else None
        instance._audit_before = values(stored) if stored else {}


def after_save(sender, instance, created, raw=False, update_fields=None, **kwargs):
    if not issubclass(sender, BaseModel) or raw:
        return
    before = instance.__dict__.pop("_audit_before", {})
    # Read back, so that both sides hold the types the database returns ("50" and Decimal("50.0") are the same)
    after = values(sender._base_manager.get(pk=instance.pk))
    changes = {name: [before.get(name), new] for name, new in after.items() if before.get(name) != new}
    if changes:
        write(instance, AuditEntry.Action.ADD if created else AuditEntry.Action.CHANGE, changes)


def after_delete(sender, instance, **kwargs):
    if issubclass(sender, BaseModel):
        old = {name: [value, None] for name, value in values(instance).items() if value is not None}
        write(instance, AuditEntry.Action.DELETE, old)


def connect():
    pre_save.connect(before_save, dispatch_uid="audit_before_save")
    post_save.connect(after_save, dispatch_uid="audit_after_save")
    post_delete.connect(after_delete, dispatch_uid="audit_after_delete")
