from django.apps import AppConfig


class ProjectsConfig(AppConfig):
    name = "apps.projects"
    verbose_name = "Projects"

    def ready(self):
        from django.db.models.signals import post_save

        from apps.batches import services as batches
        from apps.batches.models import Batch
        from apps.core import scheduler
        from apps.files.services import access_rules
        from apps.years import services as years

        from . import (
            deliverables,
            policies,  # noqa: F401  (registers permissions)
            services,
            workspace,
            workspace_sections,
        )

        post_save.connect(services.create_project_for_batch, sender=Batch, dispatch_uid="project-per-batch")
        batches.before_batch_delete.append(services.discard_empty_project)
        years.milestone_protection.append(services.approved_milestone_ids)
        years.completion_checks.append(services.unfinished_projects)
        years.milestone_removal.append(services.remove_milestone_records)
        years.milestone_deadline_changed.append(services.refresh_deadlines)
        years.milestone_protection.append(deliverables.locked_definition_ids)
        access_rules["milestone-files"] = deliverables.may_open_deliverable
        access_rules["milestone-templates"] = deliverables.may_open_deliverable
        access_rules["workspace-files"] = workspace.may_open
        years.copy_handlers["workspace"] = ("Workspace sections", workspace_sections.copy)
        scheduler.register("Milestone deliverable reminders", deliverables.send_deliverable_reminders)
