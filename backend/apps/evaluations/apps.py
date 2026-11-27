from django.apps import AppConfig


class EvaluationsConfig(AppConfig):
    name = "apps.evaluations"
    verbose_name = "Submissions and evaluations"

    def ready(self):
        from apps.core import scheduler
        from apps.files import services as files
        from apps.projects import views as project_views
        from apps.reviews import scheduling

        from . import (
            policies,  # noqa: F401  (registers permissions)
            services,
        )
        from .views import project_reviews_tab

        files.access_rules["review-files"] = services.may_open_review_file
        project_views.TAB_PROVIDERS["reviews"] = {
            "label": "Reviews",
            "permission": "progress.view",
            "after": "trl",
            "view": project_reviews_tab,
            "template": "evaluations/project_tab_reviews.html",
        }
        scheduling.reviewer_change_checks.append(services.block_reviewer_change_after_submission)
        scheduler.register("Evaluation reminders sent", services.send_evaluation_reminders)
