from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "user", "notification_type", "title", "read_at", "cleared_at"]
    list_filter = ["notification_type"]
    search_fields = ["title", "user__full_name", "user__login_id"]
