from django.apps import AppConfig


class QuestionsConfig(AppConfig):
    name = "apps.questions"
    verbose_name = "Questions"

    def ready(self):
        from . import policies  # noqa: F401 (registers permissions)
