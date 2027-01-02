import datetime

import pytest
from django.urls import reverse
from django.utils import timezone
from pytest_django.asserts import assertContains, assertNotContains

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.batches import changes
from apps.batches import services as batches
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification
from apps.projects import services
from apps.reviews.models import ReviewSession
from apps.years.models import AcademicYear, SemesterProject
from conftest import enrollment_ids, mark_published

ENTRY = {
    "work_completed": "Built the prototype",
    "pending_work": "Collect test evidence",
    "issues_blockers": "Testing with live data",
    "next_action": "Run three trials with live data",
}


def test_entry_prefills_work_and_keeps_the_mentors_link_choices(client, review_world):
    w = review_world
    project = w["b1"].project
    r2 = w["semester"].reviews.get(number=2)
    mark_published(r2)
    ReviewSession.objects.filter(review=r2).update(date=timezone.localdate() + datetime.timedelta(days=2))
    first, second, *_ = services.milestone_rows(project)
    other = services.milestone_rows(w["b2"].project)[0]
    services.add_progress(w["kumar"], project, ENTRY)

    client.force_login(w["kumar"])
    url = services.url(project, "progress")
    page = client.get(url)
    form = page.context["add_hour_form"]
    assert form["values"] == {
        "work_completed": "None",
        "pending_work": ENTRY["pending_work"],
        "issues_blockers": "None",
        "next_action": "",
    }
    assert {
        option["suggestion"] for group in form["link_groups"] for option in group["options"] if option["suggestion"]
    } == {"Current Milestone", "Next scheduled Review", "Most recent completed Review"}
    assert all(not option["checked"] for group in form["link_groups"] for option in group["options"])

    rejected = client.post(url, {"action": "add_progress", **ENTRY, "milestones": [other.pk]})
    assertContains(rejected, "Choose Milestones and Reviews for this project.")
    assert rejected.context["add_hour_form"]["values"]["next_action"] == ENTRY["next_action"]
    assert project.progress_logs.count() == 1

    saved = client.post(url, {
        "action": "add_progress", **ENTRY, "milestones": [first.pk, second.pk], "reviews": [w["r1"].pk, r2.pk],
    })
    log = project.progress_logs.first()
    assert saved.status_code == 302 and saved["Location"] == log.get_absolute_url()
    assert set(log.milestones.values_list("pk", flat=True)) == {first.pk, second.pk}
    assert set(log.reviews.values_list("pk", flat=True)) == {w["r1"].pk, r2.pk}
    notices = Notification.objects.filter(notification_type="progress.added", related_entity_id=log.pk)
    assert set(notices.values_list("user_id", flat=True)) == {s.user_id for s in w["students"][:3]}
    assert set(notices.values_list("link", flat=True)) == {log.get_absolute_url()}

    client.post(url, {"action": "edit_progress", "log": log.pk, **ENTRY, "notify_batch": "0"})
    assert not Notification.objects.filter(notification_type="progress.updated").exists()
    client.post(url, {"action": "edit_progress", "log": log.pk, **ENTRY, "next_action": "Use five samples"})
    assert Notification.objects.filter(notification_type="progress.updated", link=log.get_absolute_url()).count() == 3


def test_missed_hour_keeps_previous_advice_visible_and_dates_filter_the_item(client, review_world):
    w = review_world
    project = w["b1"].project
    milestone = services.milestone_rows(project)[0]
    older = services.add_progress(w["kumar"], project, {**ENTRY, "next_action": "Early advice for the Batch"})
    older.created_at -= datetime.timedelta(days=2)
    older.save(update_fields=["created_at"])
    advice = services.add_progress(
        w["kumar"], project, {**ENTRY, "milestones": [milestone.pk], "reviews": [w["r1"].pk]}
    )
    missed = services.add_progress(w["kumar"], project, {**ENTRY, "attendance": "1", "next_action": ""})
    assert missed.attendance.filter(present=False).count() == 3

    client.force_login(w["students"][0].user)
    for url in (reverse("dashboard:home"), services.url(project)):
        page = client.get(url)
        assertContains(page, "Everyone was absent")
        assertContains(page, ENTRY["next_action"])
        assertContains(page, advice.get_absolute_url())
    assertContains(client.get(services.url(project, "progress")), f'id="project-hour-{missed.pk}"')

    for tab, pk, label in (("milestones", milestone.pk, "Milestone"), ("reviews", w["r1"].pk, "Review")):
        url = services.url(project, tab)
        dated = client.get(url, {"tab": tab, "advice_for": pk, "date_from": timezone.localdate().isoformat()})
        assertContains(dated, f"For this {label.lower()}")
        assertContains(dated, ENTRY["next_action"])
        assertNotContains(dated, "Early advice for the Batch")
        unfiltered = client.get(url, {"tab": tab, "advice_for": pk})
        assertContains(unfiltered, "Early advice for the Batch")
        assert unfiltered.context["hour_advice"]["entries"][0]["log"] == advice


def test_transfer_counts_sessions_from_both_rosters_but_grants_the_current_history(client, section, batch):
    offering = section["offering"]
    mentor = section["kumar"]
    moved_student = section["students"][1]
    enrollment = offering.enrollments.get(student=moved_student)
    rolls = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    destination = batches.create_batch(mentor, offering, 2, rolls, rolls[0])
    services.add_progress(mentor, batch.project, {**ENTRY, "next_action": "Advice in the previous Batch"})
    services.add_progress(mentor, batch.project, {**ENTRY, "attendance": "1", "present": [batch.leader_id]})
    previous = services.add_progress(
        mentor, destination.project, {**ENTRY, "next_action": "Advice before the transfer"}
    )
    changes.transfer_student(mentor, batch, destination, enrollment.pk, None)
    roster = list(previous.attendance.values_list("student_id", flat=True))
    with pytest.raises(ActionNotAllowed, match="roster changed"):
        services.add_progress(mentor, destination.project, {**ENTRY, "attendance": "1", "roster": roster})
    services.add_progress(mentor, destination.project, ENTRY)
    services.add_progress(mentor, batch.project, ENTRY)

    counts = services.attendance_counts(destination.project, [moved_student])[moved_student.pk]
    assert (counts["present_count"], counts["total"]) == (2, 3)
    client.force_login(moved_student.user)
    page = client.get(services.url(destination.project, "progress"))
    assertContains(page, "2 of 3 project hours")
    assertContains(page, "Advice before the transfer")
    assert "Advice in the previous Batch" not in client.get(services.url(batch.project, "progress")).content.decode()


def test_admin_corrections_survive_semester_close_and_archive_locks_the_audit(client, section, batch, head, make_user):
    project = batch.project
    original_mentor = section["kumar"]
    new_mentor = section["menon"]
    admin = make_user("hours-admin", roles=[roles.ADMIN])
    log = services.add_progress(original_mentor, project, {**ENTRY, "attendance": "1"})
    incoming = section["offering"].mentor_assignments.get(faculty__user=new_mentor)
    change = changes.request_reassignment(original_mentor, batch, incoming, "New mentoring assignment")
    changes.decide_change(head, change, approve=True)
    with pytest.raises(ActionNotAllowed, match="previous Mentor"):
        services.edit_progress(new_mentor, log, ENTRY)
    later = services.add_progress(new_mentor, project, {**ENTRY, "next_action": "Use a new test fixture"})
    assert later.mentor.user == new_mentor

    semester = project.semester
    client.force_login(admin)
    url = services.url(project, "progress")
    assertContains(client.get(url), "Correct attendance")
    notice_count = Notification.objects.count()
    corrected = client.post(url, {
        "action": "correct_attendance", "log": log.pk, "present": [batch.leader_id], "reason": "Verified attendance",
    })
    assert corrected.status_code == 302
    assert log.attendance.filter(present=True).get().student_id == batch.leader_id
    assert Notification.objects.count() == notice_count
    audit = AuditLog.objects.get(entity_id=log.pk, action_code="progress.attendance_corrected")
    assert audit.user == admin and audit.new_value["reason"] == "Verified attendance"

    withdrawn = client.post(url, {"action": "withdraw_progress", "log": later.pk, "reason": "Wrong Batch"})
    assert withdrawn.status_code == 302
    withdrawal = AuditLog.objects.get(entity_id=later.pk, action_code="progress.withdrawn")
    assert withdrawal.new_value["reason"] == "Wrong Batch"
    assertNotContains(client.get(url), "Use a new test fixture")
    counts = services.attendance_counts(project, [batch.leader])[batch.leader_id]
    assert (counts["present_count"], counts["total"]) == (1, 1)

    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    assertNotContains(client.get(url), "Correct attendance")
    with pytest.raises(ActionNotAllowed, match="read-only"):
        services.withdraw_progress(admin, log, "Attempt after closure")

    year = semester.academic_year
    AcademicYear.objects.filter(pk=year.pk).update(status=AcademicYear.Status.ARCHIVED)
    record(head, "academic_year.archive", year)
    with pytest.raises(ActionNotAllowed, match="archived"):
        services.withdraw_progress(admin, log, "Attempt after archive")
    AcademicYear.objects.filter(pk=year.pk).update(status=AcademicYear.Status.ACTIVE)
    with pytest.raises(ActionNotAllowed, match="archived"):
        services.withdraw_progress(admin, log, "Unarchive restored access only")
