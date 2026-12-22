"""Mentors assigned to a programme year prepare its timetable and remind late marks."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.batches import services as batches
from apps.batches.models import SectionOffering, YearCoordinator
from apps.core import roles
from apps.core.navigation import menu_for
from apps.core.permissions import ActionNotAllowed
from apps.evaluations.models import Evaluation
from apps.notifications.models import Notification
from apps.reviews import scheduling
from apps.reviews.models import Review, Rubric, Venue
from conftest import enrollment_ids

DAY = datetime.date(2026, 10, 14)
T10 = datetime.time(10, 0)


def _batch(actor, offering, number, rolls):
    ids = enrollment_ids(offering, *rolls)
    return batches.create_batch(actor, offering, number, ids, ids[0])


@pytest.fixture
def world(section, head, semester, make_faculty, make_student, master):
    """IV CSE II (Kumar) and IV CSE I (Iyer), plus a III Year section Kumar does not coordinate."""
    o = section["offering"]
    b1 = _batch(section["kumar"], o, 1, ("22CS001", "22CS002", "22CS003"))
    b2 = _batch(section["menon"], o, 2, ("22CS004", "22CS005", "22CS006"))
    for roll in ("22CS092", "22CS093"):
        make_student(roll, section="I")
    iyer = make_faculty("EMP1200")
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["I"], iyer)
    other = SectionOffering.objects.get(section__code="I", year__year_number=4)
    batches.sync_enrollments(other)
    b_other = _batch(iyer.user, other, 1, ("22CS091", "22CS092", "22CS093"))
    make_student("23CS001", year=3, semester=5, section="III")
    make_student("23CS002", year=3, semester=5, section="III")
    third_mentor = make_faculty("EMP1300")
    batches.assign_mentor(head, semester, master["years"][3], master["cse"], master["sections"]["III"], third_mentor)
    third = SectionOffering.objects.get(year__year_number=3)
    batches.sync_enrollments(third)
    b3 = _batch(third_mentor.user, third, 1, ("23CS001", "23CS002"))
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER])
    r1 = semester.reviews.get(number=1)
    from apps.reviews import services as review_services

    review_services.update_settings(
        head,
        r1,
        mentor_score_max=4,
        reviewer_score_max=6,
        rubric_mode="COMMON",
        deadline=datetime.date(2026, 12, 1),
        expected_trl=None,
    )
    review_services.save_documents(head, r1, [("Slides", True)])
    venue = Venue.objects.create(name="Lab 3")
    return {
        "o": o,
        "other": other,
        "third": third,
        "b1": b1,
        "b2": b2,
        "b_other": b_other,
        "b3": b3,
        "kumar": section["kumar"],
        "iyer": iyer,
        "shah": shah,
        "r1": r1,
        "venue": venue,
        "year": master["years"][4],
        "semester": semester,
        "head": head,
    }


def _coordinate(head, faculty, year):
    return batches.assign_coordinator(head, faculty, year)


def _session(actor, world, offering, batch_list, day=DAY, start=T10, review=None):
    return scheduling.save_session(
        actor,
        review or world["r1"],
        offering,
        date=day,
        start_time=start,
        venue=world["venue"],
        batches=batch_list,
    )


def _finalise(offering):
    for assignment in offering.mentor_assignments.filter(active=True):
        batches.confirm_formation(assignment.faculty.user, offering)


def test_coordinator_schedules_and_assigns_outside_their_own_batches(head, world):
    _coordinate(head, world["kumar"].faculty, world["year"])
    sitting = _session(world["kumar"], world, world["other"], [world["b_other"]])
    assert sitting.offering_id == world["other"].pk
    scheduling.assign_reviewer(world["kumar"], world["r1"], world["b1"], world["shah"])
    with pytest.raises(ActionNotAllowed, match="cannot review it"):
        scheduling.assign_reviewer(world["kumar"], world["r1"], world["b1"], world["kumar"].faculty)


def test_other_years_and_published_sections_stay_with_the_head(head, world):
    _coordinate(head, world["kumar"].faculty, world["year"])
    with pytest.raises(ActionNotAllowed, match="does not allow"):
        _session(world["kumar"], world, world["third"], [world["b3"]])
    sitting = _session(world["kumar"], world, world["o"], [world["b1"], world["b2"]])
    scheduling.assign_reviewer(head, world["r1"], world["b1"], world["shah"])
    scheduling.assign_reviewer(head, world["r1"], world["b2"], world["shah"])
    _finalise(world["o"])
    scheduling.publish(head, world["r1"], world["o"])
    with pytest.raises(ActionNotAllowed, match="Head of Projects can still change it"):
        scheduling.save_session(
            world["kumar"],
            world["r1"],
            world["o"],
            date=datetime.date(2026, 10, 15),
            start_time=T10,
            venue=world["venue"],
            batches=[world["b1"], world["b2"]],
            session=sitting,
        )
    moved = scheduling.save_session(
        head,
        world["r1"],
        world["o"],
        date=datetime.date(2026, 10, 15),
        start_time=T10,
        venue=world["venue"],
        batches=[world["b1"], world["b2"]],
        session=sitting,
    )
    assert moved.date == datetime.date(2026, 10, 15)


def test_coordinator_cannot_publish_add_a_venue_or_copy_reviewers(head, world, client):
    _coordinate(head, world["kumar"].faculty, world["year"])
    with pytest.raises(ActionNotAllowed, match="does not allow"):
        scheduling.publish(world["kumar"], world["r1"], world["o"])
    with pytest.raises(ActionNotAllowed, match="does not allow"):
        scheduling.save_venue(world["kumar"], None, "Hall")
    client.force_login(world["kumar"])
    response = client.post(
        reverse("reviews:reviewer_assignment") + f"?review={world['r1'].pk}",
        {"action": "copy", "source": world["r1"].pk, "review": world["r1"].pk},
        follow=True,
    )
    assert "does not allow" in response.content.decode()


def test_second_coordinator_overwrites_and_removal_blocks_the_next_save(head, world, make_faculty):
    from apps.audit.models import AuditLog

    _coordinate(head, world["kumar"].faculty, world["year"])
    meena = make_faculty("EMP1400")
    _coordinate(head, meena, world["year"])
    sitting = _session(world["kumar"], world, world["o"], [world["b1"], world["b2"]])
    scheduling.save_session(
        meena.user,
        world["r1"],
        world["o"],
        date=datetime.date(2026, 10, 16),
        start_time=T10,
        venue=world["venue"],
        batches=[world["b1"], world["b2"]],
        session=sitting,
    )
    assert AuditLog.objects.filter(user=meena.user, action_code="review.session_change").exists()
    duty = YearCoordinator.objects.get(faculty=world["kumar"].faculty)
    batches.remove_coordinator(head, duty)
    with pytest.raises(ActionNotAllowed, match="does not allow"):
        scheduling.assign_reviewer(world["kumar"], world["r1"], world["b_other"], world["shah"])
    _coordinate(head, world["kumar"].faculty, world["year"])
    scheduling.assign_reviewer(world["kumar"], world["r1"], world["b_other"], world["shah"])


def test_same_reviewer_does_not_cross_a_year_or_a_published_section(head, world):
    _coordinate(head, world["kumar"].faculty, world["year"])
    scheduling.assign_reviewer(head, world["r1"], world["b1"], world["shah"])
    scheduling.assign_reviewer(head, world["r1"], world["b2"], world["shah"])
    _session(head, world, world["o"], [world["b1"], world["b2"]])
    _finalise(world["o"])
    scheduling.publish(head, world["r1"], world["o"])
    with pytest.raises(ActionNotAllowed, match="No unpublished Batch"):
        scheduling.assign_by_mentor(world["kumar"], world["r1"], world["kumar"].faculty, world["shah"])
    n = scheduling.assign_by_mentor(world["kumar"], world["r1"], world["iyer"], world["shah"])
    assert n == 1
    assert scheduling.reviewer_for(world["r1"], world["b_other"]).pk == world["shah"].pk
    assert scheduling.reviewer_for(world["r1"], world["b3"]) is None


def test_menu_shows_sessions_only_while_the_duty_is_active(head, world):
    assert "Sessions" not in [item["label"] for item in menu_for(roles.MENTOR, "/")]
    _coordinate(head, world["kumar"].faculty, world["year"])
    labels = [item["label"] for item in menu_for(roles.MENTOR, "/", world["kumar"])]
    assert "Sessions" in labels and "Reviewers" in labels
    batches.remove_coordinator(head, YearCoordinator.objects.get(faculty=world["kumar"].faculty))
    assert "Sessions" not in [item["label"] for item in menu_for(roles.MENTOR, "/", world["kumar"])]


def test_duty_has_no_semester_and_still_opens_the_next_one(head, world):
    from apps.reviews.policies import allow_timetable

    duty = _coordinate(head, world["kumar"].faculty, world["year"])
    assert not hasattr(duty, "semester_id")
    from apps.reviews import services as review_services

    sem2 = world["semester"].academic_year.semesters.get(semester_no=2)
    review_services.apply_preset(head, sem2, "agreed-2026")
    batches.assign_mentor(head, sem2, world["year"], world["o"].branch, world["o"].section, world["iyer"])
    offering = SectionOffering.objects.get(semester=sem2)
    assert YearCoordinator.objects.filter(pk=duty.pk, active=True).count() == 1
    allow_timetable(world["kumar"], sem2.reviews.get(number=1), offering, "review.schedule")


def test_plain_mentor_cannot_schedule(world):
    with pytest.raises(ActionNotAllowed, match="does not allow"):
        _session(world["kumar"], world, world["o"], [world["b1"], world["b2"]])


def _publish(head, world, offering, batch_list):
    _finalise(offering)
    for batch in batch_list:
        if scheduling.reviewer_for(world["r1"], batch) is None:
            scheduling.assign_reviewer(head, world["r1"], batch, world["shah"])
    scheduling.publish(head, world["r1"], offering)


def test_progress_is_limited_to_coordinated_years_and_remind_sends_once(head, world, client, make_student):
    _coordinate(head, world["kumar"].faculty, world["year"])
    for roll in ("23CS003", "23CS004"):
        make_student(roll, year=3, semester=5, section="III")
    batches.assign_mentor(
        head,
        world["semester"],
        world["third"].year,
        world["third"].branch,
        world["third"].section,
        world["kumar"].faculty,
    )
    batches.sync_enrollments(world["third"])
    own_third = _batch(world["kumar"], world["third"], 2, ("23CS003", "23CS004"))
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    _session(head, world, world["o"], [world["b1"], world["b2"]], day=yesterday)
    _session(head, world, world["other"], [world["b_other"]], day=yesterday, start=datetime.time(13, 0))
    _session(head, world, world["third"], [world["b3"], own_third], day=yesterday, start=datetime.time(15, 0))
    for offering, batch_list in (
        (world["o"], [world["b1"], world["b2"]]),
        (world["other"], [world["b_other"]]),
        (world["third"], [world["b3"], own_third]),
    ):
        _publish(head, world, offering, batch_list)
    Review.objects.filter(pk=world["r1"].pk).update(evaluation_deadline=timezone.now() - datetime.timedelta(days=1))
    client.force_login(world["kumar"])
    page = client.get(reverse("evaluations:progress", args=[world["r1"].pk])).content.decode()
    assert "III Year" not in page
    assert "Section I" in page and "Remind overdue" in page
    assert "Save deadline" not in page and "Reopen" not in page
    work = client.get(reverse("evaluations:list")).content.decode()
    assert "III Year" in work
    preview = client.get(reverse("evaluations:remind", args=[world["r1"].pk]))
    body = preview.content.decode()
    assert world["shah"].user.full_name in body and world["iyer"].user.full_name in body
    import re

    tokens = re.findall(r'name="task" value="([^"]+)"', body)
    sent = client.post(reverse("evaluations:remind", args=[world["r1"].pk]), {"task": tokens})
    assert sent.status_code == 200
    notes = list(Notification.objects.filter(user=world["shah"].user))
    assert notes and notes[0].title.startswith("Reminder:")
    assert world["kumar"].full_name in notes[0].message and notes[0].link
    again = client.get(reverse("evaluations:remind", args=[world["r1"].pk])).content.decode()
    assert "Already reminded in the last 24 hours" in again
    client.post(reverse("evaluations:remind", args=[world["r1"].pk]), {"task": tokens})
    assert Notification.objects.filter(user=world["shah"].user).count() == len(notes)


def test_a_reminder_the_head_already_sent_is_skipped(head, world, client):
    from apps.notifications import reminders

    _coordinate(head, world["kumar"].faculty, world["year"])
    _session(head, world, world["o"], [world["b1"], world["b2"]], day=datetime.date.today() - datetime.timedelta(days=1))
    _publish(head, world, world["o"], [world["b1"], world["b2"]])
    Review.objects.filter(pk=world["r1"].pk).update(evaluation_deadline=timezone.now() - datetime.timedelta(hours=2))
    reminders.deliver(
        world["kumar"],
        reminders.evaluation_key(world["r1"].pk, world["b1"].pk, "MENTOR"),
        "evaluation.reminder",
        "Reminder: earlier",
        link="/",
    )
    client.force_login(world["kumar"])
    page = client.get(reverse("evaluations:remind", args=[world["r1"].pk])).content.decode()
    assert "Already reminded in the last 24 hours" in page
    assert world["shah"].user.full_name in page


def test_remind_respects_the_section_filter_and_the_deadline(head, world, client):
    _coordinate(head, world["kumar"].faculty, world["year"])
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    _session(head, world, world["o"], [world["b1"], world["b2"]], day=yesterday)
    _session(head, world, world["other"], [world["b_other"]], day=yesterday, start=datetime.time(13, 0))
    _publish(head, world, world["o"], [world["b1"], world["b2"]])
    _publish(head, world, world["other"], [world["b_other"]])
    Review.objects.filter(pk=world["r1"].pk).update(evaluation_deadline=timezone.now() + datetime.timedelta(days=2))
    client.force_login(world["kumar"])
    early = client.get(reverse("evaluations:remind", args=[world["r1"].pk])).content.decode()
    assert "No evaluation in this list is past its deadline" in early
    Review.objects.filter(pk=world["r1"].pk).update(evaluation_deadline=timezone.now() - datetime.timedelta(days=1))
    url = reverse("evaluations:remind", args=[world["r1"].pk]) + f"?sec={world['o'].section_id}"
    page = client.get(url).content.decode()
    assert "Section II" in page and "Section I ·" not in page
    client.post(url)
    assert Notification.objects.filter(user=world["iyer"].user, notification_type="evaluation.reminder").count() == 0
    assert Notification.objects.filter(user=world["kumar"]).exists()


def test_coordinator_page_refuses_a_deadline_post_and_another_persons_marks(head, world, client):
    _coordinate(head, world["kumar"].faculty, world["year"])
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    _session(head, world, world["o"], [world["b1"], world["b2"]], day=yesterday)
    _session(head, world, world["other"], [world["b_other"]], day=yesterday, start=datetime.time(13, 0))
    _publish(head, world, world["o"], [world["b1"], world["b2"]])
    _publish(head, world, world["other"], [world["b_other"]])
    rubric = Rubric.objects.filter(review=world["r1"]).first()
    Evaluation.objects.create(
        review=world["r1"],
        batch=world["b_other"],
        kind="REVIEWER",
        rubric=rubric,
        evaluator=world["shah"],
        status="SUBMITTED",
        started_by=world["shah"].user,
        submitted_by=world["shah"].user,
        submitted_at=timezone.now(),
    )
    client.force_login(world["kumar"])
    denied = client.post(
        reverse("evaluations:progress", args=[world["r1"].pk]),
        {"action": "deadline", "date": "2026-12-01"},
    )
    assert denied.status_code == 403
    opened = client.get(reverse("evaluations:form", args=[world["r1"].pk, world["b_other"].pk, "reviewer"]))
    assert opened.status_code == 403
    client.force_login(head)
    assert "Save deadline" in client.get(reverse("evaluations:progress", args=[world["r1"].pk])).content.decode()
