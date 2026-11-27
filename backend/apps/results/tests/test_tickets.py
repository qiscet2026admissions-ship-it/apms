"""Expected behaviour for open ticket T-14 (see ../TICKETS.md and ../TICKETS-PLAN.md)."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.evaluations import services as evaluations
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews import services as reviews
from conftest import service_marks


@pytest.fixture
def separate_rubrics(review_world):
    """Review 2 with separate Mentor and Reviewer rubrics (same criteria), evaluated and released."""
    w = review_world
    r2 = w["semester"].reviews.get(number=2)
    reviews.update_settings(
        w["head"],
        r2,
        mentor_score_max=r2.mentor_score_max,
        reviewer_score_max=r2.reviewer_score_max,
        rubric_mode="SEPARATE",
        deadline=timezone.localdate() + datetime.timedelta(days=30),
        expected_trl=None,
    )
    reviews.save_documents(w["head"], r2, [("Slides", True)])
    scheduling.save_session(
        w["head"],
        r2,
        w["o"],
        date=timezone.localdate() - datetime.timedelta(days=2),
        start_time=datetime.time(10, 0),
        venue=w["venue"],
        batches=[w["b1"], w["b2"]],
    )
    for b in (w["b1"], w["b2"]):
        scheduling.assign_reviewer(w["head"], r2, b, w["shah"])
    scheduling.publish(w["head"], r2, w["o"])
    for batch, mentor in ((w["b1"], w["kumar"]), (w["b2"], w["menon"])):
        for user, kind in ((mentor, "MENTOR"), (w["shah"].user, "REVIEWER")):
            ev = evaluations.get_or_start(user, r2, batch, kind)
            evaluations.submit(user, ev, service_marks(ev), [])
    results.release(w["head"], r2, w["o"])
    return {**w, "r2": r2}


def test_t14_matching_criteria_share_one_row(separate_rubrics):
    w = separate_rubrics
    rubric = w["r2"].rubrics.get(evaluator="MENTOR")
    expected = sum(s.criteria.count() for s in rubric.sections.all())
    row = results.batch_results(w["r2"], w["b1"])["rows"][0]
    assert len(row["criteria"]) == expected
    assert all(None not in line["cells"] for line in row["criteria"])


def test_t14_student_results_tab_lists_each_criterion_once(client, separate_rubrics):
    w = separate_rubrics
    client.force_login(w["students"][0].user)
    html = client.get(reverse("projects:detail", args=[w["b1"].project.pk]) + "?tab=results").content.decode()
    review2 = html[html.index("Review 2") :]
    assert review2.count("Operational Knowledge") == 1
