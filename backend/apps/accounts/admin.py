from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import HodAppointment, HodBranchAssignment, Role, User, UserRole


class UserRoleInline(admin.TabularInline):
    model = UserRole
    extra = 0

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(User)
class UserAdmin(ReadOnlyAdmin):
    ordering = ["full_name"]
    list_display = ["login_id", "full_name", "is_active", "must_change_password"]
    list_filter = ["is_active", "roles"]
    search_fields = ["login_id", "full_name", "email"]
    inlines = [UserRoleInline]
    readonly_fields = ["created_at", "updated_at", "last_login"]
    fieldsets = [
        (None, {"fields": ["login_id"]}),
        ("Profile", {"fields": ["full_name", "email", "phone"]}),
        ("Status", {"fields": ["is_active", "must_change_password", "is_staff", "is_superuser"]}),
        ("Dates", {"fields": ["last_login", "created_at", "updated_at"]}),
    ]


@admin.register(Role)
class RoleAdmin(ReadOnlyAdmin):
    list_display = ["code", "name"]


class HodBranchAssignmentInline(admin.TabularInline):
    model = HodBranchAssignment
    extra = 0

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(HodAppointment)
class HodAppointmentAdmin(ReadOnlyAdmin):
    list_display = ["user", "faculty", "created_by", "created_at"]
    inlines = [HodBranchAssignmentInline]
