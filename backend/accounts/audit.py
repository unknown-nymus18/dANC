"""Writes an AuditEntry whenever an antenatal record or a login is added, changed or deleted, in the API or the admin site.

QuerySet.update() and bulk_create() send no signals, so do not use them on patient records.
"""

from contextvars import ContextVar

from django.contrib.auth.models import Group
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save

from antenatal.models.base import BaseModel

from .models import AuditEntry, User

current_request = ContextVar("current_request", default=None)
NOT_WRITTEN = {"last_login", "date_joined"}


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


def is_audited(model):
    return issubclass(model, (BaseModel, User))


def hide_password(changes):
    """That a password changed is written down, but never what it is, not even scrambled."""
    if "password" in changes:
        changes["password"] = [None, "changed"]
    return {name: change for name, change in changes.items() if name not in NOT_WRITTEN}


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
    if is_audited(sender) and not raw:
        stored = sender._base_manager.filter(pk=instance.pk).first() if instance.pk is not None else None
        instance._audit_before = values(stored) if stored else {}


def after_save(sender, instance, created, raw=False, update_fields=None, **kwargs):
    if not is_audited(sender) or raw:
        return
    before = instance.__dict__.pop("_audit_before", {})
    # Read back, so that both sides hold the types the database returns ("50" and Decimal("50.0") are the same)
    after = values(sender._base_manager.get(pk=instance.pk))
    changes = {name: [before.get(name), new] for name, new in after.items() if before.get(name) != new}
    if sender is User:
        changes = hide_password(changes)
    if changes:
        write(instance, AuditEntry.Action.ADD if created else AuditEntry.Action.CHANGE, changes)


def after_delete(sender, instance, **kwargs):
    if is_audited(sender):
        old = {name: [value, None] for name, value in values(instance).items() if value is not None}
        if sender is User:
            old.pop("password", None)
            old = hide_password(old)
        write(instance, AuditEntry.Action.DELETE, old)


def rights_changed(sender, instance, action, reverse, model, pk_set, **kwargs):
    """Someone was put in or taken out of a group, such as "In charge", or got a single permission."""
    if action not in ("post_add", "post_remove", "pre_clear"):
        return
    field = "groups" if sender is User.groups.through else "permissions"
    if reverse:  # group.user_set.add(user)
        given = [str(instance)]
        users = instance.user_set.all() if action == "pre_clear" else User.objects.filter(pk__in=pk_set)
    else:
        users = [instance]
        rights = getattr(instance, "groups" if model is Group else "user_permissions").all()
        given = sorted(str(right) for right in (rights if action == "pre_clear" else model.objects.filter(pk__in=pk_set)))
    if given:
        for user in users:
            change = [None, given] if action == "post_add" else [given, None]
            write(user, AuditEntry.Action.CHANGE, {field: change})


def connect():
    pre_save.connect(before_save, dispatch_uid="audit_before_save")
    post_save.connect(after_save, dispatch_uid="audit_after_save")
    post_delete.connect(after_delete, dispatch_uid="audit_after_delete")
    m2m_changed.connect(rights_changed, sender=User.groups.through, dispatch_uid="audit_groups")
    m2m_changed.connect(rights_changed, sender=User.user_permissions.through, dispatch_uid="audit_permissions")
