from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "apps.core"
    verbose_name = "Core"

    def ready(self):
        from django.core.signals import got_request_exception

        from . import failures, permissions, roles

        got_request_exception.connect(failures.note, dispatch_uid="core.failures")
        permissions.register("backup.manage", [roles.ADMIN])  # Permission Matrix §31
        permissions.register("backup.restore", [roles.ADMIN])
        permissions.register("lockdown.manage", [roles.ADMIN])
        permissions.register("updates.view", roles.EXCEPT_LEADERS)
