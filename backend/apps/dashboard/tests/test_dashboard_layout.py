"""Dashboards: a greeting instead of a role label, linked count tiles, work before showcase, readable activity."""

import datetime

from django.urls import reverse
from django.utils import timezone

from apps.core.templatetags.apms import action_label
from apps.dashboard.views import greeting


def _home(client, user):
    client.force_login(user)
    return client.get(reverse("dashboard:home")).content.decode()


def test_greeting_follows_the_time_of_day(head):
    at = lambda h: timezone.make_aware(datetime.datetime(2026, 10, 8, h, 0))  # noqa: E731
    assert greeting(head, at(9)) == f"Good morning, {head.full_name}"
    assert greeting(head, at(14)).startswith("Good afternoon")
    assert greeting(head, at(19)).startswith("Good evening")


def test_dashboard_title_greets_and_drops_the_role_label(client, section, batch):
    html = _home(client, section["kumar"])
    assert '<h1 class="page-title">Good ' in html and '<div class="page-pretitle"></div>' in html


def test_a_single_count_is_not_a_tile(client, section, batch):
    html = _home(client, section["kumar"])  # a Mentor only: My Batches is the Batches card's header count
    assert "stat-tile" not in html
    assert 'My Batches by Section <span class="text-secondary fw-normal">(1 Section · 1 Batch)</span>' in html
    # Submitted is the My Evaluations meter, not a tile; the list is linked once, from that card.
    assert f'<a href="{reverse("evaluations:list")}" class="card card-sm' not in html
    assert html.count(f'href="{reverse("evaluations:list")}">All evaluations</a>') == 1


def test_evaluation_rows_always_show_their_action(client, section, batch):
    html = _home(client, section["kumar"])
    work = html.split("My Evaluations", 1)[1].split("My Batches by Section")[0]
    assert "<table" not in work.split("Upcoming Review Sessions")[0]


def test_empty_sessions_are_one_line_without_a_card(client, section, batch):
    html = _home(client, section["kumar"])
    assert "Upcoming Review Sessions" not in html
    assert '<p class="small text-secondary mb-3">No review sessions in the next two weeks.</p>' in html


def test_session_batches_print_as_ranges():
    from apps.dashboard.templatetags.dashviz import number_ranges

    assert number_ranges(list(range(1, 13))) == "1–12"
    assert number_ranges([7, 1, 2, 3, 5, 8]) == "1–3, 5, 7–8"
    assert number_ranges([]) == ""


def test_mentor_work_comes_before_the_batch_cards(client, section, batch):
    html = _home(client, section["kumar"])
    assert html.index("My Evaluations") < html.index(f'href="/projects/{batch.project.pk}/">Batch 1')


def test_activity_codes_read_as_words():
    assert action_label("review.reviewer_assign") == "Review: reviewer assign"
    assert action_label("achievement.verify") == "Achievement: verify"
    assert action_label("login") == "Login"


def test_long_evaluation_lists_show_six_grouped_and_link_to_the_rest(rf, section):
    from django.template.loader import render_to_string

    rows = [
        {
            "review": type("R", (), {"name": "Review 1", "pk": 1, "evaluation_deadline": None})(),
            "batch": type("B", (), {"number": n, "pk": n, "offering": "IV Year"})(),
            "kind": "MENTOR",
            "missing": [],
            "evaluation": None,
            "done": False,
        }
        for n in range(1, 10)
    ]
    from apps.dashboard.services import evaluation_groups

    html = render_to_string(
        "dashboard/_evaluations.html", {"evaluations": rows, "evaluation_groups": evaluation_groups(rows)}
    )
    assert html.count(">Evaluate</a>") == 2 and html.count("All evaluations") == 1  # one link to the full list
    assert html.count("eval-group-head") == 1 and html.count("Review 1 · IV Year") == 1  # one Review · Section header


def test_each_dashboard_marks_at_most_one_primary_card(client, section, batch, head):
    """One focal card per page: the eye needs a single place to start."""
    assert _home(client, head).count("card-primary") == 1
    assert _home(client, section["kumar"]).count('class="card card-primary') <= 1
