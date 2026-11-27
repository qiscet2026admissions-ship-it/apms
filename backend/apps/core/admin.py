from django.contrib import admin
from django.contrib.auth.models import Group


class ReadOnlyAdmin(admin.ModelAdmin):
    """The Django admin site is for looking only. Every change goes through the APMS pages,
    which apply the business rules and write the audit log (BR-19, BR-30, BR-33, BR-310)."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.site_header = "APMS records (read only)"
admin.site.unregister(Group)  # APMS roles are not Django groups
