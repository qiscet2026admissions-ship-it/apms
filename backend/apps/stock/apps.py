from django.apps import AppConfig


class StockConfig(AppConfig):
    name = "apps.stock"
    verbose_name = "Project rooms"

    def ready(self):
        from . import policies  # noqa: F401 (registers permissions)
