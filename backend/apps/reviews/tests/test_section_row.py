"""Setting up one Section from its row on the Review page: sessions, Reviewers, then Schedule.

The row posts to the Review page (sessions, Reviewers) or the publish endpoint (Schedule) and calls the
same services as the Sessions and Reviewers pages; these tests cover the routing, not the rules again.
"""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.reviews import scheduling
from apps.reviews import services as reviews
from apps.reviews.models import ReviewerAssignment, ReviewSession


@pytest.fixture
def config_review(review_world):
    """Review 2, still in set-up, with no sessions or Reviewers yet."""
    return review_world["semester"].reviews.get(number=2)


def _detail(review):
    return reverse("reviews:detail", args=[review.pk])


def _row(w, review, **extra):
    kept = "".join(f"&{k}={v}" for k, v in extra.items())
    return f"{_detail(review)}?tab=sections{kept}&sec={w['o'].pk}#sec-{w['o'].pk}"


def _session_post(w, **extra):
    return {
        "action": "row_session",
        "offering": w["o"].pk,
        "date": (timezone.localdate() + datetime.timedelta(days=5)).isoformat(),
        "start_time": "10:00",
        "minutes": "120",
        "venue": w["venue"].pk,
        "batches": [w["b1"].pk, w["b2"].pk],
        **extra,
    }


def _finish_set_up(w, review):
    reviews.update_settings(
        w["head"],
        review,
        mentor_score_max=review.mentor_score_max,
        reviewer_score_max=review.reviewer_score_max,
        rubric_mode=review.rubric_mode,
        deadline=timezone.localdate() + datetime.timedelta(days=30),
        expected_trl=None,
    )
    reviews.save_documents(w["head"], review, [("Slides", True)])


def test_an_unscheduled_row_links_to_its_panel_and_the_panel_opens_on_it(client, review_world, config_review):
    w = review_world
    client.force_login(w["head"])
    listed = client.get(_detail(config_review) + "?tab=sections").content.decode()
    assert f"&amp;sec={w['o'].pk}#sec-{w['o'].pk}" in listed and "secgrid-tile" in listed  # its tile opens the panel
    opened = client.get(_detail(config_review) + f"?tab=sections&sec={w['o'].pk}").content.decode()
    assert f'id="sec-{w["o"].pk}-panel"' in opened  # the open Section's panel is shown, not folded
    assert 'name="action" value="row_session"' in opened and 'name="action" value="row_reviewers"' in opened
    assert f'name="reviewer-{w["b1"].pk}"' in opened


def test_add_a_session_from_the_row(client, review_world, config_review):
    w = review_world
    client.force_login(w["head"])
    response = client.post(_detail(config_review), _session_post(w, status="needs"))
    assert response.status_code == 302
    assert response.url.startswith(f"{_detail(config_review)}?tab=sections&status=needs&date=")
    assert response.url.endswith(f"&sec={w['o'].pk}#sec-{w['o'].pk}")
    session = ReviewSession.objects.get(review=config_review)
    assert {b.pk for b in session.batches.all()} == {w["b1"].pk, w["b2"].pk}
    html = client.get(response.url).content.decode()
    panel = html.split(f'id="sec-{w["o"].pk}-panel"')[1]
    assert "Session saved for Batches 1–2." in panel
    assert 'aria-label="2 of 2 batches scheduled"' in panel


def test_a_refused_session_comes_back_to_the_row_with_the_reason_and_what_was_typed(
    client, review_world, config_review
):
    w = review_world
    client.force_login(w["head"])
    response = client.post(_detail(config_review), _session_post(w, venue=""))
    assert response.url.endswith(f"&sec={w['o'].pk}#sec-{w['o'].pk}") and "start_time=10%3A00" in response.url
    assert not ReviewSession.objects.filter(review=config_review).exists()
    panel = client.get(response.url).content.decode().split(f'id="sec-{w["o"].pk}-panel"')[1]
    assert "Choose a venue." in panel and 'value="10:00"' in panel


def test_assign_a_reviewer_from_the_row(client, review_world, config_review):
    w = review_world
    client.force_login(w["head"])
    response = client.post(
        _detail(config_review),
        {"action": "row_reviewers", "offering": w["o"].pk, f"reviewer-{w['b1'].pk}": w["shah"].pk},
    )
    assert response.url == _row(w, config_review)
    assert ReviewerAssignment.objects.get(review=config_review, batch=w["b1"]).reviewer == w["shah"]
    assert not ReviewerAssignment.objects.filter(review=config_review, batch=w["b2"]).exists()
    panel = client.get(response.url).content.decode().split(f'id="sec-{w["o"].pk}-panel"')[1]
    assert "Reviewer saved for 1 Batch." in panel and 'aria-label="1 of 2 batches with reviewers"' in panel


def test_a_batchs_own_mentor_is_not_offered_and_is_refused(client, review_world, config_review):
    w = review_world
    mentor = w["b1"].mentor_assignment.faculty
    client.force_login(w["head"])
    response = client.post(
        _detail(config_review), {"action": "row_reviewers", "offering": w["o"].pk, f"reviewer-{w['b1'].pk}": mentor.pk}
    )
    assert not ReviewerAssignment.objects.filter(review=config_review, batch=w["b1"]).exists()
    panel = client.get(response.url).content.decode().split(f'id="sec-{w["o"].pk}-panel"')[1]
    assert 'class="alert alert-danger' in panel


def test_schedule_from_the_row(client, review_world, config_review):
    w = review_world
    _finish_set_up(w, config_review)
    scheduling.save_session(
        w["head"],
        config_review,
        w["o"],
        date=timezone.localdate() + datetime.timedelta(days=5),
        start_time=datetime.time(14, 0),
        venue=w["venue"],
        batches=[w["b1"], w["b2"]],
    )
    for b in (w["b1"], w["b2"]):
        scheduling.assign_reviewer(w["head"], config_review, b, w["shah"])
    client.force_login(w["head"])
    panel = client.get(_row(w, config_review)).content.decode().split(f'id="sec-{w["o"].pk}-panel"')[1]
    assert "Blockers</h4>" not in panel and 'name="row" value="1"' in panel
    response = client.post(
        reverse("reviews:publish", args=[config_review.pk]), {"section": w["o"].pk, "row": "1", "status": "all"}
    )
    # The only Section is done: back to the list, with the outcome on top.
    assert response.url == reverse("reviews:detail", args=[config_review.pk]) + "?tab=sections"
    assert config_review.is_published_for(w["o"].pk)
    assert f"Scheduled {w['o']}." in client.get(response.url).content.decode()


def test_schedule_is_not_offered_while_something_is_missing(client, review_world, config_review):
    w = review_world
    client.force_login(w["head"])
    panel = client.get(_row(w, config_review)).content.decode().split(f'id="sec-{w["o"].pk}-panel"')[1]
    assert 'name="row" value="1"' not in panel and "disabled" in panel


def test_mentors_get_no_panel_and_cannot_post_row_actions(client, review_world, config_review):
    w = review_world
    client.force_login(w["kumar"])
    html = client.get(_row(w, config_review)).content.decode()
    assert f'id="sec-{w["o"].pk}-panel"' not in html and "row_session" not in html and ">Set up</a>" not in html
    client.post(_detail(config_review), _session_post(w))
    client.post(
        _detail(config_review),
        {"action": "row_reviewers", "offering": w["o"].pk, f"reviewer-{w['b2'].pk}": w["shah"].pk},
    )
    assert not ReviewSession.objects.filter(review=config_review).exists()
    assert not ReviewerAssignment.objects.filter(review=config_review).exists()


def test_a_section_outside_the_review_is_not_found(client, review_world, config_review):
    w = review_world
    client.force_login(w["head"])
    response = client.post(_detail(config_review), {**_session_post(w), "offering": 999999})
    assert response.status_code == 404


def test_a_batchs_own_choice_beats_same_reviewer_for_all(client, review_world, config_review, make_faculty):
    """Group = X, then one Batch changed to Y: that Batch saves Y; a Batch left at "Choose…" takes X."""
    from apps.core import roles as R

    w = review_world
    y = make_faculty("EMP1199", roles=[R.REVIEWER])
    kumar, menon = w["b1"].mentor_assignment.faculty, w["b2"].mentor_assignment.faculty
    client.force_login(w["head"])
    client.post(
        _detail(config_review),
        {
            "action": "row_reviewers",
            "offering": w["o"].pk,
            f"mentor-reviewer-{kumar.pk}": w["shah"].pk,
            f"reviewer-{w['b1'].pk}": y.pk,
            f"mentor-reviewer-{menon.pk}": w["shah"].pk,
            f"reviewer-{w['b2'].pk}": "",
        },
    )
    assert ReviewerAssignment.objects.get(review=config_review, batch=w["b1"]).reviewer == y
    assert ReviewerAssignment.objects.get(review=config_review, batch=w["b2"]).reviewer == w["shah"]


def test_reviewers_step_is_one_choice_per_mentor_with_per_batch_picks_folded(client, review_world, config_review):
    w = review_world
    client.force_login(w["head"])
    html = client.get(_detail(config_review) + f"?tab=sections&sec={w['o'].pk}").content.decode()
    panel = html.split(f'id="sec-{w["o"].pk}-panel"', 1)[1]
    assert panel.count("data-group-pick") <= panel.count("data-reviewer-group") and "Choose a Reviewer…" in panel
    # The rule is enforced by the choices offered, so it is not restated as text.
    assert "A Batch's own Mentor is never offered" not in panel
    assert (
        "Different Reviewer for some Batches" not in panel or 'sec-per-batch mt-1" open' not in panel
    )  # closed: all alike
