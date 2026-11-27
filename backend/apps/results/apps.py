from django.apps import AppConfig


class ResultsConfig(AppConfig):
    name = "apps.results"
    verbose_name = "Result release"

    def ready(self):
        from apps.batches import services as batches
        from apps.projects import views as project_views
        from apps.years import services as years

        from . import policies  # noqa: F401  (registers permissions)
        from .services import reopen_for_late_section, unreleased_results
        from .views import project_results_tab

        years.completion_checks.append(unreleased_results)
        batches.formation_finalised.append(reopen_for_late_section)
        project_views.TAB_PROVIDERS["results"] = {
            "label": "Results",
            "permission": "project.view",
            "after": "reviews",
            "view": project_results_tab,
            "template": "results/project_tab_results.html",
        }
