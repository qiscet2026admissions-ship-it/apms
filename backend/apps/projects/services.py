"""Project definition, milestones and TRL (UC-05..UC-07, BR-76..BR-105)."""

import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require
from apps.notifications.services import notify
from apps.reviews.models import ReviewSession
from apps.years.models import AcademicYear, MilestoneDefinition, SemesterProject
from apps.years.services import end_of_day, lock_semester

from .models import (
    DEFINITION_FIELDS,
    PROFILE_FIELDS,
    DeadlineExtension,
    DefinitionChange,
    DiscussionPost,
    MilestoneClockFrame,
    MilestoneClockFrameRow,
    MilestoneProgress,
    ProgressAttendance,
    ProgressComment,
    ProgressLog,
    Project,
)

P = MilestoneProgress.Status


def url(project, tab="overview"):
    return f"{reverse('projects:detail', args=[project.pk])}?tab={tab}"


def members(project):
    return [m.enrollment.student.user for m in project.batch.members.select_related("enrollment__student__user")]


def mentor_user(project):
    return project.batch.mentor_assignment.faculty.user


# ---------------------------------------------------------- lifecycle hooks


def create_project_for_batch(sender, instance, created, **kwargs):
    """Every Batch has exactly one semester project (Logical Schema §20)."""
    if created:
        Project.objects.get_or_create(batch=instance)


def unfinished_projects(semester):
    """years.completion_checks: every Batch's project needs a final outcome."""
    n = Project.objects.filter(batch__offering__semester=semester).exclude(status__in=Project.CLOSED_STATUSES).count()
    return [f"{n:,} project{'s are' if n != 1 else ' is'} still open."] if n else []


def has_work(project):
    return bool(
        project.title
        or project.description
        or project.abstract
        or project.domain_id
        or any(getattr(project, f) for f in PROFILE_FIELDS if f != "domain")
        or project.objectives
        or project.scope
        or project.current_trl != 1
        or project.definition_changes.exists()
        or project.milestones.filter(status=P.APPROVED).exists()
        or project.milestones.exclude(student_note="").exists()
        or project.milestones.filter(submissions__isnull=False).exists()
        or project.milestones.filter(draft__items__file__isnull=False).exists()
        or project.milestones.filter(draft__items__url__gt="").exists()
        or project.progress_logs.exists()
        or project.discussion.exists()
        or project.achievements.exists()
        or getattr(project, "final_submission", None) is not None
    )


def discard_empty_project(batch):
    project = getattr(batch, "project", None)
    if project is None:
        return
    if project.is_closed or has_work(project):
        raise ActionNotAllowed(f"Batch {batch.number} already has project work and cannot be deleted.")
    project.milestones.all().delete()
    project.delete()


# --------------------------------------------------------------- milestones


def _applicable_extensions(extensions, project):
    return extensions.filter(Q(project=project) | Q(project__isnull=True)).order_by(
        F("project_id").desc(nulls_last=True), "-set_at", "-pk"
    )


def project_extension_deadlines(project):
    """Latest batch or semester extension for each milestone, with batch extensions taking priority."""
    extensions = DeadlineExtension.objects.filter(definition__semester_id=project.batch.offering.semester_id)
    deadlines = {}
    for definition_id, deadline in _applicable_extensions(extensions, project).values_list(
        "definition_id", "new_deadline"
    ):
        deadlines.setdefault(definition_id, deadline)
    return deadlines


def effective_deadline(definition, project):
    """Latest Batch extension, else latest global extension, else the configured deadline."""
    extension = _applicable_extensions(definition.extensions.all(), project).values_list("new_deadline", flat=True)
    return extension.first() or definition.default_deadline


def instant_from_parts(definition, project, extension_deadline):
    """Calculate a missing due with the caller's loaded semester and winning extension."""
    if extension_deadline is not None:
        return extension_deadline
    offset = definition.offset_days
    if offset is None:
        return definition.default_deadline
    if project is not None and project.milestone_clock_origin is not None:
        anchor = project.milestone_clock_anchor_offset
        if anchor is None:
            return definition.default_deadline
        return end_of_day(project.milestone_clock_origin + datetime.timedelta(days=offset - anchor))
    start = definition.semester.milestone_clock_start
    if start is not None:
        return end_of_day(start + datetime.timedelta(days=offset))
    return definition.default_deadline


def approved_milestone_ids(definition_ids):
    """Milestones approved for at least one Batch; the semester setup keeps them fixed in place."""
    return set(
        MilestoneProgress.objects.filter(definition_id__in=definition_ids, status=P.APPROVED).values_list(
            "definition_id", flat=True
        )
    )


def remove_milestone_records(definition):
    """Before an unapproved milestone is removed from the semester: drop its progress rows and extensions."""
    if definition.progress.filter(status=P.APPROVED).exists():
        raise ActionNotAllowed(f"M{definition.sequence_no} is approved for some Batches and cannot be removed.")
    if definition.progress.filter(project__status__in=Project.CLOSED_STATUSES).exists():
        raise ActionNotAllowed(f"M{definition.sequence_no} is recorded for closed projects and cannot be removed.")
    from . import deliverables

    deliverables.assert_no_submissions(definition)
    draft_files = deliverables.draft_file_ids(definition)
    definition.progress.all().delete()
    definition.extensions.all().delete()
    deliverables.discard_files(draft_files)


def refresh_deadlines(definition, old_offset, clock_start):
    """Write revised college dues or move a restarted due by the offset change."""
    rows = (
        definition.progress.exclude(project__status__in=Project.CLOSED_STATUSES)
        .select_related("project")
        .select_for_update(of=("self",))
        .order_by("pk")
    )
    if clock_start is not None:
        rows = rows.filter(status=P.PENDING)
    extensions = {}
    for extension in definition.extensions.all():
        extensions.setdefault(extension.project_id, extension.new_deadline)

    changed = []
    for row in rows:
        extension_due = extensions.get(row.project_id, extensions.get(None))
        if clock_start is None:
            deadline = extension_due or definition.default_deadline
        elif extension_due is not None:
            continue
        elif row.project.milestone_clock_origin is None:
            deadline = definition.default_deadline
        elif old_offset is None or definition.offset_days in (None, old_offset):
            continue
        else:
            delta = definition.offset_days - old_offset
            deadline = end_of_day(timezone.localdate(row.effective_deadline) + datetime.timedelta(days=delta))
        if row.effective_deadline != deadline:
            row.effective_deadline = deadline
            changed.append(row)
    MilestoneProgress.objects.bulk_update(changed, ["effective_deadline"])


def lock_milestone_project(project):
    """Lock the semester before the project to serialize college and batch schedule writes."""
    semester = lock_semester(project.batch.offering.semester_id)
    locked = (
        Project.objects.select_for_update(of=("self",))
        .select_related("batch__offering", "batch__mentor_assignment__faculty")
        .get(pk=project.pk)
    )
    locked.batch.offering.semester = semester
    return locked


def _missing_definitions(project):
    return project.semester.milestones.filter(active=True).exclude(progress__project=project)


def ensure_progress(project):
    """Create missing progress under the same lock as schedule edits."""
    if project.is_closed or project.semester.is_closed or not _missing_definitions(project).exists():
        return
    with transaction.atomic():
        project = lock_milestone_project(project)
        if project.is_closed or project.semester.is_closed:
            return
        extensions = project_extension_deadlines(project)
        MilestoneProgress.objects.bulk_create(
            MilestoneProgress(
                project=project,
                definition=definition,
                effective_deadline=instant_from_parts(definition, project, extensions.get(definition.pk)),
            )
            for definition in _missing_definitions(project)
        )


def milestone_rows(project):
    """Progress rows in order, each with a display state (see _with_display)."""
    ensure_progress(project)
    rows = list(
        project.milestones.filter(definition__active=True)  # active only, as ensure_progress and rankings count them
        .select_related("definition", "approved_by__user")
        .order_by("definition__sequence_no")
    )
    extensions = project_extension_deadlines(project)
    for row in rows:
        row.is_extended = row.definition_id in extensions
        row.clock_restarted = not row.is_approved and project.milestone_clock_origin is not None and not row.is_extended
    return _with_display(rows)


def progress_summaries(projects):
    """{project pk: progress_summary} for many projects in a fixed number of queries (dashboards)."""
    projects = list(projects)
    have = set(MilestoneProgress.objects.filter(project__in=projects).values_list("project_id", "definition_id"))
    definition_ids = {}
    for project in projects:
        semester_id = project.batch.offering.semester_id  # loaded with the Batch by the caller
        if semester_id not in definition_ids:
            definition_ids[semester_id] = list(
                MilestoneDefinition.objects.filter(semester_id=semester_id, active=True).values_list("pk", flat=True)
            )
        if any((project.pk, definition_id) not in have for definition_id in definition_ids[semester_id]):
            ensure_progress(project)
    rows = {}
    for r in (
        MilestoneProgress.objects.filter(project__in=projects, definition__active=True)
        .select_related("definition", "approved_by__user")
        .order_by("project_id", "definition__sequence_no")
    ):
        rows.setdefault(r.project_id, []).append(r)
    return {p.pk: summarize_progress(_with_display(rows.get(p.pk, []))) for p in projects}


def _with_display(rows):
    """The one milestone label used on every screen: Approved, Current (or Overdue when the current one is
    past its deadline), Behind (a later milestone whose date has passed but that cannot be approved yet)
    and Not started. Display only; approval rules are unchanged."""
    current = next((r for r in rows if not r.is_approved), None)
    for r in rows:
        if r.is_approved:
            r.display = "Approved"
        elif r is current:
            r.display = "Overdue" if r.is_overdue else "Current"
        else:
            r.display = "Behind" if r.is_overdue else "Not started"
        r.is_current = r is current
    return rows


def progress_summary(project):
    return summarize_progress(milestone_rows(project))


def summarize_progress(rows):
    approved = sum(1 for r in rows if r.is_approved)
    return {
        "approved": approved,
        "total": len(rows),
        "percent": int((Decimal(100 * approved) / len(rows)).quantize(Decimal(1), ROUND_HALF_UP)) if rows else 0,
        "current": next((r for r in rows if r.is_current), None),
    }


def _clock_state(project):
    origin = project.milestone_clock_origin
    return {
        "origin": origin.isoformat() if origin is not None else None,
        "anchor_sequence": project.milestone_clock_anchor_sequence,
        "anchor_offset": project.milestone_clock_anchor_offset,
    }


def _set_project_clock(project, origin, sequence, offset):
    project.milestone_clock_origin = origin
    project.milestone_clock_anchor_sequence = sequence
    project.milestone_clock_anchor_offset = offset
    project.save(
        update_fields=["milestone_clock_origin", "milestone_clock_anchor_sequence", "milestone_clock_anchor_offset"]
    )


def _pending_after(project, sequence):
    return (
        project.milestones.filter(status=P.PENDING, definition__active=True, definition__sequence_no__gt=sequence)
        .select_related("definition")
        .order_by("definition__sequence_no")
    )


def _save_rewritten_dues(due_changes):
    changed = []
    audit = {}
    for row, deadline in due_changes:
        if row.effective_deadline != deadline:
            audit[row.definition.sequence_no] = {
                "from": row.effective_deadline.isoformat(),
                "to": deadline.isoformat(),
            }
            row.effective_deadline = deadline
            changed.append(row)
    MilestoneProgress.objects.bulk_update(changed, ["effective_deadline"])
    return audit


def _maybe_restart_clock(project, approved_rows, now, *, actor=None):
    """Record one restart after an on-time approval under the semester and project locks."""
    semester = project.semester
    if not approved_rows or semester.milestone_clock_start is None:
        return
    from . import deliverables

    if any(not deliverables.restart_qualifies(row, now) for row in approved_rows):
        return
    if semester.milestones.filter(active=True, offset_days__isnull=True).exists():
        return

    anchor = max(approved_rows, key=lambda row: row.definition.sequence_no).definition
    origin = timezone.localdate(now)
    extensions = project_extension_deadlines(project)
    due_changes = []
    for row in _pending_after(project, anchor.sequence_no):
        if row.definition_id not in extensions:
            gap = row.definition.offset_days - anchor.offset_days
            try:
                due_changes.append((row, end_of_day(origin + datetime.timedelta(days=gap))))
            except OverflowError:
                raise ActionNotAllowed("Restarting the clock would put a deadline outside the calendar.") from None

    old = _clock_state(project)
    frame = MilestoneClockFrame.objects.create(
        project=project,
        origin_date=origin,
        anchor_sequence=anchor.sequence_no,
        anchor_offset_days=anchor.offset_days,
        previous_origin_date=project.milestone_clock_origin,
        previous_anchor_sequence=project.milestone_clock_anchor_sequence,
        previous_anchor_offset_days=project.milestone_clock_anchor_offset,
        created_at=now,
    )
    MilestoneClockFrameRow.objects.bulk_create(
        MilestoneClockFrameRow(
            frame=frame,
            progress=row,
            previous_effective_deadline=row.effective_deadline,
            written_effective_deadline=deadline,
        )
        for row, deadline in due_changes
    )
    _set_project_clock(project, origin, anchor.sequence_no, anchor.offset_days)
    changes = _save_rewritten_dues(due_changes)
    record(actor, "milestone.clock_restart", project, old=old, new={**_clock_state(project), "deadlines": changes})


def _restore_clock_frame(project, progress, *, actor=None):
    """Restore the latest frame when revoke returns its anchor to Pending."""
    if project.milestone_clock_origin is None:
        return
    frame = project.milestone_clock_frames.filter(revoked_at__isnull=True).first()
    if frame is None or frame.anchor_sequence != progress.definition.sequence_no:
        return

    old = _clock_state(project)
    _set_project_clock(
        project, frame.previous_origin_date, frame.previous_anchor_sequence, frame.previous_anchor_offset_days
    )
    previous = dict(frame.rows.values_list("progress_id", "previous_effective_deadline"))
    extensions = project_extension_deadlines(project)
    due_changes = []
    for row in _pending_after(project, frame.anchor_sequence):
        if row.definition_id in extensions:
            continue
        deadline = previous.get(row.pk)
        if deadline is None:
            row.definition.semester = project.semester
            deadline = instant_from_parts(row.definition, project, None)
        due_changes.append((row, deadline))

    changes = _save_rewritten_dues(due_changes)
    frame.revoked_at = timezone.now()
    frame.save(update_fields=["revoked_at"])
    record(actor, "milestone.clock_restore", project, old=old, new={**_clock_state(project), "deadlines": changes})


def _selected_milestone(rows, pk):
    row = next((row for row in rows if row.pk == pk), None)
    if row is None:
        raise ActionNotAllowed("This milestone is no longer active. Reload the page and try again.")
    return row


class ApprovalResult:
    """How many milestones were approved, and the first one that still needs evidence."""

    def __init__(self, count, blocker="", last_sequence=None):
        self.count = count
        self.blocker = blocker
        self.last_sequence = last_sequence

    def __eq__(self, other):
        if isinstance(other, int):
            return self.count == other
        return NotImplemented

    def __bool__(self):
        return self.count > 0


def _mark_approved(progress, project, now):
    progress.project = project
    progress.status, progress.approved_at = P.APPROVED, now
    progress.approved_by = project.batch.mentor_assignment.faculty
    progress.save(update_fields=["status", "approved_at", "approved_by"])


@transaction.atomic
def approve_milestone(actor, progress, *, exception_reason="", request_key=""):
    """Approve in order (BR-86, BR-87). Evidence is required unless the Mentor records an exception."""
    from . import deliverables

    project = lock_milestone_project(progress.project)
    require(actor, "milestone.approve", project)
    rows = milestone_rows(project)
    row = _selected_milestone(rows, progress.pk)
    if row.is_approved:
        raise ActionNotAllowed(f"M{row.definition.sequence_no} is already approved.")
    earlier = [r for r in rows if r.definition.sequence_no < row.definition.sequence_no and not r.is_approved]
    if earlier:
        raise ActionNotAllowed(f"Approve M{earlier[0].definition.sequence_no} first.")
    reason = (exception_reason or "").strip()
    if reason == "" and (blocker := deliverables.evidence_blocker(row)):
        raise ActionNotAllowed(blocker)
    if row.submissions_suspended:
        raise ActionNotAllowed(
            f"M{row.definition.sequence_no} is paused until the earlier milestone is approved again."
        )
    now = timezone.now()
    progress.project, progress.definition = project, row.definition
    progress.effective_deadline = row.effective_deadline
    _mark_approved(progress, project, now)
    deliverables.after_approval(actor, progress, reason, request_key)
    _maybe_restart_clock(project, [progress], now, actor=actor)
    notify(
        members(project),
        "milestone.approved",
        f"M{row.definition.sequence_no} {row.definition.name} approved",
        related=project,
        link=url(project, "milestones"),
    )
    return progress


@transaction.atomic
def approve_milestones_up_to(actor, project, target):
    """Approve every eligible milestone up to `target`. Stop at the first missing deliverable."""
    from . import deliverables

    project = lock_milestone_project(project)
    require(actor, "milestone.approve", project)
    rows = milestone_rows(project)
    goal = _selected_milestone(rows, target.pk)
    todo = [r for r in rows if r.definition.sequence_no <= goal.definition.sequence_no and not r.is_approved]
    now = timezone.now()
    approved = []
    blocker = ""
    for row in todo:
        if row.submissions_suspended:
            blocker = f"M{row.definition.sequence_no} is paused until the earlier milestone is approved again."
            break
        message = deliverables.evidence_blocker(row)
        if message:
            blocker = message
            break
        _mark_approved(row, project, now)
        deliverables.after_approval(actor, row, "", "")
        approved.append(row)
    if approved:
        _maybe_restart_clock(project, approved, now, actor=actor)
        first, last = approved[0].definition.sequence_no, approved[-1].definition.sequence_no
        notify(
            members(project),
            "milestone.approved",
            f"M{first} approved" if first == last else f"M{first}–M{last} approved",
            related=project,
            link=url(project, "milestones"),
        )
    if blocker and not approved:
        raise ActionNotAllowed(blocker)
    return ApprovalResult(len(approved), blocker, approved[-1].definition.sequence_no if approved else None)


def batch_navigation(user, project):
    """Previous, next and available projects in the viewer's Batch navigation scope."""
    batch = project.batch
    qs = Project.objects.filter(batch__offering__semester=batch.offering.semester_id)
    if batch.mentor_assignment.faculty.user_id == user.pk:
        qs = qs.filter(batch__mentor_assignment__faculty__user=user)
    else:
        qs = qs.filter(batch__offering=batch.offering_id)
    choices = list(
        qs.order_by("batch__offering_id", "batch__number")
        .select_related("batch__offering__year", "batch__offering__branch", "batch__offering__section")
        .only("batch__number", "batch__offering__year", "batch__offering__branch", "batch__offering__section")
    )
    ordered = [choice.pk for choice in choices]
    if project.pk not in ordered:
        return None, None, []
    index = ordered.index(project.pk)
    previous = ordered[index - 1] if index else None
    following = ordered[index + 1] if index + 1 < len(ordered) else None
    return previous, following, choices


def _clear_approval(actor, progress, reason, *, notify_batch=True):
    """Return one approved milestone to Pending and restore the schedule it restarted."""
    from . import deliverables

    project = progress.project
    progress.status, progress.approved_at, progress.approved_by = P.PENDING, None, None
    progress.save(update_fields=["status", "approved_at", "approved_by"])
    record(actor, "milestone.revoke", progress, new={"reason": reason})
    _restore_clock_frame(project, progress, actor=actor)
    deliverables.after_revoke(actor, progress, reason)
    if notify_batch:
        notify(
            members(project),
            "milestone.revoked",
            f"M{progress.definition.sequence_no} {progress.definition.name} needs another approval",
            reason,
            related=project,
            link=url(project, "milestones"),
        )


@transaction.atomic
def revoke_milestone(actor, progress, reason=""):
    """Return the latest approved milestone to Pending. A reason is required."""
    reason = (reason or "").strip()
    if not reason:
        raise ActionNotAllowed("Enter a reason for returning this milestone to Pending.")
    project = lock_milestone_project(progress.project)
    require(actor, "milestone.approve", project)
    try:
        progress.refresh_from_db()
    except MilestoneProgress.DoesNotExist:
        raise ActionNotAllowed("This milestone is no longer active. Reload the page and try again.") from None
    progress.project = project
    if not progress.is_approved:
        raise ActionNotAllowed("Only an approved milestone can be revoked.")
    later = (
        project.milestones.filter(status=P.APPROVED, definition__sequence_no__gt=progress.definition.sequence_no)
        .order_by("-definition__sequence_no")
        .first()
    )
    if later:
        raise ActionNotAllowed(f"Revoke M{later.definition.sequence_no} first.")
    _clear_approval(actor, progress, reason)
    return progress


def settle_milestone(actor, progress, now):
    """Approve one milestone while settling a challenge. The evidence rules still apply."""
    from . import deliverables

    blocker = deliverables.evidence_blocker(progress)
    if blocker:
        raise ActionNotAllowed(blocker)
    _mark_approved(progress, progress.project, now)
    deliverables.after_approval(actor, progress, "", "")
    return progress


@transaction.atomic
def save_note(actor, progress, note):
    """Optional completion note from a Batch member (BR-96)."""
    project = lock_milestone_project(progress.project)
    require(actor, "milestone.note", project)
    progress.refresh_from_db(fields=["status"])
    if progress.is_approved:
        raise ActionNotAllowed("This milestone is already approved.")
    progress.student_note = note.strip()[:2000]
    progress.save(update_fields=["student_note"])


@transaction.atomic
def extend_deadline(actor, definition, new_date, project=None):
    """Head extends a deadline for one project or everyone (BR-97)."""
    semester = SemesterProject.objects.select_for_update().get(pk=definition.semester_id)
    try:
        definition = semester.milestones.get(pk=definition.pk)
    except MilestoneDefinition.DoesNotExist:
        raise ActionNotAllowed("This milestone is no longer available. Reload the page and try again.") from None
    if project is not None:
        if project.batch.offering.semester_id != semester.pk:
            raise ActionNotAllowed("Choose a project in this milestone's semester.")
        project = lock_milestone_project(project)
        if project.is_closed:
            raise ActionNotAllowed("This project is closed and locked.")
    require(actor, "milestone.extend", project or definition)
    new_deadline = end_of_day(new_date)
    ext = DeadlineExtension.objects.create(
        definition=definition, project=project, new_deadline=new_deadline, set_by=actor
    )
    rows = MilestoneProgress.objects.filter(definition=definition).exclude(project__status__in=Project.CLOSED_STATUSES)
    if project is not None:
        rows = rows.filter(project=project)
    for row in rows.select_related("project"):
        row.effective_deadline = effective_deadline(definition, row.project)
        row.save(update_fields=["effective_deadline"])
    record(
        actor,
        "milestone.extend",
        ext,
        new={
            "milestone": definition.sequence_no,
            "deadline": new_date.isoformat(),
            "project": project.pk if project else None,
        },
    )
    if project is not None:
        notify(
            members(project) + [mentor_user(project)],
            "milestone.extended",
            f"M{definition.sequence_no} deadline extended to {new_date:%d %b %Y}",
            related=project,
            link=url(project, "milestones"),
        )
    return ext


# ------------------------------------------------------------------- TRL


@transaction.atomic
def set_trl(actor, project, level):
    """The Mentor may raise, lower or skip TRL levels freely (BR-100, BR-101)."""
    locked = lock_milestone_project(project)
    require(actor, "trl.update", locked)
    if not 1 <= level <= 9:
        raise ActionNotAllowed("TRL must be between 1 and 9.")
    project.current_trl, project.trl_updated_at = level, timezone.now()
    project.save(update_fields=["current_trl", "trl_updated_at"])


# --------------------------------------------------------- problem statement


def _comma_list(text):
    seen, values = set(), []
    for value in text.split(","):
        value = value.strip()
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            values.append(value)
    return ", ".join(values)


HTTP_URL = URLValidator(schemes=["http", "https"])


def clean_profile_value(field, value):
    """Normalise one profile value, or refuse one the database could not store or the page should not link."""
    if field in ("technologies", "keywords"):
        value = _comma_list(value)
        limit = Project._meta.get_field(field).max_length
        if len(value) > limit:
            raise ActionNotAllowed(f"{field.capitalize()} are too long ({limit} characters at most).")
    elif field in ("repository_url", "demo_url") and value:
        try:
            HTTP_URL(value)
        except ValidationError:
            raise ActionNotAllowed("Enter a valid http or https link.") from None
    return value


@transaction.atomic
def update_profile(actor, project, values):
    """Batch members and the Mentor edit the descriptive profile directly; audited, no approval."""
    project = lock_milestone_project(project)
    require(actor, "project.edit_profile", project)
    old, new = {}, {}
    for field in PROFILE_FIELDS:
        if field not in values:
            continue
        value = values[field]
        value = clean_profile_value(field, value)
        previous = getattr(project, field)
        if field == "domain":
            if getattr(value, "pk", None) == project.domain_id:
                continue
            old[field] = previous.name if previous else None
            new[field] = value.name if value else None
        else:
            if value == previous:
                continue
            old[field], new[field] = previous, value
        setattr(project, field, value)
    if new:
        project.save(update_fields=list(new))
        record(actor, "project.profile", project, old=old, new=new)


@transaction.atomic
def define(actor, project, values):
    """The Mentor writes or edits the approved definition directly (BR-78, BR-79)."""
    project = lock_milestone_project(project)
    require(actor, "project.define", project)
    for field, value in values.items():
        if field not in DEFINITION_FIELDS:
            continue
        value = value.strip()
        old = getattr(project, field)
        if value == old:
            continue
        DefinitionChange.objects.create(
            project=project,
            field_name=field,
            previous_value=old,
            proposed_value=value,
            proposed_by=actor,
            decision=DefinitionChange.Decision.APPROVED,
            reviewed_by=actor,
            decision_at=timezone.now(),
        )
        setattr(project, field, value)
    project.save()


@transaction.atomic
def propose(actor, project, field, value):
    """A student proposes a change; the approved value stays until the Mentor approves (BR-80..BR-82)."""
    project = lock_milestone_project(project)
    require(actor, "project.propose", project)
    value = value.strip()
    if field not in DEFINITION_FIELDS:
        raise ActionNotAllowed("Choose what to change.")
    if not value or value == getattr(project, field):
        raise ActionNotAllowed("Enter a new value that differs from the current one.")
    change = DefinitionChange.objects.create(
        project=project,
        field_name=field,
        previous_value=getattr(project, field),
        proposed_value=value,
        proposed_by=actor,
    )
    notify(
        [mentor_user(project)],
        "project.proposal",
        f"Batch {project.batch.number} proposed a new {DEFINITION_FIELDS[field].lower()}",
        related=project,
        link=url(project, "problem"),
    )
    return change


@transaction.atomic
def propose_problem(actor, project, values):
    """Students propose the whole problem at once: one pending change per field, one notice (T-12)."""
    project = lock_milestone_project(project)
    require(actor, "project.propose", project)
    changes = []
    for field in DEFINITION_FIELDS:
        value = (values.get(field) or "").strip()
        if value and value != getattr(project, field):
            changes.append(
                DefinitionChange.objects.create(
                    project=project,
                    field_name=field,
                    previous_value=getattr(project, field),
                    proposed_value=value,
                    proposed_by=actor,
                )
            )
    if not changes:
        raise ActionNotAllowed("Write the problem before sending it.")
    notify(
        [mentor_user(project)],
        "project.proposal",
        f"Batch {project.batch.number} proposed a problem definition",
        related=project,
        link=url(project, "problem"),
    )
    return changes


@transaction.atomic
def decide_all(actor, project, approve):
    """Approve or reject every pending proposal of the project together (T-12)."""
    project = lock_milestone_project(project)
    require(actor, "project.review_proposal", project)
    pending = list(project.definition_changes.filter(decision=DefinitionChange.Decision.PENDING))
    now = timezone.now()
    for change in pending:
        change.decision = DefinitionChange.Decision.APPROVED if approve else DefinitionChange.Decision.REJECTED
        change.reviewed_by, change.decision_at = actor, now
        if approve:
            change.previous_value = getattr(project, change.field_name)
            setattr(project, change.field_name, change.proposed_value)
        change.save()
    if approve and pending:
        project.save(update_fields=sorted({c.field_name for c in pending}))
    if pending:
        notify(
            members(project),
            "project.proposal_decided",
            f"Your proposed problem definition was {'approved' if approve else 'not approved'}",
            related=project,
            link=url(project, "problem"),
        )
    return len(pending)


@transaction.atomic
def decide_proposal(actor, change, approve):
    project = lock_milestone_project(change.project)
    change.refresh_from_db()
    require(actor, "project.review_proposal", project)
    if change.decision != DefinitionChange.Decision.PENDING:
        raise ActionNotAllowed("This proposal has already been decided.")
    change.decision = DefinitionChange.Decision.APPROVED if approve else DefinitionChange.Decision.REJECTED
    change.reviewed_by, change.decision_at = actor, timezone.now()
    if approve:
        change.previous_value = getattr(project, change.field_name)
        setattr(project, change.field_name, change.proposed_value)
        project.save(update_fields=[change.field_name])
    change.save()
    notify(
        members(project),
        "project.proposal_decided",
        f"Your proposed {DEFINITION_FIELDS[change.field_name].lower()} was {'approved' if approve else 'not approved'}",
        related=project,
        link=url(project, "problem"),
    )
    return change


# ------------------------------------------------------- progress log


PROGRESS_FIELDS = ("work_completed", "pending_work", "issues_blockers", "next_action")
PROGRESS_LABELS = ("Work completed", "Pending work", "Issues / blockers", "Next action")


def _progress_values(data, *, everyone_absent):
    values = {f: (data.get(f) or "").strip() for f in PROGRESS_FIELDS}
    values["issues_blockers"] = values["issues_blockers"] or "None"
    missing = [
        label
        for field, label in zip(PROGRESS_FIELDS, PROGRESS_LABELS, strict=True)
        if not values[field] and (field != "next_action" or not everyone_absent)
    ]
    if missing:
        raise ActionNotAllowed(f"Fill in {', '.join(missing)}.")
    return values


def _batch_students(project):
    """Current members, Batch Leader first, then Roll Number. Same order as the project page."""
    students = [m.enrollment.student for m in project.batch.members.select_related("enrollment__student__user")]
    leader = project.batch.leader_id
    return sorted(students, key=lambda student: (student.pk != leader, student.roll_number))


def _posted_list(data, name):
    raw = data.getlist(name) if hasattr(data, "getlist") else data.get(name) or []
    return [raw] if isinstance(raw, (str, int)) else raw


def _present_ids(data):
    ids = set()
    for value in _posted_list(data, "present"):
        try:
            ids.add(int(value))
        except (TypeError, ValueError):
            continue
    return ids


def progress_reviews(project):
    return project.semester.reviews.filter(publications__offering=project.batch.offering).order_by("number")


def progress_review_suggestions(project):
    now = timezone.localtime()
    today, clock = now.date(), now.time()
    sessions = ReviewSession.objects.filter(
        batches=project.batch, review__in=progress_reviews(project)
    ).exclude(status=ReviewSession.Status.CANCELLED)
    upcoming = (
        sessions.filter(status=ReviewSession.Status.SCHEDULED)
        .filter(Q(date__gt=today) | Q(date=today, start_time__gte=clock))
        .exclude(review__releases__offering=project.batch.offering)
        .order_by("date", "start_time", "pk")
        .values_list("review_id", flat=True)
        .first()
    )
    completed = (
        sessions.filter(Q(date__lt=today) | Q(date=today, end_time__lte=clock))
        .order_by("-date", "-end_time", "-pk")
        .values_list("review_id", flat=True)
        .first()
    )
    return upcoming, completed


def _set_progress_links(log, data):
    if not any(key in data for key in ("progress_links", "milestones", "reviews")):
        return
    choices = (
        ("milestones", log.project.milestones.filter(definition__active=True)),
        ("reviews", progress_reviews(log.project)),
    )
    for field, available in choices:
        if "progress_links" not in data and field not in data:
            continue
        try:
            ids = {int(value) for value in _posted_list(data, field)}
        except (TypeError, ValueError):
            raise ActionNotAllowed("Choose Milestones and Reviews for this project.") from None
        selected = set(available.filter(pk__in=ids).values_list("pk", flat=True))
        if selected != ids:
            raise ActionNotAllowed("Choose Milestones and Reviews for this project.")
        linked = getattr(log, field)
        # Keep historical links if their Milestone was retired or their Review is no longer published.
        hidden = set(linked.exclude(pk__in=available.values("pk")).values_list("pk", flat=True))
        linked.set(selected | hidden)


def _notify_progress(log, *, created):
    notify(
        members(log.project),
        "progress.added" if created else "progress.updated",
        "New Project Hour" if created else "Project Hour updated",
        related=log,
        link=log.get_absolute_url(),
    )


def _lock_progress_project(project):
    try:
        return lock_milestone_project(project)
    except Project.DoesNotExist:
        raise ActionNotAllowed("This Batch’s project is no longer available.") from None


@transaction.atomic
def add_progress(actor, project, data):
    """A project-hour entry by the Batch's Mentor (BR-106..BR-108, BR-114)."""
    project = _lock_progress_project(project)
    require(actor, "progress.create", project)
    token = (data.get("client_token") or "").strip()[:40] or None
    if token:  # the project lock above serialises saves, so a repeat sees the first one's entry
        repeated = ProgressLog.objects.filter(client_token=token).first()
        if repeated is not None:
            if repeated.project_id != project.pk:
                raise ActionNotAllowed("This form was already saved for another Batch. Reload the page.")
            repeated.repeated = True
            return repeated
    roster = {student.pk for student in _batch_students(project)}
    if "roster" in data and {str(pk) for pk in roster} != {str(pk) for pk in _posted_list(data, "roster")}:
        raise ActionNotAllowed("The Batch roster changed. Check attendance and save again.")
    present = _present_ids(data) & roster if "attendance" in data else roster
    log = ProgressLog.objects.create(
        project=project,
        mentor=project.batch.mentor_assignment.faculty,
        client_token=token,
        **_progress_values(data, everyone_absent=bool(roster) and not present),
    )
    ProgressAttendance.objects.bulk_create(
        [
            ProgressAttendance(log=log, student_id=student_id, present=student_id in present)
            for student_id in sorted(roster)
        ]
    )
    _set_progress_links(log, data)
    _notify_progress(log, created=True)
    return log


def _apply_attendance(rows, present):
    changed = []
    for row in rows:
        checked = row.student_id in present
        if row.present != checked:
            row.present = checked
            changed.append(row)
    ProgressAttendance.objects.bulk_update(changed, ["present"])


@transaction.atomic
def edit_progress(actor, log, data):
    """The original Mentor can edit their entry while the semester is open."""
    project = _lock_progress_project(log.project)
    log = ProgressLog.objects.select_for_update().get(pk=log.pk)
    log.project = project
    require(actor, "progress.edit", log)
    rows = list(log.attendance.all())
    present = {row.student_id for row in rows if row.present}
    if "attendance" in data:
        checked = _present_ids(data) & {row.student_id for row in rows}
        if actor.has_role(roles.ADMIN) and checked != present:
            raise ActionNotAllowed("Use Correct attendance to record the reason for an Admin correction.")
        present = checked
    for f, value in _progress_values(data, everyone_absent=bool(rows) and not present).items():
        setattr(log, f, value)
    log.save()
    _apply_attendance(rows, present)
    _set_progress_links(log, data)
    if not actor.has_role(roles.ADMIN) and data.get("notify_batch", "1") == "1":
        _notify_progress(log, created=False)
    return log


def _lock_admin_entry(log):
    # Archive also updates the year row, so the correction and its audit record finish together.
    year = AcademicYear.objects.select_for_update().get(pk=log.project.semester.academic_year_id)
    project = lock_milestone_project(log.project)
    log = ProgressLog.objects.select_for_update().get(pk=log.pk)
    log.project = project
    log.project.semester.academic_year = year
    return log


def _correction_reason(reason):
    reason = (reason or "").strip()
    if not reason or len(reason) > 500:
        raise ActionNotAllowed("Enter a reason of up to 500 characters.")
    return reason


@transaction.atomic
def correct_progress_attendance(actor, log, data):
    log = _lock_admin_entry(log)
    require(actor, "progress.correct_attendance", log)
    reason = _correction_reason(data.get("reason", ""))
    rows = list(log.attendance.order_by("student_id"))
    if not rows:
        raise ActionNotAllowed("This entry has no recorded attendance to correct.")
    before = {row.student_id for row in rows if row.present}
    after = _present_ids(data) & {row.student_id for row in rows}
    if before == after:
        raise ActionNotAllowed("Change at least one attendance mark.")
    _apply_attendance(rows, after)
    record(
        actor,
        "progress.attendance_corrected",
        log,
        old={"present": sorted(before)},
        new={"present": sorted(after), "reason": reason},
    )
    return log


@transaction.atomic
def withdraw_progress(actor, log, reason):
    log = _lock_admin_entry(log)
    require(actor, "progress.withdraw", log)
    reason = _correction_reason(reason)
    log.withdrawn_at = timezone.now()
    log.save(update_fields=["withdrawn_at"])
    record(actor, "progress.withdrawn", log, new={"reason": reason, "project": log.project_id})


def attendance_counts(project, members):
    """Count a student's recorded roster across Batches in this semester."""
    return {
        row["student_id"]: row
        for row in ProgressAttendance.objects.filter(
            log__project__batch__offering__semester_id=project.batch.offering.semester_id,
            log__withdrawn_at__isnull=True,
            student__in=members,
        )
        .values("student_id")
        .annotate(present_count=Count("pk", filter=Q(present=True)), total=Count("pk"))
    }


def latest_project_hour(project):
    attendance = ProgressAttendance.objects.filter(log=OuterRef("pk"))
    logs = project.progress_logs.visible().select_related("mentor__user")
    latest = logs.annotate(
        has_register=Exists(attendance),
        has_attendee=Exists(attendance.filter(present=True)),
    ).first()
    return {
        "latest_log": latest,
        "latest_missed": latest and latest.has_register and not latest.has_attendee,
        "latest_advice": latest if latest and latest.next_action else logs.exclude(next_action="").first(),
    }


def prepare_attendance(logs, leader_id):
    for log in logs:
        rows = sorted(
            log.attendance.all(),
            key=lambda row: (row.student_id != leader_id, row.student.roll_number),
        )
        log.attendance_rows = rows
        log.present_names = [row.student.user.full_name for row in rows if row.present]
        log.absent_names = [row.student.user.full_name for row in rows if not row.present]
        log.has_attendance = bool(rows)
        log.everyone_absent = log.has_attendance and not log.present_names
    return logs


@transaction.atomic
def add_comment(actor, log, text):
    log.project = lock_milestone_project(log.project)
    require(actor, "progress.comment", log)
    text = text.strip()
    if not text:
        raise ActionNotAllowed("Write a comment first.")
    return ProgressComment.objects.create(log=log, author=actor, text=text[:4000])


@transaction.atomic
def edit_comment(actor, comment, text):
    log = comment.log
    log.project = lock_milestone_project(log.project)
    require(actor, "progress.comment_edit", comment)
    text = text.strip()
    if not text:
        raise ActionNotAllowed("A comment cannot be empty. Delete it instead.")
    comment.text = text[:4000]
    comment.save(update_fields=["text", "updated_at"])


@transaction.atomic
def delete_comment(actor, comment):
    log = comment.log
    log.project = lock_milestone_project(log.project)
    require(actor, "progress.comment_edit", comment)
    comment.delete()


# ---------------------------------------------------------- discussion


@transaction.atomic
def post_message(actor, project, text):
    """Posts are permanent; the discussion closes when the project completes (BR-118, BR-120)."""
    project = lock_milestone_project(project)
    require(actor, "discussion.post", project)
    text = text.strip()
    if not text:
        raise ActionNotAllowed("Write a message first.")
    post = DiscussionPost.objects.create(project=project, author=actor, text=text[:4000])
    others = [u for u in members(project) + [mentor_user(project)] if u.pk != actor.pk]
    notify(
        others,
        "discussion.post",
        f"{actor.full_name} posted in Batch {project.batch.number}'s discussion",
        related=project,
        link=url(project, "discussion"),
    )
    return post
