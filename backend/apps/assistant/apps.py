from django.apps import AppConfig


class AssistantConfig(AppConfig):
    name = "apps.assistant"
    verbose_name = "Assistant"

    def ready(self):
        from apps.core import scheduler

        from . import (
            policies,  # noqa: F401  (registers permissions)
            services,
        )

        scheduler.register("Old assistant conversations removed", services.remove_old_conversations)
