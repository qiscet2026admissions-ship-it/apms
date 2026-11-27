"""Final submission and project completion (UC-17, BR-249..BR-260)."""

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit.services import record
from apps.core.permissions import ActionNotAllowed, can, require
from apps.disputes.services import has_open_challenge
from apps.files import services as files
from apps.notifications.services import notify, remind_once
from apps.projects import services as projects
from apps.projects.models import MilestoneProgress, Project
from apps.rankings.services import freeze
from apps.results.services import is_released

from .models import FinalFile, FinalSubmission

S = FinalSubmission.Status


def submission_for(project):
    return FinalSubmission.objects.get_or_create(project=project)[0]


def opens_after(project):
    """The review whose release opens final submission, or None when it is already open (BR-249)."""
    last = project.semester.reviews.order_by("-number").first()
    if last is None:
        return "the final review"
    return None if is_released(last, project.batch.offering) else last


def checklist(submission):
    """[(item, final file or None)] in order."""
    existing = {f.item_id: f for f in submission.files.select_related("file")}
    return [(item, existing.get(item.pk)) for item in submission.project.semester.checklist_items.all()]


def missing_items(submission):
    return [item.item_name for item, f in checklist(submission) if item.required and f is None]


def upload(actor, project, item, uploaded_file):
    submission = submission_for(project)
    require(actor, "final.upload", submission)
    if item.semester_id != project.semester.pk:
        raise ActionNotAllowed("This item is not on the semester's checklist.")
    with transaction.atomic():
        stored = files.store(uploaded_file, actor, "final-submissions")
        FinalFile.objects.update_or_create(submission=submission, item=item, defaults={"file": stored})
    return stored


@transaction.atomic
def submit(actor, project):
    """Submit for the Mentor; late submissions are accepted and marked Late (BR-252)."""
    submission = submission_for(project)
    require(actor, "final.upload", submission)
    missing = missing_items(submission)
    if missing:
        raise ActionNotAllowed("Upload these first: " + ", ".join(missing) + ".")
    now = timezone.now()
    deadline = project.semester.final_submission_deadline
    submission.status = S.RESUBMITTED if submission.status == S.RETURNED else S.SUBMITTED
    submission.submitted_by, submission.submitted_at = actor, now
    submission.is_late = submission.is_late or bool(deadline and now > deadline)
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
    return submission


@transaction.atomic
def send_back(actor, project, comment):
    """Mentor returns the submission for changes (BR-254)."""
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
        "Your final submission was sent back for changes",
        comment,
        related=project,
        link=projects.url(project, "final"),
    )
    return submission


@transaction.atomic
def approval_problems(project):
    """What stops the Mentor approving the final submission now; shown before the click (T-03)."""
    problems = []
    if has_open_challenge(project):
        problems.append("A Milestone/TRL challenge is open for this Batch. Resolve it before approving.")
    rows = projects.milestone_rows(project)
    pending = [r.definition.sequence_no for r in rows[:-1] if not r.is_approved]
    if pending:  # the last milestone follows the others (BR-86, BR-87)
        label = f"M{pending[0]}" if len(pending) == 1 else f"M{pending[0]}–M{pending[-1]}"
        problems.append(f"Approve {label} first.")
    return problems


def approve(actor, project):
    """Complete the project: lock everything and freeze its final ranking (BR-256..BR-260)."""
    submission = submission_for(project)
    require(actor, "final.review", submission)
    problems = approval_problems(project)
    if problems:
        raise ActionNotAllowed(" ".join(problems))
    now = timezone.now()
    mentor = project.batch.mentor_assignment.faculty
    last = project.milestones.order_by("-definition__sequence_no").first()
    if last is not None and last.status != MilestoneProgress.Status.APPROVED:
        last.status, last.approved_at, last.approved_by = MilestoneProgress.Status.APPROVED, now, mentor
        last.save(update_fields=["status", "approved_at", "approved_by"])
    submission.status, submission.approved_by, submission.approved_at = S.APPROVED, mentor, now
    submission.save(update_fields=["status", "approved_by", "approved_at"])
    frozen = freeze(project)
    project.status, project.completed_at = Project.Status.COMPLETED, now
    project.save(update_fields=["status", "completed_at"])
    record(actor, "final.approve", submission, new={"late": submission.is_late})
    record(actor, "ranking.freeze", project, new={"students": frozen})
    notify(
        projects.members(project),
        "final.approved",
        "Your project is complete",
        related=project,
        link=reverse("rankings:index"),
    )
    return submission


def may_open_final_file(user, record_):
    """files.access_rules['final-submissions']: the Batch, its Mentor, assigned Reviewers and Head."""
    f = FinalFile.objects.filter(file=record_).select_related("submission__project").first()
    return bool(f) and can(user, "progress.view", f.submission.project)


def items_with_files(item_ids):
    """years.checklist_protection: checklist items that already have files cannot be removed."""
    return set(FinalFile.objects.filter(item_id__in=item_ids).values_list("item_id", flat=True))


def send_final_reminders(now=None):
    """A day before the final-submission deadline, remind Batches that have not submitted (BR-290)."""
    import datetime

    from apps.batches.models import BatchMember
    from apps.years.models import SemesterProject

    now = now or timezone.now()
    sent = 0
    for semester in SemesterProject.objects.filter(status="ACTIVE", academic_year__status="ACTIVE"):
        deadline = semester.final_submission_deadline
        if deadline is None or not now < deadline <= now + datetime.timedelta(days=1):
            continue
        waiting = Project.objects.filter(batch__offering__semester=semester).exclude(status=Project.Status.COMPLETED)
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
