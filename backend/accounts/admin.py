from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import AuditEntry, User


@admin.register(User)
class AntenatalUserAdmin(UserAdmin):
    fieldsets = (*UserAdmin.fieldsets, ("Health worker", {"fields": ("health_worker",)}))
    list_display = (*UserAdmin.list_display, "health_worker")
    autocomplete_fields = ("health_worker",)


@admin.register(AuditEntry)
class AuditEntryAdmin(admin.ModelAdmin):
    """Read only, for everyone."""

    list_display = ["at", "user", "action", "table", "record_id"]
    list_select_related = ["user"]
    list_filter = ["action", "table"]
    search_fields = ["=record_id", "user__username"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
