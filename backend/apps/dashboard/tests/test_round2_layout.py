"""Dashboards, round 2: one line per shared review blocker, attention icons by shape, compact phone views."""

from django.template.loader import render_to_string

from apps.core import roles
from apps.dashboard import services
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.reviews.models import Review


def test_attention_severity_is_an_icon_shape_with_hidden_text():
    html = {
        level: render_to_string("dashboard/_attention_item.html", {"a": {"text": "x", "link": "/", "level": level}})
        for level in ("danger", "warning", "info")
    }
    assert "ti-alert-octagon" in html["danger"] and "Urgent:" in html["danger"]
    assert "ti-alert-triangle" in html["warning"] and "ti-info-circle" in html["info"]
    assert all("status-dot" not in h and "visually-hidden" in h for h in html.values())


def test_blocked_reviews_are_bars_not_attention_lines(semester, monkeypatch):
    semester.reviews.filter(number__in=[1, 2]).update(status=Review.Status.PUBLISHED)

    def blockers(_semester, reviews):
        return {r.pk: ({1: ["no sessions"], 2: ["no sessions"]} if r.number in (1, 2) else {}, [], 0) for r in reviews}

    monkeypatch.setattr(services, "_section_blockers", blockers)
    assert not any("cannot be scheduled" in a["text"] for a in services._review_items(semester))


def test_head_has_no_overdue_tile_and_a_phone_milestone_summary(client, run):  # noqa: F811
    response = page(client, run["head"], roles.HEAD)
    assert "Batches Overdue" not in [s["label"] for s in response.context["stats"]]
    html = response.content.decode()
    assert '<th scope="col" class="d-md-none">Milestones</th>' in html and "opacity-50" not in html
    assert "Behind" in html.split('id="progress"')[1]  # legend


def test_faculty_rows_have_one_filled_button_and_a_progress_bar_in_the_header(client, run):  # noqa: F811
    from apps.reviews import scheduling

    scheduling.assign_reviewer(run["head"], run["r1"], run["b2"], run["kumar"].faculty)
    html = page(client, run["kumar"], roles.REVIEWER).content.decode()
    card = html.split('<h2 class="card-title">Evaluations</h2>', 1)[1].split("</div>\n</div>", 1)[0]
    assert "0 of 1 submitted" in card and 'aria-label="Evaluations submitted: 0 of 1 (0%)"' in card
    assert card.count("btn btn-sm btn-primary") <= 1
    assert "To Evaluate</div>" not in html


def test_odd_last_stat_tile_takes_the_full_phone_row():
    stats = [{"label": "A", "value": 1}, {"label": "B", "value": 2}, {"label": "C", "value": 3}]
    html = render_to_string("dashboard/_stats.html", {"stats": stats})
    assert html.count('class="col-6 col-md"') == 2 and html.count('class="col-12 col-md"') == 1
