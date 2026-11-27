from django.apps import AppConfig


class SubmissionsConfig(AppConfig):
    name = "apps.submissions"
    verbose_name = "Final submission"

    def ready(self):
        from apps.core import scheduler
        from apps.files import services as files
        from apps.projects import views as project_views
        from apps.years import services as years

        from . import (
            policies,  # noqa: F401  (registers permissions)
            services,
        )
        from .views import project_final_tab

        files.access_rules["final-submissions"] = services.may_open_final_file
        years.checklist_protection.append(services.items_with_files)
        scheduler.register("Final-submission reminders sent", services.send_final_reminders)
        project_views.TAB_PROVIDERS["final"] = {
            "label": "Final Submission",
            "permission": "progress.view",
            "after": "results",
            "view": project_final_tab,
            "template": "submissions/project_tab_final.html",
        }
