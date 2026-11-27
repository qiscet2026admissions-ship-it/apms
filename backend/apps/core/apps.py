from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "apps.core"
    verbose_name = "Core"

    def ready(self):
        from . import permissions, roles

        permissions.register("backup.manage", [roles.ADMIN])  # Permission Matrix §31
        permissions.register("updates.view", roles.ALL_ROLES)
