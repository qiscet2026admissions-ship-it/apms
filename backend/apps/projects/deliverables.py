"""Milestone deliverables: shared drafts, formal versions, mentor review and reuse.

MilestoneProgress stays the Pending or Approved record. Draft, submitted and
changes-requested labels are derived from the rows in deliverable_models.
"""

import datetime
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.validators import URLValidator
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Prefetch, ProtectedError, Q, Subquery
from django.urls import reverse
from django.utils import formats, timezone

from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require
from apps.files import services as files
from apps.files.models import FileRecord
from apps.notifications import reminders
from apps.notifications.services import notify
from apps.projects import links, services
from apps.projects.deliverable_models import (
    ActionReceipt,
    DeliverableConflict,
    DeliverableDraft,
    DeliverableDraftItem,
    DeliverableItemOutcome,
    DeliverableSubmission,
    DeliverableSubmissionItem,
    EvidenceUse,
    MentorReviewDraft,
    MentorReviewDraftItem,
    MilestoneDecision,
    ReviewSession,
    ReviewSessionMark,
)
from apps.projects.models import MilestoneProgress
from apps.projects.policies import is_assigned_mentor, is_member
from apps.years.models import DeliverableRequirement, MilestoneDefinition

P = MilestoneProgress.Status
ACCEPTED = DeliverableItemOutcome.Outcome.ACCEPTED
CORRECTION = DeliverableItemOutcome.Outcome.CORRECTION
RETURNED = MilestoneDecision.Kind.RETURN
REVOKED = MilestoneDecision.Kind.REVOKE
PDF = "application/pdf"
_HTTP = URLValidator(schemes=["http", "https"])


def objective(project):
    """The one line a Mentor should see before opening a document."""
    text = (project.objectives or project.abstract or project.description or "").strip()
    if not text:
        return ""
    return text.splitlines()[0].strip()[:180]


def wait_label(start, now=None):
    now = now or timezone.now()
    seconds = max(0, int((now - start).total_seconds()))
    if seconds < 3600:
        minutes = max(1, seconds // 60)
        return f"{minutes} minute" if minutes == 1 else f"{minutes} minutes"
    hours = seconds // 3600
    if hours < 24:
        return f"{hours} hour" if hours == 1 else f"{hours} hours"
    days = hours // 24
    return f"{days} day" if days == 1 else f"{days} days"


def size_label(num_bytes):
    mb = num_bytes / (1024 * 1024)
    return f"{mb:g} MB"


def _requirements(definition):
    return list(definition.requirements.order_by("sequence_no"))


def _latest_submission(progress):
    return progress.submissions.order_by("-version_no").first()


def _outcome(item):
    return item.outcomes.order_by("-created_at", "-id").first()


def _value(item):
    return (item.file_id, item.url or "", item.note or "")


def _filled(requirement, item):
    if item is None:
        return False
    if requirement.kind == DeliverableRequirement.Kind.FILE:
        return bool(item.file_id)
    if requirement.kind == DeliverableRequirement.Kind.URL:
        return bool(item.url)
    return bool(item.file_id or item.url)


def _limit(requirement, semester):
    return requirement.max_bytes or semester.deliverable_max_bytes


def _formats(requirement):
    return [part.strip().lower().lstrip(".") for part in (requirement.formats or "").split(",") if part.strip()]


def accept_attr(requirement):
    """The file picker's accept list (".pdf,.png") for the extensions _check_file allows."""
    return ",".join(f".{ext}" for ext in _formats(requirement))


def _check_file(requirement, upload, semester):
    limit = _limit(requirement, semester)
    if getattr(upload, "size", 0) > limit:
        raise ActionNotAllowed(f"{requirement.name} must be {size_label(limit)} or smaller.")
    if requirement.formats:
        allowed = {part.strip().lower().lstrip(".") for part in requirement.formats.split(",") if part.strip()}
        ext = Path(upload.name).suffix.lower().lstrip(".")
        if ext not in allowed:
            raise ActionNotAllowed(f"{requirement.name} accepts {requirement.formats}.")


def _fits(requirement, record, semester):
    """Whether a stored file passes the checks of an upload."""
    formats, ext = _formats(requirement), Path(record.original_file_name).suffix.lower().lstrip(".")
    return (not formats or ext in formats) and record.file_size_bytes <= _limit(requirement, semester)


def _check_stored(requirement, item, semester):
    """The checklist may have changed since this file or link was saved."""
    if item.file_id and requirement.kind == DeliverableRequirement.Kind.URL and not item.url:
        raise ActionNotAllowed(f"{requirement.name} needs a link.")
    if item.url and requirement.kind == DeliverableRequirement.Kind.FILE and not item.file_id:
        raise ActionNotAllowed(f"{requirement.name} needs a file.")
    record = item.file
    if record is not None and requirement.kind != DeliverableRequirement.Kind.URL:
        limit = _limit(requirement, semester)
        if (record.file_size_bytes or 0) > limit:
            raise ActionNotAllowed(f"{requirement.name} must be {size_label(limit)} or smaller.")
        if requirement.formats:
            allowed = {part.strip().lower().lstrip(".") for part in requirement.formats.split(",") if part.strip()}
            ext = Path(record.original_file_name).suffix.lower().lstrip(".")
            if ext not in allowed:
                raise ActionNotAllowed(f"{requirement.name} accepts {requirement.formats}.")
    if item.url and requirement.kind != DeliverableRequirement.Kind.FILE:
        _check_url(requirement, item.url)


def _check_url(requirement, url):
    if requirement.kind == DeliverableRequirement.Kind.FILE:
        raise ActionNotAllowed(f"{requirement.name} needs a file.")
    try:
        _HTTP(url)
    except Exception as exc:
        raise ActionNotAllowed("Enter a link that starts with http:// or https://.") from exc


def _heads():
    return list(get_user_model().objects.filter(roles__code=roles.HEAD, is_active=True))


def _decision_for(submission, kind):
    return MilestoneDecision.objects.filter(submission=submission, kind=kind).order_by("-id").first()


def is_awaiting(submission):
    """A formal version still waiting for the Mentor, ignoring student correction time."""
    progress = submission.progress
    if progress.status != P.PENDING or progress.submissions_suspended:
        return False
    latest = _latest_submission(progress)
    if latest is None or latest.pk != submission.pk:
        return False
    return not submission.decisions.filter(kind__in=[RETURNED, REVOKED]).exists()


def restart_qualifies(progress, now):
    """Timely first evidence qualifies even when the Mentor approves after the deadline.

    Milestones without a checklist keep the approval-time rule.
    """
    if not progress.definition.requirements.exists():
        return progress.effective_deadline >= now
    first = progress.submissions.filter(is_first_complete=True).order_by("version_no").first()
    if first is not None:
        return first.on_time
    return progress.effective_deadline >= now


def evidence_blocker(progress):
    """None when this milestone may be approved. An exception is a separate decision."""
    requirements = _requirements(progress.definition)
    if not requirements:
        return None
    label = f"M{progress.definition.sequence_no}"
    if progress.submissions_suspended:
        return f"{label} is paused until the earlier milestone is approved again."
    mandatory = [item for item in requirements if item.required]
    latest = _latest_submission(progress)
    if latest is None or not is_awaiting(latest):
        if not mandatory:
            return None
        return f"{label} needs an accepted {mandatory[0].name}."
    items = {item.requirement_id: item for item in latest.items.all()}
    for requirement in mandatory:
        item = items.get(requirement.pk)
        if item is None or not _filled(requirement, item):
            return f"{label} needs an accepted {requirement.name}."
        outcome = _outcome(item)
        if outcome is None or outcome.outcome != ACCEPTED:
            return f"{label} needs an accepted {requirement.name}."
    for item in latest.items.all():
        outcome = _outcome(item)
        if outcome is None or outcome.outcome != ACCEPTED:
            return f"{label} needs an accepted {item.name}."
    return None


def completion_blockers(project):
    """Milestones with mandatory evidence that are not approved, including exceptions."""
    services.ensure_progress(project)
    rows = list(
        project.milestones.filter(definition__active=True)
        .select_related("definition")
        .order_by("definition__sequence_no")
    )
    names = {}
    requirements = DeliverableRequirement.objects.filter(
        definition_id__in=[row.definition_id for row in rows], required=True
    ).order_by("sequence_no")
    for requirement in requirements:
        names.setdefault(requirement.definition_id, []).append(requirement.name)
    blocked = []
    for row in rows:
        required_names = names.get(row.definition_id, [])
        if row.is_approved or not required_names:
            continue
        detail = ", ".join(required_names)
        blocked.append(f"M{row.definition.sequence_no} {row.definition.name}: {detail}")
    return blocked


def locked_definition_ids(definition_ids):
    submitted = set(
        DeliverableSubmission.objects.filter(progress__definition_id__in=definition_ids).values_list(
            "progress__definition_id", flat=True
        )
    )
    locked = set(
        MilestoneDefinition.objects.filter(pk__in=definition_ids, requirements_locked_at__isnull=False).values_list(
            "pk", flat=True
        )
    )
    return submitted | locked


def draft_file_ids(definition):
    item_files = DeliverableDraftItem.objects.filter(draft__progress__definition=definition).exclude(file=None)
    conflict_files = DeliverableConflict.objects.filter(item__draft__progress__definition=definition).exclude(file=None)
    return list(item_files.values_list("file_id", flat=True)) + list(conflict_files.values_list("file_id", flat=True))


def discard_files(file_ids):
    for stored in FileRecord.objects.filter(pk__in=file_ids):
        try:
            files.discard(stored)
        except ProtectedError:
            pass


def assert_no_submissions(definition):
    if DeliverableSubmission.objects.filter(progress__definition=definition).exists():
        raise ActionNotAllowed(f"M{definition.sequence_no} has deliverable submissions and cannot be removed.")


# ----------------------------------------------------------------- student work


def _draft_map(progress):
    try:
        draft = progress.draft
    except DeliverableDraft.DoesNotExist:
        draft = None
    if draft is None:
        return None, {}
    items = {item.requirement_id: item for item in draft.items.select_related("contributor", "file", "carried_item")}
    return draft, items


def _returned(latest):
    return latest is not None and latest.decisions.filter(kind=RETURNED).exists()


def _corrections_saved(latest, draft_items):
    flagged = []
    for item in latest.items.all():
        outcome = _outcome(item)
        if outcome is not None and outcome.outcome == CORRECTION:
            flagged.append(item)
    if not flagged:
        return False
    for item in flagged:
        draft_item = draft_items.get(item.requirement_id)
        if draft_item is None or draft_item.carried_item_id or not (draft_item.file_id or draft_item.url):
            return False
    return True


def work_state(progress):
    if progress.is_approved:
        return "approved"
    requirements = _requirements(progress.definition)
    if not requirements:
        return "direct"
    if progress.submissions_suspended:
        return "suspended"
    latest = _latest_submission(progress)
    _, draft_items = _draft_map(progress)
    if latest is not None and is_awaiting(latest):
        return "submitted"
    if latest is not None and _returned(latest):
        return "resubmit" if _corrections_saved(latest, draft_items) else "changes"
    if latest is not None and latest.decisions.filter(kind=REVOKED).exists():
        ready = all(_filled(req, draft_items.get(req.pk)) for req in requirements if req.required)
        return "resubmit" if ready else "changes"
    if all(_filled(req, draft_items.get(req.pk)) for req in requirements if req.required):
        return "ready"
    return "missing"


def primary_action(progress):
    """The one button label for the milestone's current evidence state."""
    state = work_state(progress)
    return (*_primary(progress, state), state)


def student_hint(progress):
    """One line for the student dashboard when the current milestone still needs the Batch."""
    if progress is None or not progress.pk:
        return ""
    if not progress.definition.requirements.filter(required=True).exists():
        return ""
    state = work_state(progress)
    number = progress.definition.sequence_no
    if state == "changes":
        return f"M{number} needs a correction."
    if state == "missing":
        return f"M{number} still needs required deliverables."
    if state in ("ready", "resubmit"):
        return f"M{number} is ready to submit."
    return ""


def _primary(progress, state):
    requirements = _requirements(progress.definition)
    if state == "missing":
        missing = next(
            (req for req in requirements if req.required and not _filled(req, _draft_map(progress)[1].get(req.pk))),
            None,
        )
        if missing is None:
            return "Upload", "upload"
        if missing.kind == DeliverableRequirement.Kind.URL:
            return "Add link", "link"
        return "Upload", "upload"
    if state == "ready":
        return "Submit for Approval", "submit"
    if state == "submitted":
        return "View Submission", "view"
    if state == "changes":
        return "Fix & Resubmit", "fix"
    if state == "resubmit":
        return "Resubmit for Approval", "resubmit"
    if state == "approved":
        return "Go to Next Milestone", "next"
    return "", ""


def _timeliness(progress):
    first = progress.submissions.filter(is_first_complete=True).order_by("version_no").first()
    if first is None:
        return ""
    return "On time" if first.on_time else "Late"


def short_day(moment):
    """A short date: "20 Dec", with the year only when it is not this year."""
    if isinstance(moment, datetime.datetime):
        moment = timezone.localtime(moment)
    return formats.date_format(moment, "j M" if moment.year == timezone.localdate().year else "j M Y")


# The progress strip: one state per milestone, always with words (Approved, Awaiting approval …) and an icon shape,
# so colour is never the only signal.
STEPS = {
    "approved": ("Approved", "ti-check"),
    "waiting": ("Awaiting approval", "ti-hourglass-high"),
    "correction": ("Correction required", "ti-exclamation-mark"),
    "paused": ("Paused", "ti-player-pause"),
    "overdue": ("Overdue", "ti-exclamation-mark"),
    "current": ("Current", ""),
    "behind": ("Behind", "ti-clock"),
    "upcoming": ("Not started", ""),
}


def _step(row):
    if row.is_approved:
        return "approved"
    if row.evidence_state == "submitted":
        return "waiting"
    if row.evidence_state == "changes":
        return "correction"
    if row.evidence_state == "suspended":
        return "paused"
    if row.display == "Overdue":
        return "overdue"
    if row.is_current:
        return "current"
    return "behind" if row.display == "Behind" else "upcoming"


def annotate_rows(rows):
    """Evidence state, strip state and due date for each milestone. Display labels such as Overdue stay as they are."""
    counts = {}
    for definition_id in DeliverableRequirement.objects.filter(
        definition__progress__in=[row.pk for row in rows]
    ).values_list("definition_id", flat=True):
        counts[definition_id] = counts.get(definition_id, 0) + 1
    for row in rows:
        row.deliverable_count = counts.get(row.definition_id, 0)
        row.evidence_state = work_state(row) if row.deliverable_count else ""
        row.step = _step(row)
        row.step_label, row.step_icon = STEPS[row.step]
        row.due_label = short_day(row.effective_deadline)
        origin = row.project.milestone_clock_origin
        row.due_note = (
            "extended" if row.is_extended else f"restarted from {short_day(origin)}" if row.clock_restarted else ""
        )


def choose_progress(rows, requested=None):
    """The milestone a visit opens: the one asked for, else the current one, else the last (all approved)."""
    chosen = next((row for row in rows if row.pk == requested), None) if requested else None
    return chosen or next((row for row in rows if row.is_current), rows[-1] if rows else None)


def approvable_now(row):
    """One click approves it: the current milestone, with no evidence still to check."""
    return row.is_current and not row.is_approved and not row.submissions_suspended and evidence_blocker(row) is None


def _count(number, noun):
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def status_line(row, panel=None, *, member=False, current=None):
    """The one line under the milestone's name: where it stands and, for the Batch, what is left to do.

    Returns (tone, word, detail). Only the Batch sees its unsubmitted draft; everyone else reads
    "Not submitted yet" until a version is sent.
    """
    state = panel["state"] if panel is not None else row.evidence_state or ("approved" if row.is_approved else "direct")
    overdue = row.display == "Overdue"
    if row.is_approved:
        decision = row.milestone_decisions.order_by("-id").first()
        exception = decision is not None and decision.kind == MilestoneDecision.Kind.EXCEPTION
        word = f"Approved{' with an exception' if exception else ''} on {short_day(row.approved_at)}"
        details = ["late" if row.approved_late else "", decision.reason if exception else ""]
        return "ok", word, " · ".join(part for part in details if part)
    if state == "suspended" or row.submissions_suspended:
        return "quiet", "Paused until the earlier milestone is approved again", ""
    if not row.is_current:
        word = "Behind" if row.display == "Behind" else "Not started"
        detail = f"opens after M{current.definition.sequence_no} is approved" if current is not None else ""
        return "bad" if row.display == "Behind" else "quiet", word, detail
    if state == "direct":
        detail = "no deliverables, your Mentor approves it directly" if member else "no deliverables to check"
        return ("bad", "Overdue", detail) if overdue else ("quiet", detail[:1].upper() + detail[1:], "")
    latest = panel["version"] if panel is not None else _latest_submission(row)
    decision = latest.decisions.last() if latest is not None else None
    if state == "submitted":
        ago = f"{wait_label(latest.submitted_at)} ago"
        timeliness = _timeliness(row)
        if member:
            return "wait", "Awaiting Mentor", " · ".join(part for part in (f"submitted {ago}", timeliness) if part)
        return "wait", f"{'Resubmitted' if latest.version_no > 1 else 'Submitted'} {ago}", timeliness
    if decision is not None and decision.kind == REVOKED and state in ("changes", "resubmit"):
        tone = "role" if member and state == "resubmit" else "bad"
        return tone, f"Approval revoked on {short_day(decision.created_at)}", decision.reason
    if state in ("changes", "resubmit") and not member:
        return "bad", f"Returned for corrections{f' on {short_day(decision.created_at)}' if decision else ''}", ""
    if state == "changes":
        left = sum(1 for entry in panel["items"] if entry["status"] == "correction")
        return "bad", "Correction required", f"{_count(left, 'item')} to replace, then resubmit"
    if state == "resubmit":
        return "role", "Corrections saved", "resubmit for approval"
    if not member:
        return ("bad", "Overdue", "not submitted yet") if overdue else ("quiet", "Not submitted yet", "")
    total = panel["required_total"]
    progress = f"{panel['ready']} of {_count(total, 'required item')} ready" if total else "Nothing is required"
    return ("bad", "Overdue", progress) if overdue else ("role", "", progress)


def _item_status(state, requirement, outcome, drafted, replaced, submitted):
    """One word for an item's row: what the viewer should read before the file name."""
    if outcome == ACCEPTED:
        return "accepted"
    if outcome == CORRECTION:
        return "fixed" if replaced else "correction"
    if state in ("submitted", "approved") and submitted is not None:
        return "submitted"
    if drafted:
        return "saved"
    if state in ("submitted", "approved"):
        return "omitted"
    return "missing" if requirement.required else "optional"


def student_panel(progress, *, for_member=True, may_edit=False):
    """The open milestone: its checklist in order, whose turn it is and the one action.

    A page view never rewrites the draft. The assigned Mentor sees submitted evidence only.
    """
    from . import workspace_files

    requirements = _requirements(progress.definition)
    draft, draft_items = _draft_map(progress) if for_member else (None, {})
    stale = (
        for_member
        and draft is not None
        and draft.configuration_revision != progress.definition.configuration_revision
    )
    latest = _latest_submission(progress)
    decisions = list(latest.decisions.all()) if latest is not None else []
    revoked = any(decision.kind == REVOKED for decision in decisions)
    state = work_state(progress)
    label, action = _primary(progress, state)
    current = _is_current(progress)
    suspended = progress.submissions_suspended
    # The Batch edits only the current milestone, and not while a version waits or after approval.
    editable = may_edit and for_member and current and state in ("missing", "ready", "changes", "resubmit")
    shared, semester = list(workspace_files.of(progress.project)) if editable else [], progress.project.semester
    items = []
    for requirement in requirements:
        draft_item = draft_items.get(requirement.pk)
        submitted = None
        feedback = ""
        outcome = ""
        if latest is not None:
            submitted = next((item for item in latest.items.all() if item.requirement_id == requirement.pk), None)
            found = _outcome(submitted) if submitted is not None else None
            if found is not None and not revoked:
                outcome = found.outcome
                feedback = found.feedback
        drafted = draft_item is not None and bool(draft_item.file_id or draft_item.url)
        status = _item_status(
            state, requirement, outcome, drafted, drafted and draft_item.carried_item_id is None, submitted
        )
        evidence = draft_item if drafted else submitted
        takes_file = editable and outcome != ACCEPTED and requirement.kind != DeliverableRequirement.Kind.URL
        items.append(
            {
                "requirement": requirement,
                "draft": draft_item,
                "submitted": submitted,
                "evidence": evidence,
                "note": (evidence.note if evidence is not None else "") or (draft_item.note if draft_item else ""),
                "status": status,
                "outcome": outcome,
                "editable": editable and outcome != ACCEPTED,  # accepted items carry into the next version
                "from_workspace": [row for row in shared if takes_file and _fits(requirement, row.file, semester)],
                "feedback": feedback,
                "conflicts": list(draft_item.conflicts.select_related("contributor", "file")) if draft_item else [],
                "limit": size_label(_limit(requirement, progress.project.semester)),
                "accept": accept_attr(requirement),
                "formats": ", ".join(ext.upper() for ext in _formats(requirement)),
            }
        )
    history = list(
        progress.submissions.order_by("-version_no").select_related("submitted_by").prefetch_related("decisions")
    )
    for version in history:
        last = list(version.decisions.all())[-1:]
        last = last[0] if last else None
        version.decision_label = last.get_kind_display() if last else ("Awaiting Mentor" if is_awaiting(version) else "")
        version.decision_tone = {"APPROVE": "ok", "EXCEPTION": "ok", "RETURN": "bad"}.get(
            last.kind if last else "", "wait" if version.decision_label else "quiet"
        )
    required = [entry for entry in items if entry["requirement"].required]
    return {
        "progress": progress,
        "state": state,
        "primary_label": label,
        "primary_action": action,
        "from_workspace": any(entry["from_workspace"] for entry in items),
        "version": latest,
        "decision": decisions[-1] if decisions else None,
        "items": items,
        "required_total": len(required),
        "ready": sum(1 for entry in required if entry["status"] in ("accepted", "fixed", "saved", "submitted")),
        "for_member": for_member,
        "history": history,
        "guidance": progress.mentor_guidance,
        "editable": editable,
        # The exception route is for a checklist that cannot be completed; a milestone without one is approved directly.
        "can_exception": bool(requirements) and current and not progress.is_approved and not suspended,
        "changed_notice": stale,
        "draft_revision": draft.revision if draft is not None else 0,
    }


def _reconcile(draft, definition):
    """Keep drafts when the checklist changes, and clear values the new type cannot hold."""
    requirements = {req.pk: req for req in _requirements(definition)}
    for item in list(draft.items.all()):
        requirement = requirements.get(item.requirement_id)
        if requirement is None:
            _drop(item.file)
            item.delete()
            continue
        if requirement.kind == DeliverableRequirement.Kind.FILE and item.url and not item.file_id:
            item.url = ""
            item.save(update_fields=["url"])
        elif requirement.kind == DeliverableRequirement.Kind.URL and item.file_id and not item.url:
            _drop(item.file)
            item.file = None
            item.save(update_fields=["file"])
    if draft.configuration_revision != definition.configuration_revision:
        draft.configuration_revision = definition.configuration_revision
        draft.save(update_fields=["configuration_revision"])
    return draft


def _drop(record):
    """Forget a file record now, and delete its bytes only after the transaction commits.

    A rollback restores the database row. The bytes must still be there.
    """
    if record is None:
        return
    from django.conf import settings

    root = Path(settings.PROTECTED_FILE_ROOT).resolve()
    path = (root / record.storage_path).resolve()
    if root not in path.parents:
        raise ValueError("File path escapes the protected root.")
    pk = record.pk
    try:
        record.delete()
    except ProtectedError:
        return

    def unlink():
        if FileRecord.objects.filter(pk=pk).exists():
            return
        path.unlink(missing_ok=True)

    transaction.on_commit(unlink)


def _lock_progress(progress):
    project = services.lock_milestone_project(progress.project)
    try:
        locked = project.milestones.select_related("definition").get(pk=progress.pk)
    except MilestoneProgress.DoesNotExist:
        raise ActionNotAllowed("This milestone is no longer active. Reload the page and try again.") from None
    locked.project = project
    return locked


def _is_current(progress):
    """The first pending milestone. Annotated rows keep the flag set by the milestone list."""
    marked = getattr(progress, "is_current", None)
    if marked is not None:
        return marked
    if progress.is_approved:
        return False
    earlier = MilestoneProgress.objects.filter(
        project_id=progress.project_id,
        definition__active=True,
        status=P.PENDING,
        definition__sequence_no__lt=progress.definition.sequence_no,
    )
    return not earlier.exists()


def _student_may_edit(actor, progress):
    require(actor, "milestone.note", progress.project)
    if progress.is_approved:
        raise ActionNotAllowed("This milestone is already approved.")
    if not _is_current(progress):
        raise ActionNotAllowed("Only the current milestone accepts work.")
    if progress.submissions_suspended:
        raise ActionNotAllowed(
            f"M{progress.definition.sequence_no} is paused until the earlier milestone is approved again."
        )
    latest = _latest_submission(progress)
    if latest is not None and is_awaiting(latest):
        raise ActionNotAllowed("This version is with your Mentor. Wait for a decision before changing it.")
    if not progress.definition.requirements.exists():
        raise ActionNotAllowed("This milestone has no deliverables to upload.")


def _ensure_draft(progress):
    draft, created = DeliverableDraft.objects.get_or_create(
        progress=progress, defaults={"configuration_revision": progress.definition.configuration_revision}
    )
    if not created and draft.configuration_revision != progress.definition.configuration_revision:
        _reconcile(draft, progress.definition)
    return draft


@transaction.atomic
def save_item(actor, progress, requirement_id, *, note=None, url=None, upload=None, revision=None, request_key=""):
    """Autosave one item. A second edit of the same revision is kept beside the first."""
    progress = _lock_progress(progress)
    _student_may_edit(actor, progress)
    request_key = (request_key or "")[:64]
    if request_key:
        receipt = ActionReceipt.objects.filter(actor=actor, request_key=request_key).select_related("item").first()
        if receipt is not None:
            return {"ok": True, "saved": True, "revision": receipt.item.revision, "repeat": True}
    requirement = progress.definition.requirements.filter(pk=requirement_id).first()
    if requirement is None:
        raise ActionNotAllowed("This item is no longer on the checklist. Reload the page.")
    draft = _ensure_draft(progress)
    item, _ = DeliverableDraftItem.objects.get_or_create(draft=draft, requirement=requirement)
    item = DeliverableDraftItem.objects.select_for_update().get(pk=item.pk)
    if revision is not None and int(revision) != item.revision:
        stored = None
        if upload is not None:
            _check_file(requirement, upload, progress.project.semester)
            stored = files.store(upload, actor, "milestone-files")
        if url:
            _check_url(requirement, url)
        DeliverableConflict.objects.create(
            item=item,
            contributor=actor,
            note=(note or "")[:2000],
            file=stored,
            url=url or "",
        )
        return {"ok": True, "conflict": True, "revision": item.revision}
    previous = item.file
    if upload is not None:
        _check_file(requirement, upload, progress.project.semester)
        item.file = files.store(upload, actor, "milestone-files")
        item.url = ""
        item.carried_item = None
    elif url is not None:
        _check_url(requirement, url)
        item.url = url
        item.file = None
        item.carried_item = None
    if note is not None:
        item.note = note.strip()[:2000]
    now = timezone.now()
    item.contributor = actor
    item.contributed_at = now
    item.revision += 1
    item.save()
    draft.revision += 1
    draft.save(update_fields=["revision"])
    if upload is not None and previous is not None and previous.pk != item.file_id:
        _drop(previous)
    if url is not None and previous is not None:
        _drop(previous)
    if request_key:
        ActionReceipt.objects.create(actor=actor, request_key=request_key, item=item)
    return {
        "ok": True,
        "saved": True,
        "revision": item.revision,
        "draft_revision": draft.revision,
        "state": work_state(progress),
    }


@transaction.atomic
def resolve_conflict(actor, progress, conflict_id, keep):
    """Keep either the current value or the competing edit, and leave the other unused."""
    progress = _lock_progress(progress)
    _student_may_edit(actor, progress)
    conflict = get_conflict(progress, conflict_id)
    item = DeliverableDraftItem.objects.select_for_update().get(pk=conflict.item_id)
    dropped = None
    if keep == "other":
        dropped = item.file
        item.file = conflict.file
        item.url = conflict.url
        item.note = conflict.note
        item.contributor = conflict.contributor
        item.contributed_at = conflict.contributed_at
        item.carried_item = None
        item.revision += 1
        item.save()
        conflict.file = None
        conflict.save(update_fields=["file"])
    else:
        dropped = conflict.file
        conflict.file = None
        conflict.save(update_fields=["file"])
    conflict.delete()
    _drop(dropped)
    return {"ok": True, "saved": True, "revision": item.revision}


def get_conflict(progress, conflict_id):
    conflict = (
        DeliverableConflict.objects.filter(pk=conflict_id, item__draft__progress=progress)
        .select_related("item")
        .first()
    )
    if conflict is None:
        raise ActionNotAllowed("That edit is no longer waiting. Reload the page.")
    return conflict


def _ready_items(progress):
    draft = _ensure_draft(progress)
    if draft.items.filter(conflicts__isnull=False).exists():
        raise ActionNotAllowed("Choose which edit to keep before submitting.")
    requirements = _requirements(progress.definition)
    items = {item.requirement_id: item for item in draft.items.select_related("file", "contributor", "carried_item")}
    missing = [req.name for req in requirements if req.required and not _filled(req, items.get(req.pk))]
    if missing:
        raise ActionNotAllowed("Add these first: " + ", ".join(missing) + ".")
    semester = progress.project.semester
    for requirement in requirements:
        item = items.get(requirement.pk)
        if item is not None and _filled(requirement, item):
            _check_stored(requirement, item, semester)
    return requirements, items


@transaction.atomic
def submit_version(actor, progress, *, request_key="", expected_revision=None):
    """Freeze the next version. A repeated request returns the version already stored."""
    progress = _lock_progress(progress)
    require(actor, "milestone.note", progress.project)
    request_key = (request_key or "")[:64]
    if request_key:
        existing = progress.submissions.filter(request_key=request_key).first()
        if existing is not None:
            return existing
    _student_may_edit(actor, progress)
    definition = MilestoneDefinition.objects.select_for_update().get(pk=progress.definition_id)
    progress.definition = definition
    try:
        draft = DeliverableDraft.objects.select_for_update().get(progress=progress)
    except DeliverableDraft.DoesNotExist:
        raise ActionNotAllowed("Save the required items before submitting.") from None
    if expected_revision is not None and int(expected_revision) != draft.revision:
        raise ActionNotAllowed("A teammate updated this draft. Review it before submitting.")
    requirements, items = _ready_items(progress)
    now = timezone.now()
    previous = _latest_submission(progress)
    version_no = (previous.version_no + 1) if previous is not None else 1
    is_first = not progress.submissions.filter(is_first_complete=True).exists()
    try:
        submission = DeliverableSubmission.objects.create(
            progress=progress,
            version_no=version_no,
            submitted_by=actor,
            submitted_at=now,
            effective_deadline=progress.effective_deadline,
            on_time=now <= progress.effective_deadline,
            is_first_complete=is_first,
            configuration_revision=definition.configuration_revision,
            snapshot=[
                {
                    "id": req.pk,
                    "name": req.name,
                    "instructions": req.instructions,
                    "kind": req.kind,
                    "formats": req.formats,
                    "max_bytes": req.max_bytes,
                    "required": req.required,
                    "sequence_no": req.sequence_no,
                    "template_id": req.template_id,
                }
                for req in requirements
            ],
            request_key=request_key,
        )
    except IntegrityError:
        return progress.submissions.get(request_key=request_key)
    for requirement in requirements:
        draft_item = items.get(requirement.pk)
        if draft_item is None or not _filled(requirement, draft_item):
            continue
        source = draft_item.carried_item
        carried = source is not None and _value(source) == (draft_item.file_id, draft_item.url, draft_item.note)
        created = DeliverableSubmissionItem.objects.create(
            submission=submission,
            requirement=requirement,
            name=requirement.name,
            instructions=requirement.instructions,
            kind=requirement.kind,
            required=requirement.required,
            sequence_no=requirement.sequence_no,
            contributor=draft_item.contributor,
            contributed_at=draft_item.contributed_at,
            note=draft_item.note,
            file=draft_item.file,
            url=draft_item.url,
        )
        if carried:
            outcome = _outcome(source)
            if outcome is not None and outcome.outcome == ACCEPTED:
                DeliverableItemOutcome.objects.create(
                    item=created, outcome=ACCEPTED, feedback=outcome.feedback, actor_id=outcome.actor_id
                )
    if definition.requirements_locked_at is None:
        definition.requirements_locked_at = now
        definition.save(update_fields=["requirements_locked_at"])
    record(
        actor,
        "deliverable.submit",
        submission,
        new={"version": version_no, "on_time": submission.on_time},
    )
    notify(
        [services.mentor_user(progress.project)],
        "deliverable.submitted",
        f"Batch {progress.project.batch.number} submitted M{definition.sequence_no} V{version_no}",
        related=progress.project,
        link=reverse("projects:review", args=[submission.pk]),
    )
    services.tell_followers(
        actor,
        progress.project,
        "submissions",
        f"M{definition.sequence_no} submitted",
        "milestones",
        told=[services.mentor_user(progress.project)],
    )
    return submission


# ------------------------------------------------------------------- decisions


def after_approval(actor, progress, reason, request_key):
    latest = _latest_submission(progress)
    kind = MilestoneDecision.Kind.EXCEPTION if reason else MilestoneDecision.Kind.APPROVE
    missing = []
    if reason:
        requirements = _requirements(progress.definition)
        items = {}
        if latest is not None:
            items = {item.requirement_id: item for item in latest.items.all()}
        missing = [req.name for req in requirements if req.required and not _filled(req, items.get(req.pk))]
    if request_key and MilestoneDecision.objects.filter(progress=progress, request_key=request_key).exists():
        return
    MilestoneDecision.objects.create(
        progress=progress,
        submission=latest,
        kind=kind,
        actor=actor,
        reason=reason,
        missing=missing,
        request_key=request_key or "",
    )
    _resume_later(progress)
    if reason:
        notify(
            _heads(),
            "deliverable.exception",
            f"Batch {progress.project.batch.number} M{progress.definition.sequence_no} approved with an exception",
            reason,
            related=progress.project,
            link=services.url(progress.project, "milestones"),
        )


def after_revoke(actor, progress, reason):
    latest = _latest_submission(progress)
    MilestoneDecision.objects.create(progress=progress, submission=latest, kind=REVOKED, actor=actor, reason=reason)
    _suspend_later(progress)
    if latest is not None:
        _open_draft_from(latest, carry_all=True)


def _suspend_later(progress):
    now = timezone.now()
    later = progress.project.milestones.filter(
        definition__sequence_no__gt=progress.definition.sequence_no, status=P.PENDING, submissions_suspended=False
    )
    later.update(submissions_suspended=True, suspended_at=now)


def _resume_later(progress):
    """Reopen the next pending milestone. Anything after a still-pending milestone stays paused."""
    now = timezone.now()
    later = progress.project.milestones.filter(
        definition__sequence_no__gt=progress.definition.sequence_no
    ).order_by("definition__sequence_no")
    for row in later:
        if row.submissions_suspended:
            if row.suspended_at is not None:
                paused = int((now - row.suspended_at).total_seconds())
                row.submissions.filter(decisions__isnull=True).update(paused_seconds=models_paused(paused))
            row.submissions_suspended = False
            row.suspended_at = None
            row.save(update_fields=["submissions_suspended", "suspended_at"])
        if not row.is_approved:
            break


def models_paused(extra):
    """Add paused seconds without dropping time already recorded."""
    from django.db.models import F

    return F("paused_seconds") + max(0, extra)


def _open_draft_from(submission, *, carry_all):
    progress = submission.progress
    draft, _ = DeliverableDraft.objects.get_or_create(
        progress=progress, defaults={"configuration_revision": progress.definition.configuration_revision}
    )
    held = list(
        DeliverableConflict.objects.filter(item__draft=draft).exclude(file=None).values_list("file_id", flat=True)
    )
    for item in list(draft.items.all()):
        item.delete()
    for stored in FileRecord.objects.filter(pk__in=held):
        _drop(stored)
    for source in submission.items.select_related("file", "contributor"):
        outcome = _outcome(source)
        accepted = carry_all or (outcome is not None and outcome.outcome == ACCEPTED)
        DeliverableDraftItem.objects.create(
            draft=draft,
            requirement_id=source.requirement_id,
            contributor=source.contributor if accepted else None,
            contributed_at=source.contributed_at if accepted else None,
            note=source.note if accepted else "",
            file=source.file if accepted else None,
            url=source.url if accepted else "",
            carried_item=source if accepted else None,
        )
    draft.revision += 1
    draft.configuration_revision = progress.definition.configuration_revision
    draft.save(update_fields=["revision", "configuration_revision"])


def _assigned_mentor(actor, project):
    """Private notes and the inbox follow the assignment, including when Admin opens the screen."""
    if not is_assigned_mentor(actor, project):
        raise ActionNotAllowed("Only the Batch's Mentor can review these deliverables.")


@transaction.atomic
def save_guidance(actor, progress, text):
    progress = _lock_progress(progress)
    require(actor, "milestone.approve", progress.project)
    _assigned_mentor(actor, progress.project)
    progress.mentor_guidance = text.strip()[:4000]
    progress.save(update_fields=["mentor_guidance"])
    return progress


@transaction.atomic
def save_private(actor, submission, requirement_id, outcome, feedback, *, request_key=""):
    project = services.lock_milestone_project(submission.progress.project)
    require(actor, "milestone.approve", project)
    _assigned_mentor(actor, project)
    if not is_awaiting(submission):
        raise ActionNotAllowed("This version is no longer waiting for review.")
    request_key = (request_key or "")[:64]
    draft, _ = MentorReviewDraft.objects.get_or_create(submission=submission, mentor=actor)
    if requirement_id:
        requirement = submission.progress.definition.requirements.filter(pk=requirement_id).first()
        if requirement is None:
            raise ActionNotAllowed("This item is not on the submission.")
        row, _ = MentorReviewDraftItem.objects.get_or_create(draft=draft, requirement=requirement)
        if outcome:
            row.outcome = outcome
        if feedback is not None:
            row.feedback = feedback.strip()[:4000]
        row.save()
        draft.current_requirement = requirement
        draft.save(update_fields=["current_requirement"])
    return {"ok": True, "saved": True}


def _commit_outcomes(actor, submission, posted):
    """Keep carried decisions and overlay the Mentor's explicit marks."""
    merged = {}
    for item in submission.items.all():
        existing = _outcome(item)
        if existing is not None:
            merged[item.requirement_id] = {"outcome": existing.outcome, "feedback": existing.feedback}
    for key, value in {**_private_outcomes(actor, submission), **(posted or {})}.items():
        merged[int(key)] = value
    for item in submission.items.all():
        posted_row = merged.get(item.requirement_id) or {}
        choice = posted_row.get("outcome") or ""
        feedback = (posted_row.get("feedback") or "").strip()
        if choice not in (ACCEPTED, CORRECTION):
            raise ActionNotAllowed(f"Mark {item.name} as accepted or needing a correction.")
        if choice == CORRECTION and not feedback:
            raise ActionNotAllowed(f"Tell the Batch what to change in {item.name}.")
        DeliverableItemOutcome.objects.create(item=item, outcome=choice, feedback=feedback, actor=actor)


def _private_outcomes(actor, submission):
    draft = MentorReviewDraft.objects.filter(submission=submission, mentor=actor).first()
    if draft is None:
        return {}
    marked = {}
    for row in draft.items.all():
        if row.outcome or row.feedback:
            marked[row.requirement_id] = {"outcome": row.outcome, "feedback": row.feedback}
    return marked


@transaction.atomic
def decide(actor, submission, action, *, outcomes=None, reason="", request_key=""):
    """Approve, return or skip the exact version on screen. A repeat does not notify twice."""
    progress = _lock_progress(submission.progress)
    submission.progress = progress
    require(actor, "milestone.approve", progress.project)
    _assigned_mentor(actor, progress.project)
    request_key = (request_key or "")[:64]
    if request_key:
        existing = MilestoneDecision.objects.filter(progress=progress, request_key=request_key).first()
        if existing is not None:
            return existing
    if action == "skip":
        if not is_awaiting(submission):
            raise ActionNotAllowed("This version is no longer waiting for review.")
        _mark_session(actor, progress.project.semester, submission, ReviewSessionMark.State.SKIPPED)
        return None
    if not is_awaiting(submission):
        raise ActionNotAllowed("This version is no longer waiting for review.")
    if action == "return":
        _commit_outcomes(actor, submission, outcomes)
        if not submission.items.filter(outcomes__outcome=CORRECTION).exists():
            raise ActionNotAllowed("Mark at least one item as needing a correction.")
        decision = MilestoneDecision.objects.create(
            progress=progress, submission=submission, kind=RETURNED, actor=actor, reason=reason, request_key=request_key
        )
        _open_draft_from(submission, carry_all=False)
        _mark_session(actor, progress.project.semester, submission, ReviewSessionMark.State.RETURNED)
        notify(
            services.members(progress.project),
            "deliverable.returned",
            f"M{progress.definition.sequence_no} needs changes",
            related=progress.project,
            link=services.url(progress.project, "milestones"),
        )
        return decision
    if action == "approve":
        _commit_outcomes(actor, submission, outcomes)
        for item in submission.items.all():
            if _outcome(item).outcome != ACCEPTED:
                raise ActionNotAllowed("Accept every item before approving, or return the ones that need work.")
        services.approve_milestone(actor, progress, request_key=request_key)
        _mark_session(actor, progress.project.semester, submission, ReviewSessionMark.State.APPROVED)
        return _decision_for(submission, MilestoneDecision.Kind.APPROVE)
    if action == "exception":
        services.approve_milestone(actor, progress, exception_reason=reason, request_key=request_key)
        _mark_session(actor, progress.project.semester, submission, ReviewSessionMark.State.APPROVED)
        return _decision_for(submission, MilestoneDecision.Kind.EXCEPTION)
    raise ActionNotAllowed("Choose a review action.")


# ------------------------------------------------------------------- mentor queue


def _open_session(actor, semester):
    session = (
        ReviewSession.objects.filter(mentor=actor, semester=semester, closed_at__isnull=True).order_by("-id").first()
    )
    if session is None:
        session = ReviewSession.objects.create(mentor=actor, semester=semester)
    return session


def _mark_session(actor, semester, submission, state):
    session = _open_session(actor, semester)
    ReviewSessionMark.objects.update_or_create(session=session, submission=submission, defaults={"state": state})


def awaiting_queryset(actor, semester):
    latest_version = DeliverableSubmission.objects.filter(progress_id=OuterRef("progress_id")).order_by("-version_no")
    latest_version = latest_version.values("version_no")[:1]
    returned = MilestoneDecision.objects.filter(submission_id=OuterRef("pk"), kind__in=[RETURNED, REVOKED])
    return (
        DeliverableSubmission.objects.filter(version_no=Subquery(latest_version))
        .filter(progress__status=P.PENDING, progress__submissions_suspended=False)
        .filter(progress__definition__active=True)
        .filter(progress__project__batch__mentor_assignment__active=True)
        .filter(progress__project__batch__mentor_assignment__faculty__user=actor)
        .filter(progress__project__batch__offering__semester=semester)
        .filter(progress__project__status__in=["ACTIVE", "FINAL_SUBMISSION"])
        .exclude(Exists(returned))
        .select_related(
            "progress__definition",
            "progress__project__batch__offering__year",
            "progress__project__batch__offering__branch",
            "progress__project__batch__offering__section",
            "submitted_by",
        )
        .order_by("submitted_at", "id")
    )


def change_label(submission):
    previous = (
        DeliverableSubmission.objects.filter(progress_id=submission.progress_id, version_no__lt=submission.version_no)
        .order_by("-version_no")
        .first()
    )
    if previous is None:
        return "New submission", []
    previous_items = {item.requirement_id: item for item in previous.items.all()}
    changed = []
    for item in submission.items.all():
        old = previous_items.get(item.requirement_id)
        if old is None or _value(old) != _value(item):
            changed.append(item)
    count = len(changed)
    if count == 0:
        text = "No item changes"
    elif count == 1:
        text = "1 file revised" if changed[0].file_id else "1 item revised"
    else:
        text = f"{count} files revised"
    return text, changed


def queue_rows(actor, semester, *, section_id=None, definition_id=None, only_ids=None, skip_ids=()):
    rows = []
    for submission in awaiting_queryset(actor, semester):
        if section_id and submission.progress.project.batch.offering.section_id != section_id:
            continue
        if definition_id and submission.progress.definition_id != definition_id:
            continue
        if only_ids is not None and submission.pk not in only_ids:
            continue
        if submission.pk in skip_ids:
            continue
        label, _changed = change_label(submission)
        project = submission.progress.project
        rows.append(
            {
                "submission": submission,
                "project": project,
                "batch": project.batch,
                "title": project.title or "Untitled project",
                "milestone": f"M{submission.progress.definition.sequence_no}",
                "change": label,
                "wait": wait_label(submission.submitted_at),
                "wait_level": _wait_level(submission.submitted_at),
            }
        )
    return rows


def _wait_level(start, now=None):
    """Q13: the Mentor is reminded after 3 days and the Head told after 7, so the inbox marks both."""
    days = ((now or timezone.now()) - start).days
    if days >= 7:
        return "late"
    if days >= 3:
        return "slow"
    return ""


def _replaced(prior, item):
    """The earlier version handed in a file or link that this one replaces (a changed note alone doesn't count)."""
    if prior is None or not (prior.file_id or prior.url):
        return False
    return (prior.file_id, prior.url or "") != (item.file_id, item.url or "")


def review_panel(actor, submission, queue):
    project = submission.progress.project
    label, changed = change_label(submission)
    changed_ids = {item.pk for item in changed}
    private = _private_outcomes(actor, submission)
    previous = (
        DeliverableSubmission.objects.filter(progress_id=submission.progress_id, version_no__lt=submission.version_no)
        .order_by("-version_no")
        .first()
    )
    previous_items = {item.requirement_id: item for item in previous.items.all()} if previous else {}
    items = []
    focus = None
    for item in submission.items.select_related("file", "contributor", "requirement"):
        outcome = _outcome(item)
        prior = previous_items.get(item.requirement_id)
        prior_outcome = _outcome(prior) if prior is not None else None
        draft = private.get(item.requirement_id, {})
        entry = {
            "item": item,
            "changed": item.pk in changed_ids or previous is None,
            "outcome": draft.get("outcome") or (outcome.outcome if outcome else ""),
            "feedback": draft.get("feedback") if draft else (outcome.feedback if outcome else ""),
            "previous_feedback": (
                prior_outcome.feedback if prior_outcome is not None and prior_outcome.outcome == CORRECTION else ""
            ),
            "viewable": bool(item.file_id and files.viewable(item.file.mime_type)),
            "is_image": bool(item.file_id and (item.file.mime_type or "").lower().startswith("image/")),
            "is_pdf": bool(item.file_id and (item.file.mime_type or "").split(";")[0].strip().lower() == PDF),
            # A revised item keeps a way back to what the Mentor saw last time, to compare the fix against.
            "before": prior if _replaced(prior, item) else None,
            # A link: a YouTube video plays beside the checklist; any other site gets a card that opens it.
            "player": links.youtube_player(item.url) if item.url and not item.file_id else "",
            "site": links.site(item.url) if item.url else "",
            "link_text": links.shown(item.url) if item.url else "",
        }
        if entry["changed"] and focus is None:
            focus = item.pk
        if entry["changed"] or outcome is None or outcome.outcome != ACCEPTED:
            items.append(entry)
        else:
            entry["collapsed"] = True
            items.append(entry)
    visible = [entry for entry in items if not entry.get("collapsed")]
    collapsed = [entry for entry in items if entry.get("collapsed")]
    if focus is None and visible:
        focus = visible[0]["item"].pk
    position = next((index for index, row in enumerate(queue, start=1) if row["submission"].pk == submission.pk), 1)
    decisions = {entry["outcome"] for entry in items}
    can_approve = bool(items) and decisions <= {ACCEPTED} and "" not in decisions
    can_return = CORRECTION in decisions and all(
        entry["feedback"].strip() for entry in items if entry["outcome"] == CORRECTION
    )
    log = project.progress_logs.order_by("-created_at").first()
    return {
        "submission": submission,
        "project": project,
        "objective": objective(project),
        "change": label,
        "previous": previous,
        "items": visible,
        "accepted": collapsed,
        "focus": focus,
        # Several reports get a row of their names above the document, to move between them.
        "several": len(items) > 1,
        "left": sum(1 for entry in visible if not entry["outcome"]),
        "position": position,
        "total": len(queue),
        "can_approve": can_approve,
        "can_return": can_return,
        "members": services.members(project),
        "advice": (log.next_action or "").strip() if log else "",
        "timeliness": (
            "On time" if submission.on_time and submission.is_first_complete else _timeliness(submission.progress)
        ),
        "queue": queue,
    }


def close_session(actor, semester):
    session = _open_session(actor, semester)
    counts = {"approved": 0, "returned": 0, "skipped": 0}
    for mark in session.marks.all():
        counts[{"APPROVED": "approved", "RETURNED": "returned", "SKIPPED": "skipped"}[mark.state]] += 1
    session.closed_at = timezone.now()
    session.save(update_fields=["closed_at"])
    return counts, [mark.submission_id for mark in session.marks.filter(state=ReviewSessionMark.State.SKIPPED)]


def skipped_ids(actor, semester):
    session = (
        ReviewSession.objects.filter(mentor=actor, semester=semester, closed_at__isnull=True).order_by("-id").first()
    )
    if session is None:
        return set()
    return set(session.marks.filter(state=ReviewSessionMark.State.SKIPPED).values_list("submission_id", flat=True))


def session_counts(actor, semester):
    """Approved, returned and skipped versions in the Mentor's open review session."""
    session = (
        ReviewSession.objects.filter(mentor=actor, semester=semester, closed_at__isnull=True).order_by("-id").first()
    )
    counts = {"approved": 0, "returned": 0, "skipped": 0}
    if session is None:
        return counts
    for mark in session.marks.all():
        counts[{"APPROVED": "approved", "RETURNED": "returned", "SKIPPED": "skipped"}[mark.state]] += 1
    return counts


def session_marks(actor, semester):
    """Each version decided or skipped in the Mentor's open review session, in the order first marked."""
    session = (
        ReviewSession.objects.filter(mentor=actor, semester=semester, closed_at__isnull=True).order_by("-id").first()
    )
    if session is None:
        return []
    return list(
        session.marks.select_related(
            "submission__progress__definition",
            "submission__progress__project__batch__offering__year",
            "submission__progress__project__batch__offering__branch",
            "submission__progress__project__batch__offering__section",
        ).order_by("id")
    )


# ----------------------------------------------------------------------- files


def may_open_deliverable(user, record):
    """Assigned Mentor, Head and Admin keep access after closure. Students and Reviewers do not."""
    if user.has_role(roles.ADMIN) or user.has_role(roles.HEAD):
        return True
    template = (
        DeliverableRequirement.objects.filter(template=record)
        .select_related("definition__semester__academic_year")
        .first()
    )
    submitted = DeliverableSubmissionItem.objects.filter(file=record).exists()
    if template is not None and not _is_draft_file(record) and not submitted:
        return _may_open_template(user, template)
    project = _project_for_file(record)
    if project is None:
        return False
    if not _is_draft_file(record):
        return may_read_submitted(user, project)
    return is_assigned_mentor(user, project) if _is_closed(project) else is_member(user, project)


def _is_closed(project):
    return project.semester.is_closed or project.semester.academic_year.status == "ARCHIVED"


def may_read_submitted(user, project):
    """Who may open the milestone documents this Batch has submitted. Drafts have a narrower rule."""
    if user.has_role(roles.ADMIN) or user.has_role(roles.HEAD) or _hod_may_read(user, project):
        return True
    if is_assigned_mentor(user, project):
        return True
    return not _is_closed(project) and (is_member(user, project) or _reviewer_may_read(user, project))


def _hod_may_read(user, project):
    from apps.batches import hod_scope

    return hod_scope.permits_project(user, project)


def _is_draft_file(record):
    return (
        DeliverableDraftItem.objects.filter(file=record).exists()
        or DeliverableConflict.objects.filter(file=record).exists()
    ) and not DeliverableSubmissionItem.objects.filter(file=record).exists()


def _project_for_file(record):
    item = (
        DeliverableSubmissionItem.objects.filter(file=record)
        .select_related(
            "submission__progress__project__batch__offering__semester__academic_year",
            "submission__progress__project__batch__mentor_assignment__faculty",
        )
        .first()
    )
    if item is not None:
        return item.submission.progress.project
    draft_item = (
        DeliverableDraftItem.objects.filter(Q(file=record) | Q(conflicts__file=record))
        .select_related(
            "draft__progress__project__batch__offering__semester__academic_year",
            "draft__progress__project__batch__mentor_assignment__faculty",
        )
        .first()
    )
    if draft_item is not None:
        return draft_item.draft.progress.project
    requirement = (
        DeliverableRequirement.objects.filter(template=record)
        .select_related("definition__semester__academic_year")
        .first()
    )
    if requirement is None:
        return None
    from apps.projects.models import Project

    return (
        Project.objects.filter(batch__offering__semester=requirement.definition.semester)
        .select_related("batch__offering__semester__academic_year", "batch__mentor_assignment__faculty")
        .first()
    )


def _may_open_template(user, requirement):
    from apps.batches import hod_scope
    from apps.batches.models import BatchMember

    semester = requirement.definition.semester
    if hod_scope.permits_semester(user, semester):
        return True
    closed = semester.is_closed or semester.academic_year.status == "ARCHIVED"
    mentors = semester.offerings.filter(mentor_assignments__active=True, mentor_assignments__faculty__user=user)
    if closed:
        return mentors.exists()
    if mentors.exists():
        return True
    return BatchMember.objects.filter(batch__offering__semester=semester, enrollment__student__user=user).exists()


def _reviewer_may_read(user, project):
    from apps.reviews.models import ReviewerAssignment

    if project.semester.is_closed:
        return False
    return ReviewerAssignment.objects.filter(
        reviewer__user=user, batch=project.batch, review__publications__offering=project.batch.offering
    ).exists()


def reusable_files(project):
    """Accepted files on the latest submission of a milestone that is still approved."""
    return _current_accepted_files(project)


def _current_accepted_files(project):
    chosen = []
    approved = project.milestones.filter(status=P.APPROVED).select_related("definition")
    for progress in approved:
        latest = _latest_submission(progress)
        if latest is None or latest.decisions.filter(kind=REVOKED).exists():
            continue
        for item in latest.items.select_related("file"):
            outcome = _outcome(item)
            if item.file_id and outcome is not None and outcome.outcome == ACCEPTED:
                chosen.append(item)
    return chosen


def _reusable(source, project):
    if source.submission.progress.project_id != project.pk:
        raise ActionNotAllowed("Choose evidence from this project.")
    allowed = {item.pk for item in _current_accepted_files(project)}
    if source.pk not in allowed:
        raise ActionNotAllowed("Choose an accepted file from the current approved submission.")
    return source


@transaction.atomic
def use_in_review(actor, review, batch, document, source):
    from apps.evaluations.models import ReviewSubmission, SubmissionVersion

    project = services.lock_milestone_project(batch.project)
    require(actor, "submission.upload", project)
    source = _reusable(source, project)
    if not review.is_published_for(batch.offering_id):
        raise ActionNotAllowed(f"{review} is not scheduled for {batch.offering} yet.")
    if document.review_id != review.pk:
        raise ActionNotAllowed("This document is not part of the review.")
    owned, _ = ReviewSubmission.objects.get_or_create(review=review, batch=batch, document=document)
    version = files.add_version(SubmissionVersion, "submission", owned, source.file, actor)
    EvidenceUse.objects.create(
        source=source,
        file=source.file,
        target=EvidenceUse.Target.REVIEW,
        review_version=version,
        selected_by=actor,
    )
    return version


@transaction.atomic
def use_in_final(actor, project, checklist_item, source):
    from apps.submissions.models import FinalSubmission
    from apps.submissions.services import keep_final_file

    project = services.lock_milestone_project(project)
    submission, _ = FinalSubmission.objects.get_or_create(project=project)
    require(actor, "final.upload", submission)
    source = _reusable(source, project)
    if checklist_item.semester_id != project.semester.pk:
        raise ActionNotAllowed("This item is not on the semester's checklist.")
    current = keep_final_file(submission, checklist_item, source.file)
    EvidenceUse.objects.create(
        source=source, file=source.file, target=EvidenceUse.Target.FINAL, final_file=current, selected_by=actor
    )
    return current


def reviewer_evidence(project):
    """Latest submitted files and links. Unsubmitted drafts stay off the evaluation form."""
    submissions = (
        DeliverableSubmission.objects.filter(progress__project=project, progress__definition__active=True)
        .select_related("progress")
        .order_by("progress_id", "version_no")
        .prefetch_related(
            Prefetch(
                "items",
                queryset=DeliverableSubmissionItem.objects.select_related("file").prefetch_related("outcomes"),
            )
        )
    )
    latest = {}
    for submission in submissions:
        latest[submission.progress_id] = submission
    rows = []
    for submission in latest.values():
        items = []
        for item in submission.items.all():
            cached = list(item.outcomes.all())
            outcome = max(cached, key=lambda row: (row.created_at, row.pk)) if cached else None
            items.append(
                {
                    "name": item.name,
                    "file": item.file if item.file_id else None,
                    "url": item.url,
                    "feedback": outcome.feedback if outcome is not None else "",
                }
            )
        if items:
            rows.append({"progress": submission.progress, "items": items})
    return rows


@transaction.atomic
def citation_sources(project):
    """Formal files and links a challenge may cite. Revocation does not hide a URL already submitted."""
    return (
        DeliverableSubmissionItem.objects.filter(submission__progress__project=project)
        .select_related("file", "submission__progress__definition", "contributor")
        .order_by("submission__progress__definition__sequence_no", "sequence_no", "id")
    )


def cite(actor, challenge, source):
    project = challenge.project
    if project.is_closed:
        raise ActionNotAllowed("This project is closed.")
    if not challenge.is_open:
        raise ActionNotAllowed("This challenge is already settled.")
    if project.semester.is_closed:
        raise ActionNotAllowed("Closed semester records cannot be changed.")
    reviewer = challenge.reviewer.user_id == actor.pk
    mentor = is_assigned_mentor(actor, project)
    if not (reviewer or mentor or actor.has_role(roles.ADMIN)):
        raise ActionNotAllowed("Only the Reviewer or the Batch's Mentor can cite this evidence.")
    if source.submission.progress.project_id != project.pk:
        raise ActionNotAllowed("Choose evidence from this project.")
    EvidenceUse.objects.create(
        source=source,
        file=source.file,
        target=EvidenceUse.Target.CHALLENGE,
        challenge=challenge,
        selected_by=actor,
    )


# ---------------------------------------------------------------------- report


def storage_bytes(semester):
    ids = set(
        DeliverableSubmissionItem.objects.filter(submission__progress__project__batch__offering__semester=semester)
        .exclude(file=None)
        .values_list("file_id", flat=True)
    )
    ids.update(
        DeliverableRequirement.objects.filter(definition__semester=semester)
        .exclude(template=None)
        .values_list("template_id", flat=True)
    )
    ids.update(
        DeliverableDraftItem.objects.filter(draft__progress__project__batch__offering__semester=semester)
        .exclude(file=None)
        .values_list("file_id", flat=True)
    )
    total = FileRecord.objects.filter(pk__in=ids).values_list("file_size_bytes", flat=True)
    return sum(total), len(ids)


def report_rows(projects, definition_id=None):
    """One row per reached milestone, plus the totals from the acceptance example."""
    projects = list(projects)
    for project in projects:
        services.ensure_progress(project)
    progress = (
        MilestoneProgress.objects.filter(project__in=projects, definition__active=True)
        .select_related(
            "definition",
            "project__batch__offering__section",
            "project__batch__mentor_assignment__faculty__user",
        )
        .order_by("project_id", "definition__sequence_no")
    )
    required_ids = set(
        DeliverableRequirement.objects.filter(definition__semester__in={p.semester.pk for p in projects}, required=True)
        .values_list("definition_id", flat=True)
        .distinct()
    )
    grouped = {}
    for row in progress:
        grouped.setdefault(row.project_id, []).append(row)
    detail = []
    reached_mandatory = []
    suspended = []
    for project in projects:
        seen_pending = False
        for row in grouped.get(project.pk, []):
            matches = definition_id is None or row.definition_id == definition_id
            if row.submissions_suspended and not row.is_approved:
                if matches:
                    suspended.append(row)
                continue
            if row.is_approved or not seen_pending:
                if not row.is_approved:
                    seen_pending = True
                show = row.definition_id in required_ids or row.submissions.exists()
                if matches and show:
                    detail.append(_report_detail(project, row, required_ids))
                if matches and row.definition_id in required_ids:
                    reached_mandatory.append(row)
    summary = _summarise(reached_mandatory)
    summary["suspended"] = len(suspended)
    return summary, detail


def _report_detail(project, row, required_ids):
    latest = _latest_submission(row)
    first = row.submissions.filter(is_first_complete=True).order_by("version_no").first()
    exception = row.milestone_decisions.filter(kind=MilestoneDecision.Kind.EXCEPTION).order_by("-id").first()
    missing = []
    if not row.is_approved and row.definition_id in required_ids:
        have = set()
        if latest is not None and is_awaiting(latest):
            have = {item.requirement_id for item in latest.items.all() if _filled(item.requirement, item)}
        missing = [req.name for req in _requirements(row.definition) if req.required and req.pk not in have]
    return {
        "batch": project.batch.number,
        "section": str(project.batch.offering.section),
        "mentor": project.batch.mentor_assignment.faculty.user.full_name,
        "milestone": f"M{row.definition.sequence_no} {row.definition.name}",
        "submitted": "Yes" if first else "No",
        "on_time": ("Yes" if first.on_time else "No") if first else "—",
        "pending": wait_label(latest.submitted_at) if latest is not None and is_awaiting(latest) else "",
        "resubmissions": max(0, row.submissions.count() - (1 if first else 0)),
        "missing": ", ".join(missing),
        "exception": exception.reason if exception and row.is_approved else "",
        "project": project,
        "progress": row,
    }


def _summarise(rows):
    submitted = []
    exceptions = 0
    bare = 0
    pending = 0
    resubmissions = 0
    approval_seconds = []
    for row in rows:
        first = row.submissions.filter(is_first_complete=True).first()
        has_exception = row.is_approved and row.milestone_decisions.filter(
            kind=MilestoneDecision.Kind.EXCEPTION
        ).exists()
        if has_exception:
            exceptions += 1
        if has_exception and first is None:
            bare += 1
            continue
        if first is not None:
            submitted.append(first)
        latest = _latest_submission(row)
        if latest is not None and is_awaiting(latest):
            pending += 1
        resubmissions += max(0, row.submissions.count() - (1 if first else 0))
        if row.is_approved and first is not None:
            approval_seconds.append(_approval_seconds(row))
    on_time = sum(1 for item in submitted if item.on_time)
    average = ""
    if approval_seconds:
        average = wait_label(timezone.now() - datetime.timedelta(seconds=sum(approval_seconds) / len(approval_seconds)))
    return {
        "submitted": len(submitted),
        "denominator": len(rows) - bare,
        "on_time": on_time,
        "submitted_total": len(submitted),
        "pending": pending,
        "average": average or "—",
        "resubmissions": resubmissions,
        "exceptions": exceptions,
    }


def _approval_seconds(progress):
    total = 0
    for submission in progress.submissions.order_by("version_no"):
        decision = submission.decisions.order_by("created_at").first()
        if decision is None:
            continue
        waited = (decision.created_at - submission.submitted_at).total_seconds() - submission.paused_seconds
        total += max(0, waited)
    return total


# ------------------------------------------------------------------- reminders


def send_deliverable_reminders(now=None):
    """Batch reminders before a deadline, then Mentor and Head reminders while a version waits."""
    now = timezone.localtime(now or timezone.now())
    return _due_reminders(now) + _wait_reminders(now)


def _due_reminders(now):
    sent = 0
    pending = (
        MilestoneProgress.objects.filter(status=P.PENDING, definition__active=True, submissions_suspended=False)
        .exclude(project__status__in=["COMPLETED", "INCOMPLETE"])
        .exclude(project__batch__offering__semester__status__in=["COMPLETED", "READ_ONLY"])
        .select_related("definition", "project__batch")
        .order_by("definition__sequence_no")
    )
    current = {}
    for row in pending:
        current.setdefault(row.project_id, row)
    for row in current.values():
        latest = _latest_submission(row)
        if latest is not None and is_awaiting(latest):
            continue
        due = timezone.localtime(row.effective_deadline).date()
        days = (due - now.date()).days
        if days not in (1, 3):
            continue
        key = f"deliverable-due:{row.pk}:{row.effective_deadline.isoformat()}:{days}"
        if days == 1:
            title = f"M{row.definition.sequence_no} is due in 1 day"
        else:
            title = f"M{row.definition.sequence_no} is due in 3 days"
        link = services.url(row.project, "milestones")
        task = reminders.due_key(row.project_id, row.definition_id, row.effective_deadline)
        members = services.members(row.project)
        if reminders.scheduled(key, members, task, "deliverable.due", title, related=row.project, link=link, now=now):
            sent += 1
    return sent


def _wait_reminders(now):
    sent = 0
    submissions = (
        DeliverableSubmission.objects.filter(progress__status=P.PENDING, progress__submissions_suspended=False)
        .exclude(progress__project__status__in=["COMPLETED", "INCOMPLETE"])
        .select_related("progress__definition", "progress__project__batch")
    )
    for submission in submissions:
        if not is_awaiting(submission):
            continue
        waited = now - timezone.localtime(submission.submitted_at)
        waited -= datetime.timedelta(seconds=submission.paused_seconds or 0)
        if waited < datetime.timedelta(0):
            waited = datetime.timedelta(0)
        project = submission.progress.project
        sequence = submission.progress.definition.sequence_no
        if waited >= datetime.timedelta(days=7):
            key = f"deliverable-wait:{submission.pk}:7"
            title = f"Batch {project.batch.number} M{sequence} has waited more than 7 days"
            link = services.url(project, "milestones")
            task = reminders.decision_key(submission.pk)  # the Head's own history: independent of the Mentor's
            if reminders.scheduled(key, _heads(), task, "deliverable.escalated", title, related=project, link=link, now=now):
                sent += 1
        if waited >= datetime.timedelta(days=3):
            key = f"deliverable-wait:{submission.pk}:3"
            title = f"M{sequence} for Batch {project.batch.number} is waiting for your decision"
            if reminders.scheduled(
                key,
                [services.mentor_user(project)],
                reminders.decision_key(submission.pk),
                "deliverable.waiting",
                title,
                related=project,
                link=reverse("projects:review", args=[submission.pk]),
                now=now,
            ):
                sent += 1
    return sent


# --------------------------------------------------------------- configuration


@transaction.atomic
def save_requirements(actor, definition, rows, *, max_bytes, warn_bytes, allow_empty=False):
    """Save the checklist. After the first submission only instructions can change."""
    from apps.years.services import lock_semester

    semester = lock_semester(definition.semester_id)
    definition = semester.milestones.select_for_update().get(pk=definition.pk)
    require(actor, "semester.configure_milestones", semester)
    if max_bytes < 1:
        raise ActionNotAllowed("Set a file size above zero.")
    existing = {item.pk: item for item in definition.requirements.select_for_update().order_by("sequence_no")}
    if not rows and existing and not allow_empty:
        raise ActionNotAllowed("Keep at least one deliverable, or confirm an empty checklist.")
    if not definition.requirements_locked:
        semester.deliverable_max_bytes = max_bytes
    semester.storage_warn_bytes = warn_bytes
    semester.save(update_fields=["deliverable_max_bytes", "storage_warn_bytes"])
    if definition.requirements_locked:
        _save_locked(definition, existing, rows)
        return definition
    _save_open(actor, definition, existing, rows)
    return definition


def _save_locked(definition, existing, rows):
    if [item.pk for item in existing.values()] != [row.get("id") for row in rows]:
        raise ActionNotAllowed("This checklist is locked. You can clarify the instructions only.")
    for row, item in zip(rows, existing.values(), strict=True):
        if row.get("id") != item.pk or _structural(row) != _structural_item(item):
            raise ActionNotAllowed("This checklist is locked. You can clarify the instructions only.")
        if row.get("template") is not None or row.get("clear_template"):
            raise ActionNotAllowed("The template is locked with the checklist.")
        item.instructions = row.get("instructions") or ""
        item.save(update_fields=["instructions"])


def _structural(row):
    return (row["name"], row["kind"], row.get("formats") or "", row.get("max_bytes"), bool(row["required"]))


def _structural_item(item):
    return (item.name, item.kind, item.formats, item.max_bytes, item.required)


def _save_open(actor, definition, existing, rows):
    for offset, item in enumerate(existing.values()):
        item.sequence_no = 10000 + offset
        item.save(update_fields=["sequence_no"])
    seen = []
    structural_change = len(rows) != len(existing)
    for index, row in enumerate(rows, start=1):
        item = existing.get(row.get("id"))
        if item is None:
            item = DeliverableRequirement(definition=definition)
            structural_change = True
        elif _structural(row) != _structural_item(item) or item.sequence_no != index:
            structural_change = True
        if not (row.get("name") or "").strip():
            raise ActionNotAllowed("Name every deliverable.")
        if row["kind"] not in DeliverableRequirement.Kind.values:
            raise ActionNotAllowed("Choose file, link, or either.")
        item.sequence_no = index
        item.name = row["name"].strip()
        item.instructions = row.get("instructions") or ""
        item.kind = row["kind"]
        item.formats = (row.get("formats") or "").strip().lower()
        item.max_bytes = row.get("max_bytes")
        item.required = bool(row["required"])
        if row.get("template") is not None:
            _check_template(row["template"], definition)
            previous = item.template
            item.template = files.store(row["template"], actor, "milestone-templates")
            item.save()
            _drop(previous)
        elif row.get("clear_template") and item.template_id:
            previous = item.template
            item.template = None
            item.save()
            _drop(previous)
        else:
            item.save()
        seen.append(item.pk)
    removed = set(existing) - set(seen)
    if removed:
        structural_change = True
        for item in DeliverableDraftItem.objects.filter(requirement_id__in=removed):
            _drop(item.file)
            item.delete()
        DeliverableRequirement.objects.filter(pk__in=removed).delete()
    if structural_change:
        definition.configuration_revision += 1
        definition.save(update_fields=["configuration_revision"])
    record(actor, "deliverable.configure", definition, new={"items": len(seen), "locked": False})


def _check_template(upload, definition):
    limit = definition.semester.deliverable_max_bytes
    if getattr(upload, "size", 0) > limit:
        raise ActionNotAllowed(f"The template must be {size_label(limit)} or smaller.")


def copy_requirements(source, target):
    """Copy the checklist into a semester that has no submissions of its own."""
    for item in source.requirements.all():
        DeliverableRequirement.objects.create(
            definition=target,
            sequence_no=item.sequence_no,
            name=item.name,
            instructions=item.instructions,
            kind=item.kind,
            formats=item.formats,
            max_bytes=item.max_bytes,
            required=item.required,
            template=item.template,
        )


def affected_batches(definition):
    from apps.projects.models import Project

    drafts = Project.objects.filter(
        milestones__definition=definition,
        milestones__draft__isnull=False,
        milestones__status=P.PENDING,
    )
    approved = Project.objects.filter(milestones__definition=definition, milestones__status=P.APPROVED)
    return drafts.distinct().count(), approved.distinct().count()
