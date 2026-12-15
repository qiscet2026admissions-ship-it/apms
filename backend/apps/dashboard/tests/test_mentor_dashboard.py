"""Mentor dashboard at scale: one overdue line, a bar and a table per Section, bulk queries."""

import datetime
import re

from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from apps.batches import services as batches
from apps.core import roles
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.projects import services as projects
from apps.projects.models import MilestoneProgress


def _overdue(batch):
    projects.ensure_progress(batch.project)
    MilestoneProgress.objects.filter(project=batch.project).update(
        effective_deadline=timezone.now() - datetime.timedelta(days=3)
    )


def test_an_overdue_milestone_is_one_follow_up_task(client, run):  # noqa: F811
    _overdue(run["b1"])
    response = page(client, run["kumar"], roles.MENTOR)
    rows = response.context["tasks"]["rows"]
    overdue = [r for r in rows if "Overdue" in r["detail"]]
    assert [r["text"] for r in overdue] == ["M1: Follow up Problem Selection"]
    assert rows[0] is overdue[0]  # overdue work leads the list
    assert overdue[0]["link"] == reverse("projects:detail", args=[run["b1"].project.pk]) + "?tab=milestones"


def test_formation_tasks_name_each_section(client, run, master, semester):  # noqa: F811
    other = batches.assign_mentor(
        run["head"], semester, master["years"][4], master["cse"], master["sections"]["I"], run["kumar"].faculty
    ).offering
    html = page(client, run["kumar"], roles.MENTOR).content.decode()
    assert '<h2 class="card-title">Form batches</h2>' not in html  # one task list, not a second card
    for offering in (other, run["o"]):
        assert html.count(f'href="{reverse("batches:board", args=[offering.pk])}"') == 1


def test_batches_are_listed_per_section(client, run):  # noqa: F811
    response = page(client, run["kumar"], roles.MENTOR)
    html = response.content.decode()
    assert [str(s["offering"]) for s in response.context["sections"]] == [str(run["o"])]
    assert f'<details class="mentor-section" id="sec-{run["o"].pk}" data-keep-open open>' in html
    batches_html = html.split('id="my-batches"', 1)[1]
    assert "<table" not in batches_html and "<dt>Last project hour</dt><dd>No entry recorded</dd>" in batches_html


def test_long_task_lists_fold_after_six():
    attention = [{"text": f"Task {n}", "link": "/", "level": "warning"} for n in range(1, 8)]
    html = render_to_string("dashboard/_attention.html", {"attention": attention, "compact": True})
    visible, folded = html.split('<details class="attention-more">')
    assert '<h2 class="card-title">Tasks</h2>' in visible and "badge" not in visible
    assert "Task 6" in visible and "1 more" in folded and "Task 7" in folded


def test_mentor_dashboard_queries_stay_flat(client, run, django_assert_max_num_queries):  # noqa: F811
    page(client, run["kumar"], roles.MENTOR)
    client.force_login(run["kumar"])
    with django_assert_max_num_queries(60):
        client.get("/")


def test_status_words_match_everywhere(client, run):  # noqa: F811
    client.force_login(run["shah"])
    html = client.get(reverse("evaluations:list")).content.decode()
    assert "Not started" in html and ">Pending<" not in html
    # The group row spans every column; the Documents column is left out when it reads the same on every row.
    assert re.search(r'<tbody><tr class="worklist-group"><th colspan="[34]" scope="rowgroup">', html)
    assert '<span class="visually-hidden">Action</span>' in html and "<th></th>" not in html
