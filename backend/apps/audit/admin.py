from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "user", "action_code", "entity_type", "entity_id"]
    list_filter = ["action_code", "entity_type"]
    search_fields = ["action_code", "entity_type", "user__full_name", "user__login_id"]
    date_hierarchy = "created_at"
