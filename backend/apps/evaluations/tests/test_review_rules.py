"""Rules found missing in the final review pass (BR-70, BR-184, BR-218)."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.batches import services as batches
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.dashboard.tests.test_dashboards import enr, submit
from apps.evaluations import services as evals
from apps.evaluations.models import Evaluation
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews import services as review_services
from apps.reviews.models import Venue
from conftest import mark_published


@pytest.fixture
def run(section, head, make_faculty, semester):
    """Batch 1 (Kumar), Batch 2 (Menon); Review 1 published; Menon reviews Batch 1, Shah reviews Batch 2."""
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002", "22CS003"), enr(o, "22CS001")[0])
    b2 = batches.create_batch(section["menon"], o, 2, enr(o, "22CS004", "22CS005", "22CS006"), enr(o, "22CS004")[0])
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER])
    r1 = semester.reviews.get(number=1)
    review_services.update_settings(
        head,
        r1,
        mentor_score_max=4,
        reviewer_score_max=6,
        rubric_mode="COMMON",
        deadline=datetime.date(2099, 1, 1),
        expected_trl=None,
    )
    scheduling.assign_reviewer(head, r1, b1, section["menon"].faculty)  # a co-Mentor of the Section
    scheduling.assign_reviewer(head, r1, b2, shah)
    mark_published(r1)
    return {"o": o, "b1": b1, "b2": b2, "r1": r1, "shah": shah.user, **section, "head": head}


def evaluate_everything(run):
    for b, mentor, reviewer in ((run["b1"], run["kumar"], run["menon"]), (run["b2"], run["menon"], run["shah"])):
        submit(mentor, run["r1"], b, "MENTOR")
        submit(reviewer, run["r1"], b, "REVIEWER")


def test_co_mentor_reviewing_a_batch_never_sees_its_mentor_marks(client, run):
    evaluate_everything(run)
    kumar_marks = Evaluation.objects.get(batch=run["b1"], kind="MENTOR")
    menon = run["menon"]
    assert not can(menon, "evaluation.view", kumar_marks)  # Menon reviews Batch 1
    assert can(run["kumar"], "evaluation.view", Evaluation.objects.get(batch=run["b2"], kind="MENTOR"))
    results.release(run["head"], run["r1"], run["o"])
    client.force_login(menon)
    page = client.get(reverse("projects:detail", args=[run["b1"].project.pk]) + "?tab=results")
    (item,) = page.context["result_items"]
    assert set(item["evaluations"]) == {"REVIEWER"}
    page = client.get(reverse("projects:detail", args=[run["b2"].project.pk]) + "?tab=results")
    (item,) = page.context["result_items"]
    assert set(item["evaluations"]) == {"MENTOR", "REVIEWER"}  # his own Batch


def test_no_reopen_after_the_section_is_released(run, head, semester, master, make_student, make_faculty):
    # A second Section keeps Review 1 running after Section II is released.
    from apps.batches.models import SectionOffering

    make_student("22CS092", section="I")
    make_student("22CS093", section="I")
    iyer = make_faculty("EMP1200")
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["I"], iyer)
    o1 = SectionOffering.objects.get(section__code="I")
    batches.sync_enrollments(o1)
    batches.create_batch(iyer.user, o1, 1, enr(o1, "22CS091", "22CS092", "22CS093"), enr(o1, "22CS091")[0])
    evaluate_everything(run)
    ev = Evaluation.objects.get(batch=run["b1"], kind="REVIEWER")
    tomorrow = timezone.localdate() + datetime.timedelta(days=1)
    evals.reopen(run["head"], ev, tomorrow)  # before release: allowed
    submit(run["menon"], run["r1"], run["b1"], "REVIEWER")
    results.release(run["head"], run["r1"], run["o"])
    ev.refresh_from_db()
    run["r1"].refresh_from_db()
    assert run["r1"].status != "COMPLETED"
    with pytest.raises(ActionNotAllowed, match="results are released for this Section"):
        evals.reopen(run["head"], ev, tomorrow)


def test_batches_lock_when_review_one_starts_without_waiting_for_the_timer(run):
    from apps.reviews.models import ReviewSession

    ReviewSession.objects.filter(review=run["r1"], venue__name="Test Room").delete()  # this test sets the time
    o = run["o"]
    batches.confirm_formation(run["kumar"], o)
    batches.confirm_formation(run["menon"], o)
    now = timezone.localtime()
    started = (now - datetime.timedelta(minutes=5)).time()
    if started > now.time():  # just after midnight: use a session that started yesterday
        day, started = now.date() - datetime.timedelta(days=1), datetime.time(10, 0)
    else:
        day = now.date()
    from apps.reviews.models import ReviewSession

    session = ReviewSession.objects.create(
        review=run["r1"],
        offering=o,
        date=day,
        start_time=started,
        end_time=datetime.time(23, 59),
        venue=Venue.objects.create(name="Lab 9"),
    )
    session.batches.set([run["b1"], run["b2"]])
    o.refresh_from_db()
    assert o.formation_status == "FINALISED"  # apms_tick has not run
    with pytest.raises(ActionNotAllowed, match="Review 1 has begun"):
        batches.request_reopen(run["kumar"], o)
