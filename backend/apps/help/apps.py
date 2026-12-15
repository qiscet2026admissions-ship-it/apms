from django.apps import AppConfig


class HelpConfig(AppConfig):
    name = "apps.help"
    verbose_name = "Help"

    def ready(self):
        from apps.files import services as files

        from . import policies, services  # noqa: F401

        files.access_rules[services.FILE_AREA] = services.may_open_file
