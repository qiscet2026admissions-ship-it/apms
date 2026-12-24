from django.apps import AppConfig


class SavedConfig(AppConfig):
    name = "apps.saved"
    verbose_name = "Saved projects"

    def ready(self):
        from apps.core import scheduler

        from . import following

        scheduler.register("Overdue milestones told to followers", following.send_overdue)
