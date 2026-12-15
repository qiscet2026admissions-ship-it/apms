"""Dashboard titles, work lists, and layout."""

from django.urls import reverse

from apps.core import roles
from apps.core.templatetags.apms import action_label
from apps.dashboard.tests.test_dashboards import run  # noqa: F401  (fixture)


def _home(client, user):
    client.force_login(user)
    return client.get(reverse("dashboard:home")).content.decode()


def test_admin_and_head_dashboard_title_is_dashboard(client, head, make_user):
    for user in (head, make_user("EMP0001", roles=[roles.ADMIN])):
        html = _home(client, user)
        assert '<h1 class="page-title">Dashboard</h1>' in html and "Good " not in html  # no greeting


def test_faculty_dashboard_title_is_dashboard(client, run):  # noqa: F811
    for user in (run["kumar"], run["shah"]):
        html = _home(client, user)
        assert '<h1 class="page-title">Dashboard</h1>' in html
        assert 'id="assistant"' in html and 'placeholder="Question"' in html
        assert 'data-assistant-example' not in html and 'Find the evidence' not in html


def test_dashboard_links_to_the_work_lists(client, run):  # noqa: F811
    html = _home(client, run["kumar"])
    assert "stat-tile" not in html
    assert '<h2 class="card-title" id="batches-title">My Batches</h2>' in html
    assert f'<a href="{reverse("projects:list")}">All Batches</a>' in html
    # The evaluation is one task in the list, not a second card (plan: offer the action once).
    assert '<h2 class="card-title">Evaluations</h2>' not in html


def test_evaluation_task_opens_the_form(client, run):  # noqa: F811
    html = _home(client, run["kumar"])
    form = reverse("evaluations:form", args=[run["r1"].pk, run["b1"].pk, "mentor"])
    work = html.split('id="tasks-title"', 1)[1].split('id="my-batches"', 1)[0]
    assert html.count(f'href="{form}"') == 1 and f'href="{form}"' in work


def test_empty_faculty_sections_are_hidden(client, section, batch, make_faculty):
    reviewer = make_faculty("EMP1199", roles=[roles.REVIEWER]).user
    for user in (section["kumar"], reviewer):
        html = _home(client, user)
        assert '<h2 class="card-title">Review sessions</h2>' not in html
        assert "No review sessions" not in html and "needs attention." not in html
    assert "No evaluations." in html
    assert '<h2 class="card-title">Evaluations</h2>' not in html


def test_session_batches_print_as_ranges():
    from apps.dashboard.templatetags.dashviz import number_ranges

    assert number_ranges(list(range(1, 13))) == "1–12"
    assert number_ranges([7, 1, 2, 3, 5, 8]) == "1–3, 5, 7–8"
    assert number_ranges([]) == ""


def test_mentor_work_comes_before_the_batch_cards(client, run):  # noqa: F811
    html = _home(client, run["kumar"])
    batch = reverse("projects:detail", args=[run["b1"].project.pk])
    assert html.index('id="tasks-title"') < html.index(f'href="{batch}">Batch 1</a>')


def test_activity_codes_read_as_words():
    assert action_label("review.reviewer_assign") == "Review: reviewer assign"
    assert action_label("achievement.verify") == "Achievement: verify"
    assert action_label("login") == "Login"


def test_long_evaluation_lists_show_two_grouped_and_link_to_the_rest(rf, section):
    from django.template.loader import render_to_string

    rows = [
        {
            "review": type("R", (), {"name": "Review 1", "pk": 1, "evaluation_deadline": None})(),
            "batch": type("B", (), {"number": n, "pk": n, "offering": "IV Year"})(),
            "kind": "MENTOR",
            "missing": ["Report"],
            "evaluation": None,
            "done": False,
        }
        for n in range(1, 10)
    ]
    from apps.dashboard.services import evaluation_groups

    html = render_to_string(
        "dashboard/_evaluations.html", {"evaluations": rows, "evaluation_groups": evaluation_groups(rows)}
    )
    assert html.count(">Evaluate</a>") == 2 and html.count('aria-label="All evaluations"') == 1
    assert "7 more" in html and "Documents complete" not in html
    assert html.count("1 document missing per batch") == 1
    assert html.count("eval-group-head") == 1 and html.count("Review 1 · IV Year") == 1  # one Review · Section header


def test_each_dashboard_marks_at_most_one_primary_card(client, section, batch, head):
    """One focal card per page: the eye needs a single place to start."""
    assert _home(client, head).count("card-primary") == 1
    assert _home(client, section["kumar"]).count('class="card card-primary') <= 1
