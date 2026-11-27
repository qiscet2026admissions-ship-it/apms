from django.apps import AppConfig


class AnnouncementsConfig(AppConfig):
    name = "apps.announcements"
    verbose_name = "Announcements"

    def ready(self):
        from apps.files import services as files

        from . import (
            policies,  # noqa: F401  (registers permissions)
            services,
        )

        files.access_rules["announcement-files"] = services.may_open_attachment
