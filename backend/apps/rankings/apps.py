from django.apps import AppConfig


class RankingsConfig(AppConfig):
    name = "apps.rankings"
    verbose_name = "Rankings"

    def ready(self):
        from . import policies  # noqa: F401  (registers permissions)
