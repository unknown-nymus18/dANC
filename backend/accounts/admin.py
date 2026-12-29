from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import AccessEntry, AuditEntry, User


@admin.register(User)
class AntenatalUserAdmin(UserAdmin):
    fieldsets = (*UserAdmin.fieldsets, ("Health worker", {"fields": ("health_worker", "telephone")}))
    list_display = (*UserAdmin.list_display, "health_worker")
    autocomplete_fields = ("health_worker",)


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
    list_display = ["at", "user", "action", "table", "record_id"]
    list_select_related = ["user"]
    list_filter = ["action", "table"]
    search_fields = ["=record_id", "user__username"]


@admin.register(AccessEntry)
class AccessEntryAdmin(ReadOnlyAdmin):
    list_display = ["at", "user", "how", "mother", "reason"]
    list_select_related = ["user", "mother"]
    list_filter = ["how", "at"]
    search_fields = ["user__username", "user__first_name", "mother__full_name", "reason"]
