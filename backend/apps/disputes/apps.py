from django.apps import AppConfig


class DisputesConfig(AppConfig):
    name = "apps.disputes"
    verbose_name = "Milestone/TRL challenges"

    def ready(self):
        from apps.core import scheduler
        from apps.projects import policies as projects
        from apps.projects import views as project_views
        from apps.years import services as years

        from . import (
            policies,  # noqa: F401  (registers permissions)
            services,
        )

        projects.trl_blockers.append(services.open_challenge_reason)
        years.completion_checks.append(services.unresolved_in_semester)
        projects.milestone_blockers.append(services.open_challenge_reason)
        project_views.PROJECT_NOTES.append(services.project_note)
        project_views.PROJECT_NOTES.append(services.reviewer_action_note)
        scheduler.register("Challenge reminders sent", services.send_due_reminders)
