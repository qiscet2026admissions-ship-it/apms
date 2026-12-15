from django.apps import AppConfig


class ResourcesConfig(AppConfig):
    name = "apps.resources"
    verbose_name = "Resources"

    def ready(self):
        from apps.files import services as files

        from . import (
            policies,  # noqa: F401 (registers permissions)
            services,
        )

        files.access_rules[services.FILE_AREA] = services.may_open_file
