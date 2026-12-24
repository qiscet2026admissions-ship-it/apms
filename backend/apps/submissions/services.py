"""Final submission and project completion (UC-17, BR-249..BR-260)."""

import datetime

from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.disputes.services import has_open_challenge
from apps.files import services as files
from apps.notifications.services import notify, remind_once
from apps.projects import services as projects
from apps.projects.models import Project
from apps.results.services import is_released
from apps.years.models import SemesterProject

from .models import FinalFile, FinalSubmission, PreviousFinalFile

S = FinalSubmission.Status


def submission_for(project):
    return FinalSubmission.objects.get_or_create(project=project)[0]


def opens_after(project):
    """The review whose release opens final submission, or None when it is already open (BR-249)."""
    last = project.semester.reviews.order_by("-number").first()
    if last is None:
        return None if project.semester.no_reviews_planned else "the final review"
    return None if is_released(last, project.batch.offering) else last


def checklist(submission):
    """[(item, final file or None)] in order."""
    existing = {f.item_id: f for f in submission.files.select_related("file")} if submission.pk else {}
    return [(item, existing.get(item.pk)) for item in submission.project.semester.checklist_items.all()]


def missing_items(items):
    return [item.item_name for item, file in items if item.required and file is None]


def keep_final_file(submission, item, stored):
    """Point this checklist item at the file and keep the previous one."""
    current = submission.files.filter(item=item).first()
    if current is None:
        return FinalFile.objects.create(submission=submission, item=item, file=stored)
    PreviousFinalFile.objects.create(item_file=current, file_id=current.file_id)
    current.file = stored
    current.save(update_fields=["file"])
    return current


@transaction.atomic
def upload(actor, project, item, uploaded_file):
    project = projects.lock_milestone_project(project)
    submission = submission_for(project)
    require(actor, "final.upload", submission)
    if item.semester_id != project.semester.pk:
        raise ActionNotAllowed("This item is not on the semester's checklist.")
    stored = files.store(uploaded_file, actor, "final-submissions")
    keep_final_file(submission, item, stored)
    return stored


@transaction.atomic
def submit(actor, project):
    """Submit for the Mentor; late submissions are accepted and marked Late (BR-252)."""
    project = projects.lock_milestone_project(project)
    submission = submission_for(project)
    require(actor, "final.upload", submission)
    missing = missing_items(checklist(submission))
    if missing:
        raise ActionNotAllowed("Upload these first: " + ", ".join(missing) + ".")
    now = timezone.now()
    deadline = project.semester.final_submission_deadline
    submission.status = S.RESUBMITTED if submission.status == S.RETURNED else S.SUBMITTED
    submission.submitted_by, submission.submitted_at = actor, now
    submission.is_late = submission.is_late or now > deadline
    submission.save()
    if project.status == Project.Status.ACTIVE:
        project.status = Project.Status.FINAL_SUBMISSION
        project.save(update_fields=["status"])
    notify(
        [projects.mentor_user(project)],
        "final.submitted",
        f"Batch {project.batch.number} {'resubmitted' if submission.status == S.RESUBMITTED else 'submitted'} "
        f"the final project{' (late)' if submission.is_late else ''}",
        related=project,
        link=projects.url(project, "final"),
    )
    projects.tell_followers(
        actor,
        project,
        "submissions",
        "final project submitted",
        "final",
        told=[projects.mentor_user(project)],
        action="progress.view",
    )
    return submission


@transaction.atomic
def send_back(actor, project, comment):
    """Mentor returns the submission for changes (BR-254)."""
    project = projects.lock_milestone_project(project)
    submission = submission_for(project)
    require(actor, "final.review", submission)
    comment = comment.strip()
    if not comment:
        raise ActionNotAllowed("Tell the students what to change.")
    submission.status, submission.mentor_comment = S.RETURNED, comment[:4000]
    submission.save(update_fields=["status", "mentor_comment"])
    record(actor, "final.return", submission, new={"comment": submission.mentor_comment})
    notify(
        projects.members(project),
        "final.returned",
        "Final submission returned",
        comment,
        related=project,
        link=projects.url(project, "final"),
    )
    return submission


def closure_blocker(project):
    if has_open_challenge(project):
        return "Resolve the open Milestone/TRL challenge before closing this project."
    return ""


def _require_no_challenge(project):
    blocker = closure_blocker(project)
    if blocker:
        raise ActionNotAllowed(blocker)


@transaction.atomic
def approve(actor, project, remarks=""):
    """Close the project using its recorded milestone progress."""
    project = projects.lock_milestone_project(project)
    submission = submission_for(project)
    require(actor, "final.review", submission)
    _require_no_challenge(project)
    projects.ensure_progress(project)
    from apps.projects.deliverables import completion_blockers

    blocking = completion_blockers(project)
    if blocking:
        raise ActionNotAllowed("Approve these milestones before completing the project: " + ", ".join(blocking) + ".")
    now = timezone.now()
    mentor = project.batch.mentor_assignment.faculty
    submission.status, submission.approved_by, submission.approved_at = S.APPROVED, mentor, now
    submission.closing_note = remarks.strip()[:4000]
    submission.save(update_fields=["status", "approved_by", "approved_at", "closing_note"])
    project.status, project.completed_at = Project.Status.COMPLETED, now
    project.save(update_fields=["status", "completed_at"])
    from apps.batches.services import expire_project_transfers

    expire_project_transfers(project)
    record(actor, "final.approve", submission, new={"late": submission.is_late, "remarks": submission.closing_note})
    notify(
        projects.members(project),
        "final.approved",
        "Your project is complete",
        submission.closing_note,
        related=project,
        link=reverse("rankings:index"),
    )
    projects.tell_followers(actor, project, "completion", "project completed", "overview")
    return submission


@transaction.atomic
def mark_incomplete(actor, project, reason):
    project = projects.lock_milestone_project(project)
    submission = submission_for(project)
    require(actor, "final.mark_incomplete", submission)
    _require_no_challenge(project)
    reason = reason.strip()[:4000]
    if not reason:
        raise ActionNotAllowed("Enter a reason for marking the project Incomplete.")
    projects.ensure_progress(project)
    submission.closing_note = reason
    submission.save(update_fields=["closing_note"])
    project.status = Project.Status.INCOMPLETE
    project.save(update_fields=["status"])
    from apps.batches.services import expire_project_transfers

    expire_project_transfers(project)
    record(actor, "final.incomplete", submission, new={"reason": reason, "project": project.pk})
    heads = User.objects.filter(roles__code=roles.HEAD, is_active=True)
    notify(
        [*projects.members(project), *heads],
        "final.incomplete",
        f"Batch {project.batch.number} project marked Incomplete",
        reason,
        related=project,
        link=projects.url(project, "final"),
    )
    told = [*projects.members(project), *heads]
    projects.tell_followers(actor, project, "completion", "project marked Incomplete", "overview", told=told)
    return submission


@transaction.atomic
def reopen(actor, project, reason):
    from apps.rankings.models import FrozenScore

    project = projects.lock_milestone_project(project)
    submission = submission_for(project)
    require(actor, "final.reopen", submission)
    reason = reason.strip()[:4000]
    if not reason:
        raise ActionNotAllowed("Enter a reason for reopening the project.")
    old = {
        "project_status": project.status,
        "submission_status": submission.status,
        "closing_note": submission.closing_note,
        "approved_by": submission.approved_by_id,
        "approved_at": submission.approved_at.isoformat() if submission.approved_at else None,
        "files": list(submission.files.values_list("file_id", flat=True)),
    }
    submission.status = S.RETURNED if submission.submitted_at else S.DRAFT
    submission.approved_by = submission.approved_at = None
    submission.closing_note = ""
    submission.mentor_comment = reason
    submission.save(update_fields=["status", "approved_by", "approved_at", "closing_note", "mentor_comment"])
    project.status = Project.Status.FINAL_SUBMISSION if submission.submitted_at else Project.Status.ACTIVE
    project.completed_at = None
    project.save(update_fields=["status", "completed_at"])
    FrozenScore.objects.filter(project=project).delete()
    record(actor, "final.reopen", submission, old=old, new={"reason": reason})
    notify(
        [*projects.members(project), projects.mentor_user(project)],
        "final.reopened",
        f"Batch {project.batch.number} project reopened",
        reason,
        related=project,
        link=projects.url(project, "final"),
    )
    told = [*projects.members(project), projects.mentor_user(project)]
    projects.tell_followers(actor, project, "completion", "project reopened", "overview", told=told)
    return submission


def may_open_final_file(user, record_):
    """files.access_rules['final-submissions']: the Batch, its Mentor, assigned Reviewers and Head."""
    f = (
        FinalFile.objects.filter(Q(file=record_) | Q(previous_files__file=record_))
        .select_related("submission__project__batch__offering__semester__academic_year")
        .first()
    )
    if f is None:
        return False
    project = f.submission.project
    return can(user, "progress.view", project) or (not project.semester.is_closed and record_.uploaded_by_id == user.pk)


def items_with_files(item_ids):
    """years.checklist_protection: checklist items that already have files cannot be removed."""
    return set(FinalFile.objects.filter(item_id__in=item_ids).values_list("item_id", flat=True))


def has_final_uploads(semester):
    return FinalFile.objects.filter(submission__project__batch__offering__semester=semester).exists()


def send_final_reminders(now=None):
    """A day before the final-submission deadline, remind Batches that have not submitted (BR-290)."""
    from apps.batches.models import BatchMember

    now = now or timezone.now()
    sent = 0
    for semester in SemesterProject.objects.filter(status="ACTIVE", academic_year__status="ACTIVE"):
        deadline = semester.final_submission_deadline
        if deadline is None or not now < deadline <= now + datetime.timedelta(days=1):
            continue
        waiting = Project.objects.filter(batch__offering__semester=semester).exclude(status__in=Project.CLOSED_STATUSES)
        for project in waiting.select_related("batch__offering"):
            submission = FinalSubmission.objects.filter(project=project).first()
            if (submission and not submission.editable_by_students) or opens_after(project) is not None:
                continue
            students = [
                m.enrollment.student.user
                for m in BatchMember.objects.filter(batch=project.batch).select_related("enrollment__student__user")
            ]
            sent += remind_once(
                f"final:{project.pk}:{deadline:%Y%m%d%H%M}",
                students,
                "final.reminder",
                f"Due tomorrow: final submission for Batch {project.batch.number}",
                related=project,
                link=reverse("projects:detail", args=[project.pk]) + "?tab=final",
            )
    return sent
