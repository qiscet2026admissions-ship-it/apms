from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from pytest_django.asserts import assertContains

from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification
from apps.projects import policies, services
from apps.projects.models import DiscussionPost, ProgressLog, Project
from apps.years.models import AcademicYear, SemesterProject

ENTRY = {
    "work_completed": "Sensors wired",
    "pending_work": "Dashboard",
    "issues_blockers": "None",
    "next_action": "Stream data",
}


@pytest.fixture
def project(batch):
    return batch.project


def student(section, roll):
    return next(s for s in section["students"] if s.roll_number == roll).user


def test_only_own_mentor_adds_entries_and_students_are_told(section, project):
    with pytest.raises(ActionNotAllowed, match="Fill in Next action."):  # BR-107
        services.add_progress(section["kumar"], project, {**ENTRY, "next_action": "  "})
    blank = services.add_progress(section["kumar"], project, {**ENTRY, "issues_blockers": "  "})
    assert blank.issues_blockers == "None"  # optional on the form; the entry still records it
    blank.delete()
    log = services.add_progress(section["kumar"], project, ENTRY)
    assert log.mentor.user == section["kumar"]
    assert Notification.objects.filter(user=student(section, "22CS001"), notification_type="progress.added").exists()
    with pytest.raises(ActionNotAllowed):
        services.add_progress(section["menon"], project, ENTRY)  # same Section, not this Batch's Mentor
    with pytest.raises(ActionNotAllowed):
        services.add_progress(student(section, "22CS001"), project, ENTRY)


def test_progress_entries_are_read_only_once_project_or_semester_closes(section, project):
    log = services.add_progress(section["kumar"], project, ENTRY)
    services.edit_progress(section["kumar"], log, {**ENTRY, "next_action": "Final demo"})
    Project.objects.filter(pk=project.pk).update(status="COMPLETED")
    project.refresh_from_db()
    with pytest.raises(ActionNotAllowed, match="completed"):
        services.add_progress(section["kumar"], project, ENTRY)
    log.refresh_from_db()
    with pytest.raises(ActionNotAllowed, match="completed"):
        services.edit_progress(section["kumar"], log, ENTRY)
    assert log.next_action == "Final demo"
    SemesterProject.objects.filter(pk=project.semester.pk).update(status="COMPLETED")
    log = ProgressLog.objects.get(pk=log.pk)
    with pytest.raises(ActionNotAllowed, match="Semester I is completed; its project records are read-only"):
        services.edit_progress(section["kumar"], log, ENTRY)
    with pytest.raises(ActionNotAllowed, match="read-only"):
        services.add_comment(section["kumar"], log, "Late note")
    AcademicYear.objects.update(status="ARCHIVED")
    log = ProgressLog.objects.get(pk=log.pk)
    with pytest.raises(ActionNotAllowed, match="archived"):
        services.edit_progress(section["kumar"], log, ENTRY)


def test_attendance_is_a_snapshot_and_excludes_hours_without_a_roster(section, project):
    from apps.batches.models import BatchMember
    from apps.projects.models import ProgressAttendance

    mentor = section["kumar"]
    old = ProgressLog.objects.create(
        project=project,
        mentor=project.batch.mentor_assignment.faculty,
        work_completed="Before attendance",
        pending_work="Notes",
        issues_blockers="None",
        next_action="Continue",
    )
    log = services.add_progress(mentor, project, ENTRY)
    rolls = set(log.attendance.values_list("student__roll_number", flat=True))
    assert rolls == {"22CS001", "22CS002", "22CS003"}
    assert log.attendance.filter(present=True).count() == 3
    assert not log.attendance.filter(present=False).exists()

    absent = next(row.student for row in log.attendance.all() if row.student.roll_number == "22CS003")
    kept = [row.student_id for row in log.attendance.exclude(student=absent)]
    services.edit_progress(mentor, log, {**ENTRY, "attendance": "1", "present": kept})
    assert not log.attendance.get(student=absent).present
    services.edit_progress(mentor, log, {**ENTRY, "next_action": "Still absent"})
    assert not log.attendance.get(student=absent).present  # a text edit does not tick them again

    extra = section["offering"].enrollments.get(student__roll_number="22CS004")
    BatchMember.objects.create(batch=project.batch, enrollment=extra)
    services.edit_progress(mentor, log, {**ENTRY, "attendance": "1", "present": kept})
    assert log.attendance.count() == 3
    assert not ProgressAttendance.objects.filter(log=log, student__roll_number="22CS004").exists()

    counts = services.attendance_counts(project, services._batch_students(project))
    assert project.progress_logs.count() == 2
    assert (counts[absent.pk]["present_count"], counts[absent.pk]["total"]) == (0, 1)
    present_count = counts[log.attendance.filter(present=True).first().student_id]
    assert (present_count["present_count"], present_count["total"]) == (1, 1)
    assert extra.student_id not in counts
    assert old.attendance.exists() is False
    with pytest.raises(ActionNotAllowed):
        services.add_progress(student(section, "22CS001"), project, {**ENTRY, "attendance": "1", "present": []})


def test_comments_by_batch_and_mentor_only_authors_change_them(section, project, head):
    log = services.add_progress(section["kumar"], project, ENTRY)
    priya, arjun = student(section, "22CS001"), student(section, "22CS002")
    c = services.add_comment(priya, log, "We can borrow a relay")
    services.add_comment(section["kumar"], log, "Good")
    with pytest.raises(ActionNotAllowed):
        services.add_comment(head, log, "Head cannot reply")
    with pytest.raises(ActionNotAllowed, match="only your own comments"):
        services.edit_comment(arjun, c, "Hijacked")
    services.edit_comment(priya, c, "We can borrow a relay from the IoT lab")
    services.delete_comment(priya, c)
    assert list(log.comments.values_list("text", flat=True)) == ["Good"]


def test_the_project_page_shows_ticks_and_the_hour_total(client, section, project):
    mentor = section["kumar"]
    client.force_login(mentor)
    url = reverse("projects:detail", args=[project.pk])
    present = [s.pk for s in section["students"] if s.roll_number in ("22CS001", "22CS002")]
    saved = client.post(
        f"{url}?tab=progress",
        {"action": "add_progress", "attendance": "1", "present": present, **ENTRY},
    )
    assert saved.status_code == 302
    page = client.get(f"{url}?tab=progress")
    absent_student = next(s for s in section["students"] if s.roll_number == "22CS003")
    assertContains(page, "Absent:")
    assertContains(page, absent_student.user.full_name)
    assertContains(page, "1 of 1 project hours")
    assertContains(page, "0 of 1 project hours")
    client.force_login(student(section, "22CS001"))
    denied = client.post(f"{url}?tab=progress", {"action": "add_progress", "attendance": "1", **ENTRY})
    assert denied.status_code == 302
    assert ProgressLog.objects.count() == 1


def test_today_lists_each_visible_hour_and_separates_semester_totals(client, section, project):
    mentor = section["kumar"]
    client.force_login(mentor)
    midnight = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    previous = services.add_progress(mentor, project, ENTRY)
    ProgressLog.objects.filter(pk=previous.pk).update(created_at=midnight - timedelta(minutes=1))
    missed = services.add_progress(mentor, project, {**ENTRY, "attendance": "1", "present": []})
    ProgressLog.objects.filter(pk=missed.pk).update(created_at=midnight)
    full = services.add_progress(mentor, project, ENTRY)
    ProgressLog.objects.filter(pk=full.pk).update(created_at=midnight + timedelta(hours=2))
    withdrawn = services.add_progress(mentor, project, ENTRY)
    ProgressLog.objects.filter(pk=withdrawn.pk).update(withdrawn_at=timezone.now())

    page = client.get(services.url(project, "progress"))
    assert page.context["today_hours"] == [full, missed]
    html = page.content.decode()
    today, semester = html.split("Semester attendance", 1)
    assert today.index("3 of 3 present") < today.index("0 of 3 present")
    assert "3 absent" in today and section["students"][1].user.full_name in today
    assert f'href="#project-hour-{missed.pk}"' in today
    assert f'project-hour-{withdrawn.pk}"' not in html
    assert "2 of 3 project hours" in semester and "67%" in semester
    missed_entry = semester.split(f'id="project-hour-{missed.pk}"')[1]
    assert missed_entry.index("Absent:") < missed_entry.index(ENTRY["work_completed"])


def test_unrecorded_attendance_is_distinct_from_absence_and_no_hour_today(client, section, project):
    client.force_login(section["kumar"])
    url = services.url(project, "progress")
    assertContains(client.get(url), "No project hours recorded.")
    entry = ProgressLog.objects.create(project=project, mentor=project.batch.mentor_assignment.faculty, **ENTRY)
    page = client.get(url)
    assertContains(page, "Attendance unrecorded")
    assert "0 of 0" not in page.content.decode()
    ProgressLog.objects.filter(pk=entry.pk).update(created_at=timezone.now() - timedelta(days=1))
    page = client.get(url)
    assertContains(page, "No project hour recorded today.")
    assertContains(page, f'href="#project-hour-{entry.pk}"')


def test_history_previews_older_hours_and_keeps_the_edited_entry_open(client, section, project):
    mentor = section["kumar"]
    earlier = services.add_progress(mentor, project, {**ENTRY, "issues_blockers": "Missing relay"})
    latest = services.add_progress(mentor, project, {**ENTRY, "work_completed": "Prototype tested"})
    client.force_login(mentor)
    url = services.url(project, "progress")
    html = client.get(url).content.decode()
    _, first, second = html.split('disclosure hour-entry"')
    assert first.startswith(" open>") and second.startswith(">")
    assert f'id="project-hour-{latest.pk}"' in first and f'id="project-hour-{earlier.pk}"' in second
    preview = second.split("</summary>")[0]
    assert "Sensors wired" in preview and "3 of 3 present" in preview and "Missing relay" in second
    assert "Add project hour" in html

    edit = client.get(f"{url}&edit={earlier.pk}")
    assert edit.context["editing_log"] == earlier
    assert edit.context["logs"][1].show_entry
    invalid = client.post(url, {"action": "edit_progress", "log": earlier.pk, **ENTRY, "next_action": ""})
    assertContains(invalid, "Fill in Next action.")
    assert invalid.context["logs"][1].show_entry
    assert invalid.context["edit_hour_form"]["values"]["next_action"] == ""


def test_comments_return_to_the_same_older_hour(client, section, project):
    entry = services.add_progress(section["kumar"], project, ENTRY)
    services.add_progress(section["kumar"], project, ENTRY)
    client.force_login(student(section, "22CS001"))
    url = services.url(project, "progress")
    posted = client.post(url, {"action": "comment", "log": entry.pk, "text": "Which sensor?"})
    assert posted.url == entry.get_absolute_url()
    comment = entry.comments.get()
    page = client.get(f"{url}&edit_comment={comment.pk}")
    assert page.context["logs"][1].show_entry
    assertContains(page, 'value="Which sensor?"')
    assertContains(page, 'placeholder="Add a comment"', count=1)
    assert 'value="add_progress"' not in page.content.decode()
    edited = client.post(url, {"action": "edit_comment", "comment": comment.pk, "text": "Which relay?"})
    assert edited.url == entry.get_absolute_url()
    removed = client.post(url, {"action": "delete_comment", "comment": comment.pk})
    assert removed.url == entry.get_absolute_url() and not entry.comments.exists()


def test_discussion_is_permanent_and_closes_on_completion(section, project):
    post = services.post_message(student(section, "22CS002"), project, "Draft slides uploaded")
    assert Notification.objects.filter(user=section["kumar"], notification_type="discussion.post").exists()
    assert not Notification.objects.filter(
        user=student(section, "22CS002"), notification_type="discussion.post"
    ).exists()
    with pytest.raises(ValueError):
        post.save()
    with pytest.raises(ValueError):
        post.delete()
    with pytest.raises(ActionNotAllowed):
        services.post_message(section["menon"], project, "Not my Batch")
    Project.objects.filter(pk=project.pk).update(status="COMPLETED")
    project.refresh_from_db()
    with pytest.raises(ActionNotAllowed, match="completed"):
        services.post_message(section["kumar"], project, "Too late")
    assert DiscussionPost.objects.count() == 1


def test_visibility_of_tabs(client, section, project, head, make_faculty, monkeypatch):
    url = reverse("projects:detail", args=[project.pk])
    cases = [
        (student(section, "22CS001"), True, True),
        (section["kumar"], True, True),
        (section["menon"], False, False),  # same-Section Mentor sees the project, not its log or discussion
        (head, True, True),
    ]
    for user, progress, discussion in cases:
        client.force_login(user)
        html = client.get(url).content.decode()
        assert ("?tab=progress" in html) == progress, user
        assert ("?tab=discussion" in html) == discussion, user
    reviewer = make_faculty("EMP1102", roles=[roles.REVIEWER]).user
    monkeypatch.setattr(policies, "project_viewers", [lambda u, p: u == reviewer])
    client.force_login(reviewer)
    html = client.get(url).content.decode()
    assert "?tab=progress" in html and "?tab=discussion" not in html  # assigned Reviewer: log only


def test_head_reads_but_cannot_write(client, section, project, head):
    services.add_progress(section["kumar"], project, ENTRY)
    services.post_message(section["kumar"], project, "Hello Batch 1")
    client.force_login(head)
    html = client.get(reverse("projects:detail", args=[project.pk]) + "?tab=progress").content.decode()
    assert "Sensors wired" in html and 'value="comment"' not in html and 'value="add_progress"' not in html
    html = client.get(reverse("projects:detail", args=[project.pk]) + "?tab=discussion").content.decode()
    assert "Hello Batch 1" in html and "Write a message" not in html


def test_batch_with_log_or_messages_cannot_be_deleted(section, project):
    from apps.batches import services as batches

    services.post_message(section["kumar"], project, "Welcome")
    with pytest.raises(ActionNotAllowed, match="project work"):
        batches.delete_batch(section["kumar"], project.batch)


def test_page_flow(client, section, project):
    url = reverse("projects:detail", args=[project.pk])
    client.force_login(section["kumar"])
    client.post(url + "?tab=progress", {"action": "add_progress", **ENTRY})
    log = project.progress_logs.get()
    client.force_login(student(section, "22CS003"))
    client.post(url + "?tab=progress", {"action": "comment", "log": log.pk, "text": "Thanks sir"})
    client.post(url + "?tab=discussion", {"action": "post", "text": "Meeting at 3?"})
    assert log.comments.get().text == "Thanks sir" and project.discussion.get().text == "Meeting at 3?"
