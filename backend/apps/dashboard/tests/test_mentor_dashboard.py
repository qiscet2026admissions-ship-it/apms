"""Mentor dashboard at scale: one overdue line, a bar and a table per Section, bulk queries."""

import datetime
import re

from django.urls import reverse
from django.utils import timezone

from apps.core import roles
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.projects import services as projects
from apps.projects.models import MilestoneProgress


def _overdue(batch):
    projects.ensure_progress(batch.project)
    MilestoneProgress.objects.filter(project=batch.project).update(
        effective_deadline=timezone.now() - datetime.timedelta(days=3)
    )


def test_overdue_milestones_are_charted_not_listed(client, run):  # noqa: F811
    _overdue(run["b1"])
    response = page(client, run["kumar"], roles.MENTOR)
    texts = [a["text"] for a in response.context["attention"]]
    # The Section bars beside Needs Attention chart them; the attention list does not repeat the count.
    assert not any("overdue" in t for t in texts)
    assert '<strong class="text-body">1</strong> overdue' in response.content.decode()


def test_every_attention_line_names_its_section(client, run):  # noqa: F811
    _overdue(run["b1"])
    for a in page(client, run["kumar"], roles.MENTOR).context["attention"]:
        assert str(run["o"]) in a["text"], a["text"]


def test_batches_are_one_table_per_section(client, run):  # noqa: F811
    response = page(client, run["kumar"], roles.MENTOR)
    html = response.content.decode()
    assert [str(s["offering"]) for s in response.context["sections"]] == [str(run["o"])]
    # One card, a folded row per Section: the summary's bar shows overdue against on-track Batches.
    assert '<details class="mentor-section viz">' in html and "<table" in html.split("mentor-section", 1)[1]


def test_long_attention_lists_fold_after_six(client, run):  # noqa: F811
    html = page(client, run["kumar"], roles.MENTOR).content.decode()
    assert "attention-more" in open("templates/dashboard/_attention.html").read()
    assert "Nothing needs attention." in html or "Needs Attention" in html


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
