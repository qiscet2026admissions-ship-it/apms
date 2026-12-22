from django.apps import AppConfig


class ReportsConfig(AppConfig):
    name = "apps.reports"
    verbose_name = "Reports"

    def ready(self):
        from apps.core import permissions, roles

        permissions.register("report.export", [roles.ADMIN, roles.HEAD])  # BR-305, Permission Matrix §29
        permissions.register("report.deliverables", [roles.ADMIN, roles.HEAD, roles.MENTOR])
        permissions.register("report.users", [roles.ADMIN])
        permissions.register("report.project_titles", roles.NON_HOD_ROLES)  # unscoped across branches/archives
        permissions.register(
            "report.project_common", [roles.ADMIN, roles.HEAD, roles.HOD, roles.MENTOR, roles.REVIEWER]
        )
        permissions.register("report.project_analytics", [roles.ADMIN, roles.HEAD, roles.HOD])
