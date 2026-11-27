"""Project definition, milestones and TRL (UC-05..UC-07, BR-76..BR-105)."""

from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit.services import record
from apps.core.permissions import ActionNotAllowed, require
from apps.notifications.services import notify
from apps.years.models import MilestoneDefinition
from apps.years.services import end_of_day

from .models import (
    DEFINITION_FIELDS,
    PROFILE_FIELDS,
    DeadlineExtension,
    DefinitionChange,
    DiscussionPost,
    MilestoneProgress,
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
    """years.completion_checks: every Batch's project must be completed (BR-261, BR-272)."""
    n = Project.objects.filter(batch__offering__semester=semester).exclude(status=Project.Status.COMPLETED).count()
    return [f"{n:,} project{'s are' if n != 1 else ' is'} not completed."] if n else []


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
        or project.progress_logs.exists()
        or project.discussion.exists()
        or project.achievements.exists()
    )


def discard_empty_project(batch):
    project = getattr(batch, "project", None)
    if project is None:
        return
    if has_work(project):
        raise ActionNotAllowed(f"Batch {batch.number} already has project work and cannot be deleted.")
    project.milestones.all().delete()
    project.delete()


# --------------------------------------------------------------- milestones


def effective_deadline(definition, project):
    """Latest Batch extension, else latest global extension, else the configured deadline."""
    ext = (
        DeadlineExtension.objects.filter(definition=definition, project=project).first()
        or DeadlineExtension.objects.filter(definition=definition, project__isnull=True).first()
    )
    return ext.new_deadline if ext else definition.default_deadline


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
    definition.progress.all().delete()
    definition.extensions.all().delete()


def refresh_deadlines(definition):
    """After the configured deadline changes, recompute each Batch's due date (own extensions still win)."""
    for row in definition.progress.select_related("project"):
        row.effective_deadline = effective_deadline(definition, row.project)
        row.save(update_fields=["effective_deadline"])


def ensure_progress(project):
    """Create a progress row for every active milestone of the semester."""
    existing = set(project.milestones.values_list("definition_id", flat=True))
    for definition in project.semester.milestones.filter(active=True):
        if definition.pk not in existing:
            MilestoneProgress.objects.create(
                project=project, definition=definition, effective_deadline=effective_deadline(definition, project)
            )


def milestone_rows(project):
    """Progress rows in order, each with a display state (see _with_display)."""
    ensure_progress(project)
    rows = list(
        project.milestones.filter(definition__active=True)  # active only, as ensure_progress and rankings count them
        .select_related("definition", "approved_by__user")
        .order_by("definition__sequence_no")
    )
    return _with_display(rows)


def progress_summaries(projects):
    """{project pk: progress_summary} for many projects in a fixed number of queries (dashboards)."""
    projects = list(projects)
    have = set(MilestoneProgress.objects.filter(project__in=projects).values_list("project_id", "definition_id"))
    definitions = {}
    for project in projects:
        semester_id = project.batch.offering.semester_id  # loaded with the Batch by the caller
        if semester_id not in definitions:
            definitions[semester_id] = list(MilestoneDefinition.objects.filter(semester_id=semester_id, active=True))
        for d in definitions[semester_id]:
            if (project.pk, d.pk) not in have:  # first view only: same rows ensure_progress would create
                MilestoneProgress.objects.create(
                    project=project, definition=d, effective_deadline=effective_deadline(d, project)
                )
    rows = {}
    for r in (
        MilestoneProgress.objects.filter(project__in=projects, definition__active=True)
        .select_related("definition", "approved_by__user")
        .order_by("project_id", "definition__sequence_no")
    ):
        rows.setdefault(r.project_id, []).append(r)
    return {p.pk: _summary(_with_display(rows.get(p.pk, []))) for p in projects}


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
        r.is_last = r is rows[-1]
    return rows


def progress_summary(project):
    return _summary(milestone_rows(project))


def _summary(rows):
    approved = sum(1 for r in rows if r.is_approved)
    return {
        "approved": approved,
        "total": len(rows),
        "percent": int((Decimal(100 * approved) / len(rows)).quantize(Decimal(1), ROUND_HALF_UP)) if rows else 0,
        "current": next((r for r in rows if r.is_current), None),
    }


@transaction.atomic
def approve_milestone(actor, progress):
    """Approve in order (BR-86, BR-87); late approval is allowed (BR-91)."""
    project = progress.project
    require(actor, "milestone.approve", project)
    rows = milestone_rows(project)
    row = next(r for r in rows if r.pk == progress.pk)
    if row.is_approved:
        raise ActionNotAllowed(f"M{row.definition.sequence_no} is already approved.")
    if row.is_last:
        raise ActionNotAllowed("The last milestone is approved when the Mentor approves the final submission.")
    earlier = [r for r in rows if r.definition.sequence_no < row.definition.sequence_no and not r.is_approved]
    if earlier:
        raise ActionNotAllowed(f"Approve M{earlier[0].definition.sequence_no} first.")
    progress.status, progress.approved_at = P.APPROVED, timezone.now()
    progress.approved_by = project.batch.mentor_assignment.faculty
    progress.save(update_fields=["status", "approved_at", "approved_by"])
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
    """Approve every pending milestone up to and including `target`, in order (T-07). Returns how many."""
    require(actor, "milestone.approve", project)
    rows = milestone_rows(project)
    goal = next(r for r in rows if r.pk == target.pk)
    if goal.is_last:
        raise ActionNotAllowed("The last milestone is approved when the Mentor approves the final submission.")
    todo = [r for r in rows if r.definition.sequence_no <= goal.definition.sequence_no and not r.is_approved]
    now, mentor = timezone.now(), project.batch.mentor_assignment.faculty
    for row in todo:
        row.status, row.approved_at, row.approved_by = P.APPROVED, now, mentor
        row.save(update_fields=["status", "approved_at", "approved_by"])
    if todo:
        first, last = todo[0].definition.sequence_no, todo[-1].definition.sequence_no
        notify(
            members(project),
            "milestone.approved",
            f"M{first} approved" if first == last else f"M{first}–M{last} approved",
            related=project,
            link=url(project, "milestones"),
        )
    return len(todo)


def sibling_projects(user, project):
    """(previous, next) project among the viewer's own Batches (Mentor) or the Section (others) (T-07)."""
    batch = project.batch
    qs = Project.objects.filter(batch__offering__semester=batch.offering.semester_id)
    if batch.mentor_assignment.faculty.user_id == user.pk:
        qs = qs.filter(batch__mentor_assignment__faculty__user=user)
    else:
        qs = qs.filter(batch__offering=batch.offering_id)
    ordered = list(qs.order_by("batch__offering_id", "batch__number").values_list("pk", flat=True))
    i = ordered.index(project.pk)
    return (ordered[i - 1] if i > 0 else None, ordered[i + 1] if i + 1 < len(ordered) else None)


@transaction.atomic
def revoke_milestone(actor, progress):
    """Return an approved milestone to Pending (BR-92); the latest approval is revoked first."""
    project = progress.project
    require(actor, "milestone.approve", project)
    if not progress.is_approved:
        raise ActionNotAllowed("Only an approved milestone can be revoked.")
    later = (
        project.milestones.filter(status=P.APPROVED, definition__sequence_no__gt=progress.definition.sequence_no)
        .order_by("-definition__sequence_no")
        .first()
    )
    if later:
        raise ActionNotAllowed(f"Revoke M{later.definition.sequence_no} first.")
    progress.status, progress.approved_at, progress.approved_by = P.PENDING, None, None
    progress.save(update_fields=["status", "approved_at", "approved_by"])
    record(actor, "milestone.revoke", progress)
    return progress


def save_note(actor, progress, note):
    """Optional completion note from a Batch member (BR-96)."""
    require(actor, "milestone.note", progress.project)
    if progress.is_approved:
        raise ActionNotAllowed("This milestone is already approved.")
    progress.student_note = note.strip()[:2000]
    progress.save(update_fields=["student_note"])


@transaction.atomic
def extend_deadline(actor, definition, new_date, project=None):
    """Head extends a deadline for one project or everyone (BR-97)."""
    require(actor, "milestone.extend", project or definition)
    new_deadline = end_of_day(new_date)
    ext = DeadlineExtension.objects.create(
        definition=definition, project=project, new_deadline=new_deadline, set_by=actor
    )
    rows = MilestoneProgress.objects.filter(definition=definition)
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


def set_trl(actor, project, level):
    """The Mentor may raise, lower or skip TRL levels freely (BR-100, BR-101)."""
    require(actor, "trl.update", project)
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


def propose(actor, project, field, value):
    """A student proposes a change; the approved value stays until the Mentor approves (BR-80..BR-82)."""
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
    project = change.project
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


def _progress_values(data):
    """All four fields are required (BR-107); an empty Issues / blockers is saved as "None"."""
    values = {f: (data.get(f) or "").strip() for f in PROGRESS_FIELDS}
    values["issues_blockers"] = values["issues_blockers"] or "None"
    missing = [label for f, label in zip(PROGRESS_FIELDS, PROGRESS_LABELS, strict=True) if not values[f]]
    if missing:
        raise ActionNotAllowed(f"Fill in {', '.join(missing)}.")
    return values


def add_progress(actor, project, data):
    """A project-hour entry by the Batch's Mentor (BR-106..BR-108, BR-114)."""
    require(actor, "progress.create", project)
    log = ProgressLog.objects.create(
        project=project, mentor=project.batch.mentor_assignment.faculty, **_progress_values(data)
    )
    notify(
        members(project),
        "progress.added",
        "New project-hour entry from your Mentor",
        related=project,
        link=url(project, "progress"),
    )
    return log


def edit_progress(actor, log, data):
    """Edits keep only the latest version (BR-109, BR-110); allowed while the semester runs (BR-06, D-07)."""
    require(actor, "progress.edit", log.project)
    for f, value in _progress_values(data).items():
        setattr(log, f, value)
    log.save()
    return log


def add_comment(actor, log, text):
    require(actor, "progress.comment", log.project)
    text = text.strip()
    if not text:
        raise ActionNotAllowed("Write a comment first.")
    return ProgressComment.objects.create(log=log, author=actor, text=text[:4000])


def edit_comment(actor, comment, text):
    require(actor, "progress.comment_edit", comment)
    text = text.strip()
    if not text:
        raise ActionNotAllowed("A comment cannot be empty. Delete it instead.")
    comment.text = text[:4000]
    comment.save(update_fields=["text", "updated_at"])


def delete_comment(actor, comment):
    require(actor, "progress.comment_edit", comment)
    comment.delete()


# ---------------------------------------------------------- discussion


def post_message(actor, project, text):
    """Posts are permanent; the discussion closes when the project completes (BR-118, BR-120)."""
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
