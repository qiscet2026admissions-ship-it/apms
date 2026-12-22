"""One milestone label and tone on every screen: Approved, Current, Overdue, Behind, Not started."""

import datetime

from django.urls import reverse
from django.utils import timezone

from apps.projects import services
from apps.projects.models import MilestoneProgress


def _dates(project, *days):
    for row, d in zip(project.milestones.order_by("definition__sequence_no"), days, strict=True):
        MilestoneProgress.objects.filter(pk=row.pk).update(effective_deadline=timezone.now() + datetime.timedelta(d))


def test_current_is_current_and_later_ones_not_started(batch):
    project = batch.project
    services.milestone_rows(project)
    _dates(project, 10, 20, 30)
    assert [r.display for r in services.milestone_rows(project)] == ["Current", "Not started", "Not started"]


def test_only_the_current_milestone_is_overdue_later_ones_are_behind(batch):
    project = batch.project
    services.milestone_rows(project)
    _dates(project, -10, -5, 30)
    assert [r.display for r in services.milestone_rows(project)] == ["Overdue", "Behind", "Not started"]


def test_milestones_tab_shows_the_same_labels_without_locked_or_pending(client, batch, section):
    project = batch.project
    services.milestone_rows(project)
    _dates(project, 10, 20, 30)
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:detail", args=[project.pk]) + "?tab=milestones").content.decode()
    tab = html.split('class="ms-strip"')[1]
    assert ", Current</span>" in tab and ", Not started</span>" in tab
    assert ">Locked<" not in tab and ">Pending<" not in tab and "ti-lock" not in tab


def test_progress_entries_are_rows_not_nested_cards(client, batch, section):
    project = batch.project
    services.add_progress(
        section["kumar"],
        project,
        {"work_completed": "Survey", "pending_work": "Design", "issues_blockers": "", "next_action": "Prototype"},
    )
    client.force_login(section["kumar"])
    html = client.get(reverse("projects:detail", args=[project.pk]) + "?tab=progress").content.decode()
    tab = html.split("data-tab-scroll")[1]
    assert 'list-group-flush progress-entries"' in tab and 'class="card' not in tab.split("</details>")[1]
