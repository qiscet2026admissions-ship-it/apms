from django.apps import AppConfig


class ReviewsConfig(AppConfig):
    name = "apps.reviews"
    verbose_name = "Reviews"

    def ready(self):
        from apps.academics import services as academics
        from apps.batches import policies as batches
        from apps.core import scheduler
        from apps.projects import policies as projects
        from apps.years import services as years

        from . import (
            policies,  # noqa: F401  (registers permissions)
            scheduling,
            services,
        )

        years.readiness_checks.append(services.semester_review_problems)
        academics.faculty_duty_checks.append(scheduling.reviewer_duties)
        projects.project_viewers.append(scheduling.is_assigned_reviewer)
        batches.review_one_started.append(scheduling.review_one_started)
        scheduler.register("Batch formations locked", scheduling.lock_started_formations)
        years.copy_handlers["reviews"] = ("Reviews, rubrics and document checklists", services.copy_reviews)
