"""T-20: a Section whose Batches become final after a review has completed for the others."""

import datetime

from django.urls import reverse
from django.utils import timezone

from apps.batches import services as batches
from apps.evaluations import services as evaluations
from apps.results import services as results
from apps.reviews import scheduling
from apps.reviews.models import Review
from conftest import enrollment_ids, service_marks


def _complete_review_one(w):
    for batch, mentor in ((w["b1"], w["kumar"]), (w["b2"], w["menon"])):
        for user, kind in ((mentor, "MENTOR"), (w["shah"].user, "REVIEWER")):
            ev = evaluations.get_or_start(user, w["r1"], batch, kind)
            evaluations.submit(user, ev, service_marks(ev), [])
    results.release(w["head"], w["r1"], w["o"])
    w["r1"].refresh_from_db()
    assert w["r1"].status == Review.Status.COMPLETED


def _late_section(w, master, make_student, make_faculty):
    """IV CSE Section I gets a Mentor and finalises one Batch after Review 1 completed."""
    make_student("22CS092", section="I")
    iyer = make_faculty("EMP3002")
    batches.assign_mentor(w["head"], w["semester"], master["years"][4], master["cse"], master["sections"]["I"], iyer)
    o1 = batches.offering_for(w["semester"], master["years"][4], master["cse"], master["sections"]["I"])
    batches.sync_enrollments(o1)
    ids = enrollment_ids(o1, "22CS091", "22CS092")
    batch = batches.create_batch(iyer.user, o1, 1, ids, ids[0])
    assert batches.confirm_formation(iyer.user, o1)
    return o1, batch


def test_t20_late_section_reopens_a_completed_review(review_world, master, make_student, make_faculty):
    w = review_world
    _complete_review_one(w)
    o1, _ = _late_section(w, master, make_student, make_faculty)
    w["r1"].refresh_from_db()
    assert w["r1"].status == Review.Status.PUBLISHED  # in progress again for the new Section
    assert results.is_released(w["r1"], w["o"])  # the first Section's results stay released


def test_t20_head_can_schedule_and_publish_the_late_section(client, review_world, master, make_student, make_faculty):
    w = review_world
    _complete_review_one(w)
    o1, batch = _late_section(w, master, make_student, make_faculty)
    w["r1"].refresh_from_db()
    scheduling.save_session(
        w["head"],
        w["r1"],
        o1,
        date=timezone.localdate() - datetime.timedelta(days=1),
        start_time=datetime.time(14, 0),
        venue=w["venue"],
        batches=[batch],
    )
    scheduling.assign_reviewer(w["head"], w["r1"], batch, w["shah"])
    client.force_login(w["head"])
    page = client.post(reverse("reviews:publish", args=[w["r1"].pk]), {"section": o1.pk}, follow=True)
    assert "Scheduled IV Year · CSE · Section I." in page.content.decode()


def test_t20_sessions_page_offers_the_form_for_the_late_section(
    client, review_world, master, make_student, make_faculty
):
    w = review_world
    _complete_review_one(w)
    _late_section(w, master, make_student, make_faculty)
    client.force_login(w["head"])
    html = client.get(reverse("reviews:sessions") + f"?review={w['r1'].pk}").content.decode()
    assert "Add session" in html
