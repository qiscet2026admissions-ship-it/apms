from django.apps import AppConfig


class ReportsConfig(AppConfig):
    name = "apps.reports"
    verbose_name = "Reports"

    def ready(self):
        from apps.core import permissions, roles

        from .project_catalogue import ANALYTICS_ROLES, COMMON_ROLES

        permissions.register("report.export", [roles.ADMIN, roles.HEAD])  # BR-305, Permission Matrix §29
        permissions.register("report.deliverables", [roles.ADMIN, roles.HEAD, roles.MENTOR])
        permissions.register("report.users", [roles.ADMIN])
        # Not scoped by branch, so not for an HoD.
        permissions.register("report.project_titles", [*roles.NON_HOD_ROLES, roles.PRINCIPAL])
        permissions.register("report.project_common", COMMON_ROLES)
        permissions.register("report.project_analytics", ANALYTICS_ROLES)
        # Excel and print of the pages above. The Principal and the Chairman read them on screen only (BR-347).
        permissions.register("report.download", roles.EXCEPT_LEADERS)
