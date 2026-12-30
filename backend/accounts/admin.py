from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import AccessEntry, AuditEntry, User


@admin.register(User)
class AntenatalUserAdmin(UserAdmin):
    fieldsets = (*UserAdmin.fieldsets, ("Health worker", {"fields": ("health_worker", "telephone")}))
    list_display = (*UserAdmin.list_display, "health_worker")
    autocomplete_fields = ("health_worker",)


def _text(value):
    if isinstance(value, list):
        return ", ".join(value)
    return "–" if value is None else str(value)


class ReadOnlyAdmin(admin.ModelAdmin):
    """Read only, for everyone."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuditEntry)
class AuditEntryAdmin(ReadOnlyAdmin):
    list_display = ["at", "user", "action", "table", "about", "changed"]
    list_select_related = ["user"]
    list_filter = ["action", "table"]
    search_fields = ["=record_id", "user__username"]

    @admin.display(description="record")
    def about(self, entry):
        """For a login, whose it is. Other records keep their number, since names of patients do not belong in this list."""
        user = User.objects.filter(pk=entry.record_id).first() if entry.table == User._meta.db_table else None
        return f"{user} ({entry.record_id})" if user else entry.record_id

    @admin.display(description="what")
    def changed(self, entry):
        """The values too for logins, where they show who was promoted or removed. Patients' values are one click away."""
        if entry.table != User._meta.db_table:
            return ", ".join(entry.changes)
        changes = entry.changes.items()
        if entry.action == AuditEntry.Action.ADD:  # only what was filled in
            changes = [(name, change) for name, change in changes if change[1] and name != "id"]
        return "; ".join(f"{name}: {_text(old)} → {_text(new)}" for name, (old, new) in changes)


@admin.register(AccessEntry)
class AccessEntryAdmin(ReadOnlyAdmin):
    list_display = ["at", "user", "how", "mother", "reason"]
    list_select_related = ["user", "mother"]
    list_filter = ["how", "at"]
    search_fields = ["user__username", "user__first_name", "mother__full_name", "reason"]
