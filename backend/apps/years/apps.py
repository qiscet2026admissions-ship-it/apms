from django.apps import AppConfig


class YearsConfig(AppConfig):
    name = "apps.years"
    verbose_name = "Academic years"

    def ready(self):
        from . import policies  # noqa: F401  (registers permissions)
