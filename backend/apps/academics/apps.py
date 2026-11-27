from django.apps import AppConfig


class AcademicsConfig(AppConfig):
    name = "apps.academics"
    verbose_name = "Academic structure"

    def ready(self):
        from apps.files import services as files

        from . import (
            photos,
            policies,  # noqa: F401  (registers permissions)
        )

        files.access_rules["profile-photos"] = photos.may_view_photo
