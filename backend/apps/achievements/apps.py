from django.apps import AppConfig


class AchievementsConfig(AppConfig):
    name = "apps.achievements"
    verbose_name = "Achievements"

    def ready(self):
        from apps.files import services as files
        from apps.projects import views as project_views

        from . import (
            policies,  # noqa: F401  (registers permissions)
            services,
        )
        from .views import project_achievements_tab

        files.access_rules["achievement-proofs"] = services.may_open_proof
        project_views.TAB_PROVIDERS["achievements"] = {
            "label": "Achievements",
            "permission": "project.view",
            "after": "results",
            "view": project_achievements_tab,
            "template": "achievements/project_tab.html",
        }
