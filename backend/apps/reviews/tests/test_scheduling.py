import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.academics import services as academics
from apps.batches import changes
from apps.batches import services as batches
from apps.batches.models import SectionOffering
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.notifications.models import Notification
from apps.reviews import scheduling, services
from apps.reviews.models import Venue
from conftest import mark_published

DAY = datetime.date(2026, 10, 14)
T10, T13 = datetime.time(10, 0), datetime.time(13, 0)


def enr(o, *rolls):
    return [o.enrollments.get(student__roll_number=r).pk for r in rolls]


@pytest.fixture
def setup(section, head, make_faculty, master, make_student, semester):
    """Section II finalised (Batch 1 Kumar, Batch 2 Menon); Section I with Batch 1 (Iyer); Shah reviews."""
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002", "22CS003"), enr(o, "22CS001")[0])
    b2 = batches.create_batch(section["menon"], o, 2, enr(o, "22CS004", "22CS005", "22CS006"), enr(o, "22CS004")[0])
    batches.confirm_formation(section["kumar"], o)
    batches.confirm_formation(section["menon"], o)
    make_student("22CS092", section="I")
    iyer = make_faculty("EMP1200")
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["I"], iyer)
    o1 = SectionOffering.objects.get(section__code="I")
    batches.sync_enrollments(o1)
    b3 = batches.create_batch(iyer.user, o1, 1, enr(o1, "22CS091", "22CS092"), enr(o1, "22CS091")[0])
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER])
    r1 = semester.reviews.get(number=1)
    services.update_settings(
        head,
        r1,
        mentor_score_max=4,
        reviewer_score_max=6,
        rubric_mode="COMMON",
        deadline=datetime.date(2026, 10, 18),
        expected_trl=None,
    )
    services.save_documents(head, r1, [("Presentation slides", True)])
    return {
        "o": o,
        "o1": o1,
        "b1": b1,
        "b2": b2,
        "b3": b3,
        "shah": shah,
        "iyer": iyer,
        "r1": r1,
        "lab3": Venue.objects.create(name="Lab 3"),
        "lab4": Venue.objects.create(name="Lab 4"),
        "kumar": section["kumar"].faculty,
        "menon": section["menon"].faculty,
    }


def session(head, s, offering, batch_list, start=T10, venue="lab3", day=DAY):
    return scheduling.save_session(
        head, s["r1"], s[offering], date=day, start_time=start, venue=s[venue], batches=batch_list
    )


def test_sessions_default_to_120_minutes_and_hold_one_section(head, setup):
    x = session(head, setup, "o", [setup["b1"], setup["b2"]])
    assert x.end_time == datetime.time(12, 0)
    with pytest.raises(ActionNotAllowed, match="Batch 1 is not in IV Year · CSE · Section II"):
        session(head, setup, "o", [setup["b3"]], start=T13)
    with pytest.raises(ActionNotAllowed, match="already has a Review 1 session"):
        session(head, setup, "o", [setup["b1"]], start=T13)


def test_clashes_on_venue_and_people(head, setup):
    scheduling.assign_reviewer(head, setup["r1"], setup["b1"], setup["shah"])
    scheduling.assign_reviewer(head, setup["r1"], setup["b3"], setup["shah"])
    session(head, setup, "o", [setup["b1"]])
    with pytest.raises(ActionNotAllowed, match="Lab 3 is already booked 10:00–12:00"):
        session(head, setup, "o1", [setup["b3"]], start=datetime.time(11, 0))
    with pytest.raises(ActionNotAllowed, match="Dr. User EMP1102|User EMP1102 is already in Review 1"):
        session(head, setup, "o1", [setup["b3"]], start=datetime.time(11, 0), venue="lab4")
    session(head, setup, "o1", [setup["b3"]], start=T13, venue="lab4")  # after 12:00 is fine


def test_cancelled_sessions_free_the_slot(head, setup):
    first = session(head, setup, "o", [setup["b1"]])
    scheduling.cancel_session(head, first)
    session(head, setup, "o", [setup["b1"], setup["b2"]])  # same slot, same venue, Batch 1 again


def test_reviewer_rules(head, setup):
    with pytest.raises(ActionNotAllowed, match="mentors Batch 1 and cannot review it"):
        scheduling.assign_reviewer(head, setup["r1"], setup["b1"], setup["kumar"])
    mentor_only = setup["iyer"]
    mentor_only.user.userrole_set.filter(role__code=roles.REVIEWER).delete()
    mentor_only.user.__dict__.pop("_role_codes", None)
    with pytest.raises(ActionNotAllowed, match="not an active Reviewer"):
        scheduling.assign_reviewer(head, setup["r1"], setup["b1"], mentor_only)
    assert scheduling.assign_by_mentor(head, setup["r1"], setup["kumar"], setup["menon"]) == 1
    assert scheduling.reviewer_for(setup["r1"], setup["b1"]) == setup["menon"]


def test_copy_assignments_between_reviews(head, setup, semester):
    scheduling.assign_reviewer(head, setup["r1"], setup["b1"], setup["shah"])
    scheduling.assign_reviewer(head, setup["r1"], setup["b2"], setup["kumar"])
    r2 = semester.reviews.get(number=2)
    copied, skipped = scheduling.copy_assignments(head, r2, setup["r1"])
    assert copied == 2 and skipped == []
    assert scheduling.reviewer_for(r2, setup["b2"]) == setup["kumar"]


def test_publish_section_by_section(head, setup, section):
    """D-06: each ready Section is published on its own; the first publication fixes the rubric."""
    from apps.evaluations import services as evals

    r1 = setup["r1"]
    problems = " ".join(scheduling.publish_problems(r1))
    assert "Section I: Batches are not finalised." in problems
    assert "No Batch has a session yet." in problems and "No Batch has a Reviewer yet." in problems
    scheduling.assign_reviewer(head, r1, setup["b1"], setup["shah"])
    scheduling.assign_reviewer(head, r1, setup["b2"], setup["shah"])
    session(head, setup, "o", [setup["b1"], setup["b2"]])
    assert scheduling.ready_sections(r1) == [setup["o"]]  # Section I is still forming
    with pytest.raises(ActionNotAllowed, match="Section I: Batches are not finalised"):
        scheduling.publish(head, r1, setup["o1"])
    scheduling.publish(head, r1, setup["o"])
    r1.refresh_from_db()
    assert r1.status == "PUBLISHED" and r1.is_published_for(setup["o"]) and not r1.is_published_for(setup["o1"])
    assert not can(head, "review.configure", r1)  # rubric fixed for every Section
    student = section["students"][0].user
    assert Notification.objects.filter(user=student, title__startswith="Review 1 scheduled").exists()
    other = setup["b3"].members.first().enrollment.student.user
    assert not Notification.objects.filter(user=other, title__startswith="Review 1").exists()
    # Evaluation opens only in the published Section.
    assert evals.get_or_start(section["kumar"], r1, setup["b1"], "MENTOR")
    with pytest.raises(ActionNotAllowed, match="not scheduled for IV Year · CSE · Section I yet"):
        evals.get_or_start(setup["iyer"].user, r1, setup["b3"], "MENTOR")
    # Changes in an unpublished Section notify nobody; in a published one they do.
    scheduling.assign_reviewer(head, r1, setup["b3"], setup["shah"])
    assert not Notification.objects.filter(
        user=setup["shah"].user, title__contains="Batch 1 of IV Year · CSE · Section I"
    ).exists()
    batches.confirm_formation(setup["iyer"].user, setup["o1"])
    session(head, setup, "o1", [setup["b3"]], start=T13)
    assert scheduling.publish_ready(head, r1) == [setup["o1"]]
    assert Notification.objects.filter(user=other, title__startswith="Review 1 scheduled").exists()
    with pytest.raises(ActionNotAllowed, match="already scheduled"):
        scheduling.publish(head, r1, setup["o1"])
    scheduling.save_session(
        head,
        r1,
        setup["o"],
        date=DAY,
        start_time=datetime.time(15, 30),
        venue=setup["lab3"],
        batches=[setup["b1"], setup["b2"]],
        session=r1.sessions.get(offering=setup["o"]),
    )
    assert Notification.objects.filter(user=student, title__contains="rescheduled").exists()


def test_publish_page_buttons(client, head, setup):
    r1 = setup["r1"]
    scheduling.assign_reviewer(head, r1, setup["b1"], setup["shah"])
    scheduling.assign_reviewer(head, r1, setup["b2"], setup["shah"])
    session(head, setup, "o", [setup["b1"], setup["b2"]])
    client.force_login(head)
    url = reverse("reviews:detail", args=[r1.pk])
    publish_form = f'action="{reverse("reviews:publish", args=[r1.pk])}"'
    assert client.get(url).content.decode().count(publish_form) == 1  # one Publish button: only Section II is ready
    response = client.post(reverse("reviews:publish", args=[r1.pk]), {"section": setup["o"].pk}, follow=True)
    assert "Scheduled IV Year · CSE · Section II." in response.content.decode()
    assert r1.publications.count() == 1


def test_review_one_starting_locks_batches(head, setup):
    r1 = setup["r1"]
    session(head, setup, "o", [setup["b1"], setup["b2"]], day=datetime.date(2026, 10, 1))
    mark_published(r1)  # also gives Section I's Batch a session that started yesterday
    assert scheduling.lock_started_formations() == 2
    setup["o"].refresh_from_db()
    assert setup["o"].formation_status == "LOCKED"
    with pytest.raises(ActionNotAllowed, match="Review 1 has begun"):
        batches.request_reopen(setup["kumar"].user, setup["o"])


def test_cancelling_a_started_review_one_session_keeps_the_roster_locked(head, setup):
    yesterday = timezone.localdate() - datetime.timedelta(days=1)
    started = session(head, setup, "o", [setup["b1"], setup["b2"]], day=yesterday)
    mark_published(setup["r1"])

    scheduling.cancel_session(head, started)

    with pytest.raises(ActionNotAllowed, match="Review 1 has begun"):
        batches.request_reopen(setup["kumar"].user, setup["o"])


def test_assigning_a_reviewer_rechecks_ownership_after_a_batch_reassignment(head, setup):
    batch = setup["b1"]
    request = changes.request_reassignment(setup["kumar"].user, batch, setup["b2"].mentor_assignment, "Reassign Batch")
    changes.decide_change(head, request, approve=True)

    with pytest.raises(ActionNotAllowed, match="mentors Batch 1 and cannot review it"):
        scheduling.assign_reviewer(head, setup["r1"], batch, setup["menon"])


def test_reassignment_approval_rejects_overlapping_upcoming_sessions(head, setup):
    tomorrow = timezone.localdate() + datetime.timedelta(days=1)
    session(head, setup, "o", [setup["b1"]], day=tomorrow)
    session(head, setup, "o", [setup["b2"]], day=tomorrow, venue="lab4")
    request = changes.request_reassignment(
        setup["kumar"].user, setup["b1"], setup["b2"].mentor_assignment, "Reassign Batch"
    )

    with pytest.raises(ActionNotAllowed, match="User EMP1090 is already in Review 1"):
        changes.decide_change(head, request, approve=True)

    setup["b1"].refresh_from_db()
    assert setup["b1"].mentor == setup["kumar"]
    request.refresh_from_db()
    assert request.status == "PENDING"


def test_assigned_reviewer_sees_project_and_log_not_discussion(client, head, setup):
    scheduling.assign_reviewer(head, setup["r1"], setup["b1"], setup["shah"])
    project = setup["b1"].project
    shah = setup["shah"].user
    assert can(shah, "project.view", project) and can(shah, "progress.view", project)
    assert not can(shah, "discussion.view", project)
    assert not can(shah, "project.view", setup["b2"].project)
    client.force_login(shah)
    assert "Batch 1" in client.get(reverse("projects:list")).content.decode()


def test_reviewer_with_open_assignment_cannot_be_deactivated(head, setup, make_user):
    scheduling.assign_reviewer(head, setup["r1"], setup["b1"], setup["shah"])
    with pytest.raises(ActionNotAllowed, match="Reviewer of Batch 1"):
        academics.change_faculty_status(make_user(roles=[roles.ADMIN]), setup["shah"], "RETIRED")


def test_pages(client, head, setup):
    client.force_login(head)
    page = client.get(reverse("reviews:sessions") + f"?review={setup['r1'].pk}").content.decode()
    assert "Add session" in page and "Lab 3" in page
    client.post(
        reverse("reviews:sessions") + f"?review={setup['r1'].pk}",
        {
            "action": "session",
            "offering": setup["o"].pk,
            "date": "2026-10-14",
            "start_time": "10:00",
            "minutes": 120,
            "venue": setup["lab3"].pk,
            "batches": [setup["b1"].pk, setup["b2"].pk],
        },
    )
    assert setup["r1"].sessions.count() == 1
    client.post(
        reverse("reviews:reviewer_assignment") + f"?review={setup['r1'].pk}",
        {"action": "batch", "batch": setup["b1"].pk, "reviewer": setup["shah"].pk},
    )
    assert scheduling.reviewer_for(setup["r1"], setup["b1"]) == setup["shah"]
    detail = client.get(reverse("reviews:detail", args=[setup["r1"].pk])).content.decode()
    assert "Blocked" in detail and "No Reviewer for Batch 2." in detail
