from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from pytest_django.asserts import assertContains

from apps.audit.models import AuditLog
from apps.batches.services import create_batch, replace_mentor
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification
from apps.projects import services
from apps.years import services as years

START = date(2026, 12, 15)
COLLEGE_DATES = [date(2026, 12, 22), date(2027, 1, 5), date(2027, 2, 2)]
AFTER_FIRST = [date(2026, 12, 22), date(2026, 12, 29), date(2027, 1, 26)]


def _rows(semester, dates=None):
    return [
        {
            "id": definition.pk,
            "name": definition.name,
            "description": definition.description,
            "deadline": dates[index] if dates else timezone.localdate(definition.default_deadline),
        }
        for index, definition in enumerate(semester.milestones.all())
    ]


@pytest.fixture
def clock_project(head, semester, batch):
    dates = [date(2026, 8, 10), date(2026, 8, 24), date(2026, 9, 21)]
    years.save_milestones(head, semester, _rows(semester, dates), start=START, lead=7)
    services.ensure_progress(batch.project)
    return batch.project


def _date_now(monkeypatch, day):
    moment = years.end_of_day(day)
    monkeypatch.setattr(timezone, "now", lambda: moment)


def _milestones(project):
    return list(project.milestones.select_related("definition").order_by("definition__sequence_no"))


def _due_dates(project):
    return [timezone.localdate(row.effective_deadline) for row in _milestones(project)]


def _clock(project):
    project.refresh_from_db()
    return (
        project.milestone_clock_origin,
        project.milestone_clock_anchor_sequence,
        project.milestone_clock_anchor_offset,
    )


def test_current_milestone_post_restarts_only_that_project(client, clock_project, section, semester, monkeypatch):
    project = clock_project
    offering = section["offering"]
    enrollments = list(
        offering.enrollments.filter(student__roll_number__in=("22CS004", "22CS005")).values_list("pk", flat=True)
    )
    other = create_batch(section["menon"], offering, 2, enrollments, enrollments[0]).project
    services.ensure_progress(other)
    # It is already 15 Dec in Kolkata, while the UTC calendar still shows 14 Dec.
    moment = datetime(2026, 12, 14, 19, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: moment)
    client.force_login(section["kumar"])
    url = reverse("projects:detail", args=[project.pk]) + "?tab=milestones"
    first = _milestones(project)[0]
    response = client.post(url, {"action": "approve_up_to", "progress": first.pk}, follow=True)
    assertContains(response, "(restarted from 15 Dec)", count=1)
    last = _milestones(project)[-1]
    assertContains(client.get(f"{url}&milestone={last.pk}"), "(restarted from 15 Dec)", count=1)

    notices = Notification.objects.filter(notification_type="milestone.approved", related_entity_id=project.pk)
    assert set(notices.values_list("title", flat=True)) == {f"M1 {first.definition.name} approved"}
    assert notices.count() == project.batch.members.count()
    assert _clock(project) == (START, 1, 7)
    assert _clock(other) == (None, None, None)
    assert _due_dates(project) == AFTER_FIRST
    assert _due_dates(other) == COLLEGE_DATES
    assert _milestones(project)[-1].effective_deadline > semester.final_submission_deadline
    frame = project.milestone_clock_frames.get()
    assert frame.previous_origin_date is None
    snapshots = frame.rows.order_by("progress__definition__sequence_no")
    assert [timezone.localdate(row.previous_effective_deadline) for row in snapshots] == COLLEGE_DATES[1:]
    audit = AuditLog.objects.get(action_code="milestone.clock_restart", entity_id=project.pk)
    assert audit.new_value["anchor_sequence"] == 1
    assert set(audit.new_value["deadlines"]) == {"2", "3"}


def test_stacked_approvals_restore_then_restart_again(clock_project, section, monkeypatch):
    project = clock_project
    mentor = section["kumar"]
    first, second, _ = _milestones(project)
    _date_now(monkeypatch, START)
    services.approve_milestone(mentor, first)
    assert _due_dates(project) == AFTER_FIRST
    _date_now(monkeypatch, date(2026, 12, 20))
    # second was loaded before the first restart. The approval reads its stored due again.
    services.approve_milestone(mentor, second)
    assert _clock(project) == (date(2026, 12, 20), 2, 21)
    assert _due_dates(project) == [*AFTER_FIRST[:2], date(2027, 1, 17)]
    with pytest.raises(ActionNotAllowed, match="Revoke M2 first"):
        services.revoke_milestone(mentor, first, "Returned to pending")

    services.revoke_milestone(mentor, second, "Returned to pending")
    assert not second.is_approved and timezone.localdate(second.effective_deadline) == AFTER_FIRST[1]
    assert _clock(project) == (START, 1, 7)
    assert _due_dates(project) == AFTER_FIRST
    assert project.milestone_clock_frames.get(anchor_sequence=2).revoked_at is not None
    assert project.milestone_clock_frames.filter(revoked_at__isnull=True).count() == 1

    _date_now(monkeypatch, date(2026, 12, 22))
    services.approve_milestone(mentor, second)
    assert _clock(project) == (date(2026, 12, 22), 2, 21)
    assert _due_dates(project) == [*AFTER_FIRST[:2], date(2027, 1, 19)]
    assert project.milestone_clock_frames.count() == 3
    services.revoke_milestone(mentor, second, "Returned to pending")
    services.revoke_milestone(mentor, first, "Returned to pending")
    assert _clock(project) == (None, None, None)
    assert _due_dates(project) == COLLEGE_DATES
    assert project.milestone_clock_frames.filter(revoked_at__isnull=False).count() == 3
    assert AuditLog.objects.filter(action_code="milestone.clock_restore", entity_id=project.pk).count() == 3


@pytest.mark.parametrize("late", [False, True])
def test_approve_through_uses_one_highest_anchor_or_skips_a_mixed_action(clock_project, section, monkeypatch, late):
    project = clock_project
    mentor = section["kumar"]
    first, second, _ = _milestones(project)
    _date_now(monkeypatch, date(2026, 12, 23) if late else START)
    assert services.approve_milestones_up_to(mentor, project, second) == 2
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.is_approved and second.is_approved and first.approved_at == second.approved_at
    if late:
        assert _clock(project) == (None, None, None)
        assert _due_dates(project) == COLLEGE_DATES
        assert not project.milestone_clock_frames.exists()
    else:
        assert _clock(project) == (START, 2, 21)
        assert _due_dates(project) == [*COLLEGE_DATES[:2], date(2027, 1, 12)]
        frame = project.milestone_clock_frames.get()
        assert frame.anchor_sequence == 2
        services.revoke_milestone(mentor, second, "Returned to pending")
        first.refresh_from_db()
        assert first.is_approved
        assert _due_dates(project) == COLLEGE_DATES
        services.revoke_milestone(mentor, first, "Returned to pending")
        assert project.milestone_clock_frames.count() == 1
        assert _clock(project) == (None, None, None)


@pytest.mark.parametrize("seconds_late", [0, 1])
def test_due_instant_is_inclusive(clock_project, section, monkeypatch, seconds_late):
    first = _milestones(clock_project)[0]
    now = first.effective_deadline + timedelta(seconds=seconds_late)
    monkeypatch.setattr(timezone, "now", lambda: now)
    approved = services.approve_milestone(section["kumar"], first)
    assert approved.is_approved
    assert bool(approved.approved_late) == bool(seconds_late)
    assert clock_project.milestone_clock_frames.count() == (1 if seconds_late == 0 else 0)


def test_extensions_win_and_a_new_row_uses_the_restored_schedule(clock_project, head, section, semester, monkeypatch):
    project = clock_project
    mentor = section["kumar"]
    first, second, third = _milestones(project)
    second_extended = date(2027, 1, 10)
    third_extended = date(2027, 1, 30)
    services.extend_deadline(head, second.definition, second_extended, project)
    _date_now(monkeypatch, START)
    services.approve_milestone(mentor, first)
    assert _due_dates(project) == [COLLEGE_DATES[0], second_extended, AFTER_FIRST[2]]
    assert list(project.milestone_clock_frames.get().rows.values_list("progress_id", flat=True)) == [third.pk]
    services.extend_deadline(head, third.definition, third_extended)

    new_due = date(2027, 2, 10)
    new_row = {"name": "Extra milestone", "description": "", "deadline": new_due}
    years.save_milestones(head, semester, [*_rows(semester), new_row])
    services.ensure_progress(project)
    assert _due_dates(project)[-1] == new_due - timedelta(days=7)
    services.revoke_milestone(mentor, first, "Returned to pending")
    assert _clock(project) == (None, None, None)
    assert _due_dates(project) == [COLLEGE_DATES[0], second_extended, third_extended, new_due]


def test_replaced_mentor_loses_approval_scope_without_losing_the_clock(
    clock_project, head, section, make_faculty, monkeypatch
):
    project = clock_project
    first, second, _ = _milestones(project)
    _date_now(monkeypatch, START)
    services.approve_milestone(section["kumar"], first)
    replacement = make_faculty("EMP1450", roles=[roles.MENTOR])
    replace_mentor(head, project.batch.mentor_assignment, replacement)
    assert _clock(project) == (START, 1, 7)
    assert _due_dates(project) == AFTER_FIRST
    with pytest.raises(ActionNotAllowed, match="Only the Batch's Mentor"):
        services.approve_milestone(section["kumar"], second)

    _date_now(monkeypatch, date(2026, 12, 20))
    services.approve_milestone(replacement.user, second)
    first.refresh_from_db()
    assert first.approved_by.user_id == section["kumar"].pk
    assert second.approved_by == replacement
    assert _clock(project) == (date(2026, 12, 20), 2, 21)


def _require_diagram(progress):
    from apps.years.models import DeliverableRequirement

    return DeliverableRequirement.objects.create(
        definition=progress.definition, sequence_no=1, name="Design diagram", kind="FILE", required=True
    )


def _submit_diagram(student, progress):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.projects import deliverables

    requirement = _require_diagram(progress)
    deliverables.save_item(
        student,
        progress,
        requirement.pk,
        upload=SimpleUploadedFile("diagram.pdf", b"%PDF", content_type="application/pdf"),
        revision=0,
    )
    return deliverables.submit_version(student, progress), requirement


def test_a_timely_first_submission_restarts_later_dues_when_approval_is_late(
    clock_project, section, monkeypatch, file_root
):
    project = clock_project
    first = _milestones(project)[0]
    student = section["students"][0].user
    _date_now(monkeypatch, timezone.localdate(first.effective_deadline))
    submission, requirement = _submit_diagram(student, first)
    assert submission.on_time
    approved_on = timezone.localdate(first.effective_deadline) + timedelta(days=2)
    _date_now(monkeypatch, approved_on)
    from apps.projects import deliverables

    deliverables.decide(
        section["kumar"],
        submission,
        "approve",
        outcomes={requirement.pk: {"outcome": "ACCEPTED", "feedback": ""}},
    )
    project.refresh_from_db()
    assert project.milestone_clock_origin == approved_on
    assert project.milestone_clock_frames.count() == 1


def test_a_late_first_submission_does_not_restart_later_dues(clock_project, section, monkeypatch, file_root):
    project = clock_project
    first = _milestones(project)[0]
    student = section["students"][0].user
    late = timezone.localdate(first.effective_deadline) + timedelta(days=1)
    _date_now(monkeypatch, late)
    submission, requirement = _submit_diagram(student, first)
    assert not submission.on_time
    from apps.projects import deliverables

    deliverables.decide(
        section["kumar"],
        submission,
        "approve",
        outcomes={requirement.pk: {"outcome": "ACCEPTED", "feedback": ""}},
    )
    assert _clock(project) == (None, None, None)
    assert _due_dates(project) == COLLEGE_DATES


def test_bulk_approval_does_not_restart_when_one_row_was_submitted_late(clock_project, section, monkeypatch, file_root):
    project = clock_project
    first, second, _third = _milestones(project)
    student = section["students"][0].user
    late = timezone.localdate(first.effective_deadline) + timedelta(days=1)
    _date_now(monkeypatch, late)
    submission, _requirement = _submit_diagram(student, first)
    from apps.projects.deliverable_models import DeliverableItemOutcome

    DeliverableItemOutcome.objects.create(
        item=submission.items.get(), outcome="ACCEPTED", feedback="", actor=section["kumar"]
    )
    assert services.approve_milestones_up_to(section["kumar"], project, second) == 2
    assert _clock(project) == (None, None, None)


@pytest.mark.parametrize("active", [True, False])
def test_only_active_definitions_can_block_restart_for_a_missing_offset(
    clock_project, section, semester, monkeypatch, active
):
    semester.milestones.filter(sequence_no=3).update(active=active, offset_days=None)
    _date_now(monkeypatch, START)
    approved = services.approve_milestone(section["kumar"], _milestones(clock_project)[0])
    assert approved.is_approved
    assert clock_project.milestone_clock_frames.exists() == (not active)
