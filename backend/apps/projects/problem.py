"""Problem definition: one shared draft, Leader-only sending and withdrawal, one Mentor decision (BR-75, BR-78..BR-83).

The approved definition lives on Project and stays official while the Batch drafts, waits, withdraws or revises.
Members write one shared draft, saved section by section; a section two people changed at once keeps both texts until
the Batch chooses. The current Batch Leader sends a complete draft and may withdraw it until the Mentor decides
(the narrow exception to BR-75). The Mentor approves the whole document, possibly after editing it, or returns it with
one overall comment. Every step leaves a whole-document version in the history.
"""

import datetime
import difflib
import hashlib
import json
import re

from django.db import transaction
from django.utils import timezone
from django.utils.html import escape, linebreaks, strip_tags
from django.utils.safestring import mark_safe

from apps.audit.services import record
from apps.core.permissions import ActionNotAllowed, require
from apps.notifications.services import notify

from . import services
from .models import (
    DefinitionChange,
    ProblemDraft,
    ProblemDraftConflict,
    ProblemDraftSection,
    ProblemSubmission,
    ProblemVersion,
)
from .problem_text import text_html

ORDER = ("title", "description", "objectives", "abstract", "scope")
REQUIRED = ("title", "description", "objectives")
LABELS = {
    "title": "Title",
    "description": "Problem description",
    "objectives": "Objectives",
    "abstract": "Abstract",
    "scope": "Scope",
}
SHORT = {**LABELS, "description": "Description"}
LIMITS = {"title": 500}
TEXT_LIMIT = 20000
GROUP_WINDOW = datetime.timedelta(minutes=10)  # saves by one person this close together are one history entry

# What each section asks, and an example the writer can open. Shown while writing, never in the finished brief.
GUIDE = {
    "title": ("Name the problem in a few words.", "Campus parking availability"),
    "description": (
        "Who faces the problem, and what makes it difficult today?",
        "Drivers arrive without knowing which campus parking areas have free spaces, so they circle the campus and "
        "reach classes late.",
    ),
    "objectives": (
        "What will the project achieve? Give each objective a result you can measure or test.",
        "Reduce the average time to find a parking space by 20% in a two-week campus trial.",
    ),
    "abstract": (
        "Summarise the approach and the result you expect in a few sentences.",
        "Sensors at each parking area report free spaces to a web map that drivers check before they arrive.",
    ),
    "scope": (
        "What will the project cover, and what does it leave out?",
        "Covers the two main campus parking areas. Payments and reservations are out of scope.",
    ),
}

S = ProblemSubmission.State
K = ProblemVersion.Kind
D = ProblemDraft.State


class MissingSections(ActionNotAllowed):
    """A required section is empty. The page links the message to the first missing field."""

    def __init__(self, keys, verb="send it"):
        self.keys = list(keys)
        super().__init__(f"Add the {join_words([SHORT[k].lower() for k in self.keys])} to {verb}.")


class NeedsConfirmation(Exception):
    """The Mentor edited the proposal: the page shows the exact text before it is approved."""

    def __init__(self, final, rewritten):
        super().__init__("Confirm the edited text.")
        self.final = final
        self.rewritten = rewritten


# ------------------------------------------------------------------------------------------------- text helpers


def join_words(words):
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def normalize(text):
    """Store text the same way however it was typed: Unix newlines, no trailing spaces, no blank edges."""
    lines = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip()


def clean(key, text):
    """A section as stored: the title on one line, other sections as normalised text."""
    text = normalize(text)
    return " ".join(text.split()) if key == "title" else text


def official(project):
    return {key: getattr(project, key) or "" for key in ORDER}


def has_text(doc):
    return any((doc or {}).get(key) for key in ORDER)


def changed_sections(before, after):
    before, after = before or {}, after or {}
    return [key for key in ORDER if (before.get(key) or "") != (after.get(key) or "")]


def missing(doc):
    return [key for key in REQUIRED if not (doc or {}).get(key)]


def fingerprint(doc):
    """A short stamp of a document, so a page can say which approved text it showed."""
    dumped = json.dumps([(doc or {}).get(key, "") for key in ORDER], ensure_ascii=False)
    return hashlib.sha256(dumped.encode()).hexdigest()[:16]


def text_sum(key, text):
    """A short stamp of one section as a page loaded it, so a form posting every section changes only those edited."""
    return hashlib.sha256(clean(key, text).encode()).hexdigest()[:16]


def _check_lengths(doc):
    for key, text in doc.items():
        limit = LIMITS.get(key, TEXT_LIMIT)
        if len(text) > limit:
            raise ActionNotAllowed(f"Keep the {SHORT[key].lower()} under {limit:,} characters.")


MARKER = re.compile(r"^\s*(?:\d{1,3}[.)]|[-*•])\s+")


def objective_items(text):
    """(items, listed), the rule problem.js follows to give each objective its own field. Numbered or bulleted lines
    are items and unmarked lines continue the item above them. Text that does not open with a marker stays one
    free-form item, exactly as written."""
    text = text or ""
    lines = text.split("\n")
    first = next((line for line in lines if line.strip()), "")
    if not MARKER.match(first):
        return ([text.strip()] if text.strip() else []), False
    items = []
    for line in lines:
        if not line.strip():
            continue
        found = MARKER.match(line)
        if found:
            items.append(line[found.end() :].strip())
        else:
            items[-1] = f"{items[-1]}\n{line.strip()}"
    return items, True


def objectives_text(items):
    """The stored form of a list of objectives: one stays plain text, several are numbered."""
    items = [normalize(item) for item in items if normalize(item)]
    if len(items) <= 1:
        return items[0] if items else ""
    return "\n".join(f"{n}. " + item.replace("\n", "\n   ") for n, item in enumerate(items, 1))


def section_html(key, text):
    """One section of the finished brief. Objectives are numbered even when written with bullets, as in the editor."""
    if key == "title":
        return mark_safe(linebreaks(text or "", autoescape=True))
    return text_html(text, numbered=key == "objectives")


TOKEN = re.compile(r"\s+|[^\s]+")


def _marked(tag, tokens, label, shown):
    """Mark a run of changed words. Line breaks stay outside the marks, so paragraphs stay whole; `shown` says
    whether this run belongs to the text on screen (its blank runs and line breaks are kept) or only to the other."""
    out, run = [], []

    def flush():
        text = "".join(run)
        if text.strip():
            out.append(f'<{tag} class="pd-{tag}"><span class="visually-hidden">{label}: </span>{escape(text)}</{tag}>')
        elif shown:
            out.append(escape(text))
        run.clear()

    for token in tokens:
        if "\n" in token:
            flush()
            if shown:
                out.append(escape(token))
        else:
            run.append(token)
    flush()
    return "".join(out)


def _opcodes(old, new):
    a, b = TOKEN.findall(old or ""), TOKEN.findall(new or "")
    return a, b, difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes()


def diff_html(old, new):
    """The new text with additions and removals marked in place, words and not characters."""
    a, b, codes = _opcodes(old, new)
    out = []
    for op, i1, i2, j1, j2 in codes:
        if op == "equal":
            out.append(escape("".join(b[j1:j2])))
            continue
        if op in ("delete", "replace"):
            out.append(_marked("del", a[i1:i2], "Removed", shown=False))
        if op in ("insert", "replace"):
            out.append(_marked("ins", b[j1:j2], "Added", shown=True))
    return mark_safe(_paragraphs("".join(out)))


def diff_sides(old, new):
    """(old with removals marked, new with additions marked), for reading the two versions side by side."""
    a, b, codes = _opcodes(old, new)
    left, right = [], []
    for op, i1, i2, j1, j2 in codes:
        if op == "equal":
            left.append(escape("".join(a[i1:i2])))
            right.append(escape("".join(b[j1:j2])))
            continue
        if op in ("delete", "replace"):
            left.append(_marked("del", a[i1:i2], "Removed", shown=True))
        if op in ("insert", "replace"):
            right.append(_marked("ins", b[j1:j2], "Added", shown=True))
    return mark_safe(_paragraphs("".join(left))), mark_safe(_paragraphs("".join(right)))


# A list line of a comparison. Its number may show twice, struck through and new: "3.4. Test".
LIST_LINE = re.compile(r"(?:\d{1,3}[.)]\s*)+(?=\D)|[-–—*•]\s")


def _paragraphs(html):
    """Marked text as it was written, a paragraph for each line. List lines are only set in from the margin: their
    numbers stay text, because a number can itself be marked as changed."""
    out = []
    for line in html.split("\n"):
        seen = strip_tags(re.sub(r'<span class="visually-hidden">.*?</span>', "", line)).strip()
        if seen:
            out.append(f'<p class="pd-item">{line}</p>' if LIST_LINE.match(seen) else f"<p>{line}</p>")
    return "".join(out)


# ----------------------------------------------------------------------------------------------- draft records


def draft_of(project):
    return ProblemDraft.objects.filter(project=project).first()


def draft_text(draft):
    if draft is None:
        return {key: "" for key in ORDER}
    texts = {section.key: section.text for section in draft.sections.all()}
    return {key: texts.get(key, "") for key in ORDER}


def awaiting(project):
    return project.problem_submissions.filter(state=S.AWAITING).select_related("submitted_by").first()


def _ensure_draft(project):
    """The draft, created from the approved text the first time anyone writes, with a row for every section."""
    current = official(project)
    draft, _ = ProblemDraft.objects.get_or_create(project=project, defaults={"basis": current})
    have = set(draft.sections.values_list("key", flat=True))
    ProblemDraftSection.objects.bulk_create(
        ProblemDraftSection(draft=draft, key=key, text=current[key]) for key in ORDER if key not in have
    )
    return ProblemDraft.objects.select_for_update().get(pk=draft.pk)


def _sections(draft):
    return {s.key: s for s in ProblemDraftSection.objects.select_for_update().filter(draft=draft)}


def _editable_draft(project):
    """The draft members may write in, or why not: a version is with the Mentor, or nothing is open."""
    if project.problem_submissions.filter(state=S.AWAITING).exists():
        raise ActionNotAllowed("Your Batch's proposal is with the Mentor. The Batch Leader can withdraw it to edit.")
    draft = _ensure_draft(project)
    if draft.state != D.EDITING:
        if draft.state == D.SENT or missing(official(project)):  # nothing waits any more, or no complete brief
            _reopen(project, draft, draft_text(draft))
            return draft
        raise ActionNotAllowed("Start a revision of the approved definition first.")
    return draft


def _reopen(project, draft, text, *, actor=None, choices=None):
    """Make the draft editable again holding `text`; sections that change are attributed to `actor`.

    A section that came with competing proposals holds the newest one, and the others wait beside it."""
    now = timezone.now()
    sections = _sections(draft)
    for key in ORDER:
        section = sections.get(key) or ProblemDraftSection.objects.create(draft=draft, key=key)
        options = (choices or {}).get(key) or []
        value = options[-1]["text"] if options else text.get(key, "")
        if section.text != value:
            section.text = value
            section.revision += 1
            section.contributor = actor or section.contributor
            section.contributed_at = now
            section.save()
        for option in options[:-1]:
            ProblemDraftConflict.objects.create(
                section=section,
                contributor_id=option["by"],
                contributed_at=datetime.datetime.fromisoformat(option["at"]),
                text=option["text"],
            )
    draft.state = D.EDITING
    draft.basis = official(project)
    draft.revision += 1
    draft.updated_at = now
    draft.save()
    return draft


def _log_edit(actor, project, draft, changed, now, *, kind=K.EDIT, restored_from=None):
    """Extend this person's open Edited entry, or start a new one, with the whole draft as it now stands."""
    text = draft_text(draft)
    latest = project.problem_versions.order_by("-updated_at", "-id").first()
    if (
        kind == K.EDIT
        and latest is not None
        and latest.kind == K.EDIT
        and latest.actor_id == actor.pk
        and now - latest.updated_at <= GROUP_WINDOW
    ):
        latest.text = text
        latest.sections = [key for key in ORDER if key in set(latest.sections) | set(changed)]
        latest.updated_at = now
        latest.save(update_fields=["text", "sections", "updated_at"])
        return latest
    return ProblemVersion.objects.create(
        project=project,
        kind=kind,
        text=text,
        sections=[key for key in ORDER if key in changed],
        actor=actor,
        created_at=now,
        updated_at=now,
        restored_from=restored_from,
    )


# ----------------------------------------------------------------------------------------------- the Batch's work


@transaction.atomic
def save_draft(actor, project, values, *, base=None):
    """Save what a member changed. `values` maps sections to text; `base` maps them to the revision the writer loaded.

    A section someone else saved since then keeps the newer text, and this writer's text waits beside it for the
    Batch to choose. Independent sections save together. Returns the draft, the sections saved and those kept as
    competing text, and the draft revision before this save (so a page can tell whether a teammate saved too)."""
    project = services.lock_milestone_project(project)
    require(actor, "project.propose", project)
    draft = _editable_draft(project)
    before = draft.revision
    posted = {key: clean(key, values[key]) for key in ORDER if key in values and values[key] is not None}
    _check_lengths(posted)
    sections = _sections(draft)
    now = timezone.now()
    changed, conflicted = [], []
    for key, text in posted.items():
        section = sections[key]
        if text == section.text:
            continue
        started = (base or {}).get(key)
        if started is not None and int(started) != section.revision:
            mine = ProblemDraftConflict.objects.filter(section=section, contributor=actor).first()
            if mine is None:  # the writer's text waits beside the newer one; their later saves update it
                ProblemDraftConflict.objects.create(section=section, contributor=actor, text=text, contributed_at=now)
            else:
                mine.text, mine.contributed_at = text, now
                mine.save(update_fields=["text", "contributed_at"])
            conflicted.append(key)
            continue
        section.text = text
        section.revision += 1
        section.contributor = actor
        section.contributed_at = now
        section.save()
        changed.append(key)
    if changed:
        draft.revision += 1
        draft.updated_at = now
        draft.save(update_fields=["revision", "updated_at"])
        _log_edit(actor, project, draft, changed, now)
    elif conflicted:
        draft.updated_at = now
        draft.save(update_fields=["updated_at"])
    return {"draft": draft, "changed": changed, "conflicted": conflicted, "before": before}


@transaction.atomic
def resolve_conflict(actor, project, conflict_id, keep):
    """Keep the draft's text (`keep="current"`) or the competing one (`keep="other"`); the other is dropped."""
    project = services.lock_milestone_project(project)
    require(actor, "project.propose", project)
    draft = _editable_draft(project)
    conflict = (
        ProblemDraftConflict.objects.select_related("section")
        .filter(pk=str(conflict_id or "").strip() or None, section__draft=draft)
        .first()
    )
    if conflict is None:
        raise ActionNotAllowed("That text is no longer waiting. Reload the page.")
    section = ProblemDraftSection.objects.select_for_update().get(pk=conflict.section_id)
    if keep == "other" and conflict.text != section.text:
        now = timezone.now()
        section.text = conflict.text
        section.revision += 1
        section.contributor = conflict.contributor
        section.contributed_at = now
        section.save()
        draft.revision += 1
        draft.updated_at = now
        draft.save(update_fields=["revision", "updated_at"])
        _log_edit(actor, project, draft, [section.key], now)
    conflict.delete()
    return section.key


@transaction.atomic
def take_official(actor, project, key):
    """Copy one section of the approved definition, as the Mentor last left it, into the draft."""
    if key not in ORDER:
        raise ActionNotAllowed("Choose a section.")
    project = services.lock_milestone_project(project)
    return save_draft(actor, project, {key: getattr(project, key)})["changed"]


@transaction.atomic
def restore(actor, project, version_id, *, expected_revision=None):
    """Put an earlier version back into the draft as a new revision. Nothing in the history is lost."""
    project = services.lock_milestone_project(project)
    require(actor, "project.propose", project)
    draft = _editable_draft(project)
    version = project.problem_versions.filter(pk=str(version_id or "").strip() or None).first()
    if version is None:
        raise ActionNotAllowed("That version is no longer available.")
    if expected_revision is not None and int(expected_revision) != draft.revision:
        raise ActionNotAllowed("A teammate changed the draft just now. Check it, then restore again.")
    current = draft_text(draft)
    target = {key: version.text.get(key, "") for key in ORDER}
    changed = changed_sections(current, target)
    if not changed:
        raise ActionNotAllowed("The draft already has this text.")
    now = timezone.now()
    sections = _sections(draft)
    for key in changed:
        section = sections[key]
        section.text = target[key]
        section.revision += 1
        section.contributor = actor
        section.contributed_at = now
        section.save()
    draft.revision += 1
    draft.updated_at = now
    draft.save(update_fields=["revision", "updated_at"])
    _log_edit(actor, project, draft, changed, now, kind=K.RESTORE, restored_from=version)
    record(actor, "problem.restore", project, new={"version": version.pk, "sections": changed})
    return changed


@transaction.atomic
def start_revision(actor, project):
    """Open a shared draft of the approved definition, so the Batch can propose changes to it."""
    project = services.lock_milestone_project(project)
    require(actor, "project.propose", project)
    if project.problem_submissions.filter(state=S.AWAITING).exists():
        raise ActionNotAllowed("Your Batch's proposal is already with the Mentor.")
    draft = _ensure_draft(project)
    if draft.state == D.EDITING:
        return draft
    return _reopen(project, draft, official(project), actor=actor)


@transaction.atomic
def cancel_revision(actor, project):
    """Close a revision nobody has changed yet. A changed draft stays: the history keeps every version."""
    project = services.lock_milestone_project(project)
    require(actor, "project.propose", project)
    draft = draft_of(project)
    if draft is None or draft.state != D.EDITING or not has_text(official(project)):
        raise ActionNotAllowed("There is no revision to close.")
    if changed_sections(official(project), draft_text(draft)):
        raise ActionNotAllowed("The draft has changes. Restore the approved version from the history first.")
    draft.state = D.CLOSED
    draft.revision += 1
    draft.updated_at = timezone.now()
    draft.save(update_fields=["state", "revision", "updated_at"])
    ProblemDraftConflict.objects.filter(section__draft=draft).delete()


def mentor_changes(project, draft):
    """Sections the Mentor changed in the approved definition after this draft opened, that the draft lacks."""
    if draft is None:
        return []
    current, basis, text = official(project), draft.basis or {}, draft_text(draft)
    return [
        key
        for key in ORDER
        if (current[key] or "") != (basis.get(key) or "") and (current[key] or "") != (text.get(key) or "")
    ]


def _sent_title(project, previous):
    batch = f"Batch {project.batch.number}"
    if previous is not None and previous.state == S.RETURNED:
        return f"{batch} resubmitted its problem definition"
    if has_text(official(project)):
        return f"{batch} sent a revised problem definition"
    return f"{batch} sent its problem definition for review"


@transaction.atomic
def submit(actor, project, *, expected_revision=None, basis_seen="", request_key=""):
    """The Batch Leader sends the saved draft. A repeated request returns the version already sent."""
    project = services.lock_milestone_project(project)
    request_key = (request_key or "")[:64]
    if request_key:
        sent = project.problem_submissions.filter(request_key=request_key).first()
        if sent is not None:
            return sent
    require(actor, "project.submit_proposal", project)
    if project.problem_submissions.filter(state=S.AWAITING).exists():
        raise ActionNotAllowed("Your Batch's proposal is already with the Mentor.")
    draft = ProblemDraft.objects.select_for_update().filter(project=project).first()
    if draft is None:
        raise ActionNotAllowed("Write the problem definition first.")
    if draft.state == D.CLOSED:
        raise ActionNotAllowed("Start a revision of the approved definition first.")
    if expected_revision is not None and int(expected_revision) != draft.revision:
        raise ActionNotAllowed("A teammate changed the draft after you opened it. Check the latest text, then send it.")
    waiting = list(
        ProblemDraftConflict.objects.filter(section__draft=draft).values_list("section__key", flat=True).distinct()
    )
    if waiting:
        names = join_words([SHORT[key].lower() for key in ORDER if key in waiting])
        raise ActionNotAllowed(f"Choose which text to keep in the {names} first.")
    text = draft_text(draft)
    gaps = missing(text)
    if gaps:
        raise MissingSections(gaps)
    current = official(project)
    if not changed_sections(current, text):
        raise ActionNotAllowed("The draft is the same as the approved definition. Change something first.")
    if mentor_changes(project, draft) and basis_seen != fingerprint(current):
        raise ActionNotAllowed(
            "Your Mentor changed the approved definition while you were writing. Check the difference, then send."
        )
    previous = project.problem_submissions.order_by("-number").first()
    now = timezone.now()
    submission = ProblemSubmission.objects.create(
        project=project,
        number=(previous.number + 1) if previous else 1,
        text=text,
        basis=current,
        submitted_by=actor,
        submitted_at=now,
        request_key=request_key,
    )
    draft.state = D.SENT
    draft.revision += 1
    draft.updated_at = now
    draft.save(update_fields=["state", "revision", "updated_at"])
    ProblemVersion.objects.create(
        project=project,
        kind=K.SUBMIT,
        text=text,
        sections=changed_sections(current, text),
        actor=actor,
        created_at=now,
        updated_at=now,
        submission=submission,
    )
    record(actor, "problem.submit", submission, new={"version": submission.number})
    notify(
        [services.mentor_user(project)],
        "project.proposal",
        _sent_title(project, previous),
        related=project,
        link=services.url(project, "problem"),
    )
    return submission


def _closed_reason(submission):
    if submission is None:
        return "This version is no longer waiting. Reload the page."
    return {
        S.APPROVED: "Your Mentor has already approved this version.",
        S.RETURNED: "Your Mentor has already returned this version.",
        S.WITHDRAWN: "This version was withdrawn.",
    }.get(submission.state, "This version is no longer waiting. Reload the page.")


def _waiting_submission(project, submission_id):
    # The default order follows the project and its section. A Prime section has no branch, so that order is a
    # left join, and Postgres refuses FOR UPDATE on the nullable side of an outer join.
    rows = project.problem_submissions.select_for_update().order_by("pk")
    submission = (
        rows.filter(pk=str(submission_id or "").strip() or None).first()
        if submission_id
        else rows.filter(state=S.AWAITING).first()
    )
    if submission is None or submission.state != S.AWAITING:
        raise ActionNotAllowed(_closed_reason(submission))
    return submission


@transaction.atomic
def withdraw(actor, project, submission_id=None):
    """The Batch Leader takes a version back before the Mentor decides; it becomes the editable draft again."""
    project = services.lock_milestone_project(project)
    require(actor, "project.withdraw_proposal", project)
    submission = _waiting_submission(project, submission_id)
    now = timezone.now()
    submission.state = S.WITHDRAWN
    submission.closed_by, submission.closed_at = actor, now
    submission.save(update_fields=["state", "closed_by", "closed_at"])
    _reopen(project, _ensure_draft(project), submission.text, actor=actor, choices=submission.choices)
    ProblemVersion.objects.create(
        project=project,
        kind=K.WITHDRAW,
        text=submission.text,
        actor=actor,
        created_at=now,
        updated_at=now,
        submission=submission,
    )
    record(actor, "problem.withdraw", submission, new={"version": submission.number})
    return submission


def _close_field_proposals(project, actor, before, final, now):
    """Field-by-field proposals made before whole-document review are settled by the decision on their document."""
    for change in project.definition_changes.filter(decision=DefinitionChange.Decision.PENDING):
        used = final is not None and final.get(change.field_name) == change.proposed_value
        change.decision = DefinitionChange.Decision.APPROVED if used else DefinitionChange.Decision.REJECTED
        change.reviewed_by, change.decision_at = actor, now
        if used:
            change.previous_value = before.get(change.field_name, "")
        change.save()


def sent_text(submission):
    """The document as the Batch sees what it sent: the newest of any competing proposals."""
    text = {key: submission.text.get(key, "") for key in ORDER}
    for key, options in (submission.choices or {}).items():
        if options:
            text[key] = options[-1]["text"]
    return text


def chosen_text(submission, picks=None):
    """The submitted document with the Mentor's pick for each section that came with competing proposals."""
    text = {key: submission.text.get(key, "") for key in ORDER}
    unpicked = []
    for key, options in (submission.choices or {}).items():
        pick = (picks or {}).get(key)
        try:
            text[key] = options[int(pick)]["text"]
        except (TypeError, ValueError, IndexError):
            unpicked.append(key)
    return text, unpicked


@transaction.atomic
def decide(
    actor, project, submission_id, action, *, feedback="", edits=None, picks=None, confirmed=False, close_key=""
):
    """Approve the whole document, with any Mentor edits, or return it to the Batch with one overall comment."""
    project = services.lock_milestone_project(project)
    close_key = (close_key or "")[:64]
    if close_key:
        done = project.problem_submissions.filter(close_key=close_key).exclude(state=S.AWAITING).first()
        if done is not None:
            return done
    require(actor, "project.review_proposal", project)
    if action not in ("approve", "return"):
        raise ActionNotAllowed("Approve the proposal or return it.")
    submission = _waiting_submission(project, submission_id)
    feedback = normalize(feedback)[:4000]
    now = timezone.now()
    before = official(project)
    members = services.members(project)
    if action == "return":
        submission.state = S.RETURNED
        submission.feedback = feedback
        submission.closed_by, submission.closed_at, submission.close_key = actor, now, close_key
        submission.save(update_fields=["state", "feedback", "closed_by", "closed_at", "close_key"])
        _reopen(project, _ensure_draft(project), submission.text, choices=submission.choices)
        ProblemVersion.objects.create(
            project=project,
            kind=K.RETURN,
            text=submission.text,
            actor=actor,
            created_at=now,
            updated_at=now,
            submission=submission,
        )
        _close_field_proposals(project, actor, before, None, now)
        record(actor, "problem.return", submission, new={"version": submission.number, "feedback": feedback})
        notify(
            members,
            "project.proposal_decided",
            "Your problem definition was returned for revision",
            message=feedback,
            related=project,
            link=services.url(project, "problem"),
        )
        return submission

    proposed, unpicked = chosen_text(submission, picks)
    if unpicked:
        names = join_words([SHORT[key].lower() for key in ORDER if key in unpicked])
        raise ActionNotAllowed(f"Choose the {names} to approve first.")
    final = dict(proposed)
    for key in ORDER:
        if edits is not None and key in edits and key not in (submission.choices or {}):
            final[key] = clean(key, edits[key])
    _check_lengths(final)
    gaps = missing(final)
    if gaps:
        raise MissingSections(gaps, verb="approve it")
    rewritten = changed_sections(proposed, final)
    if rewritten and not confirmed:
        raise NeedsConfirmation(final, rewritten)
    for key in ORDER:
        setattr(project, key, final[key])
    project.save(update_fields=list(ORDER))
    submission.state = S.APPROVED
    submission.final = final
    submission.feedback = feedback
    submission.closed_by, submission.closed_at, submission.close_key = actor, now, close_key
    submission.save(update_fields=["state", "final", "feedback", "closed_by", "closed_at", "close_key"])
    draft = _ensure_draft(project)
    draft.state = D.CLOSED
    draft.revision += 1
    draft.updated_at = now
    draft.save(update_fields=["state", "revision", "updated_at"])
    ProblemDraftConflict.objects.filter(section__draft=draft).delete()
    ProblemVersion.objects.create(
        project=project,
        kind=K.APPROVE,
        text=final,
        sections=changed_sections(before, final),
        mentor_sections=rewritten,
        actor=actor,
        created_at=now,
        updated_at=now,
        submission=submission,
    )
    _close_field_proposals(project, actor, before, final, now)
    record(
        actor,
        "problem.approve",
        submission,
        old={key: before[key] for key in changed_sections(before, final)},
        new={key: final[key] for key in changed_sections(before, final)},
    )
    title = "Your problem definition was approved"
    if rewritten:
        title += f" with your Mentor's edits to the {join_words([SHORT[key].lower() for key in rewritten])}"
    notify(
        members,
        "project.proposal_decided",
        title,
        message=feedback,
        related=project,
        link=services.url(project, "problem"),
    )
    if changed_sections(before, final):
        services.tell_followers(actor, project, "discussion", "problem definition updated", "problem", told=members)
    return submission


@transaction.atomic
def define(actor, project, values):
    """The Mentor writes or edits the approved definition directly (BR-78, BR-79). Returns the sections changed."""
    project = services.lock_milestone_project(project)
    require(actor, "project.define", project)
    if project.problem_submissions.filter(state=S.AWAITING).exists():
        raise ActionNotAllowed(
            "The Batch's proposal is waiting for your decision. Edit it there before approving, or return it."
        )
    before = official(project)
    after = dict(before)
    for key in ORDER:
        if key in values and values[key] is not None:
            after[key] = clean(key, values[key])
    _check_lengths(after)
    changed = changed_sections(before, after)
    if not changed:
        return []
    for key in changed:
        setattr(project, key, after[key])
    project.save(update_fields=changed)
    now = timezone.now()
    ProblemVersion.objects.create(
        project=project, kind=K.DEFINE, text=after, sections=changed, actor=actor, created_at=now, updated_at=now
    )
    record(
        actor,
        "problem.define",
        project,
        old={key: before[key] for key in changed},
        new={key: after[key] for key in changed},
    )
    services.tell_followers(actor, project, "discussion", "problem definition updated", "problem", told=())
    return changed


# ------------------------------------------------------------------------------------- earlier field proposals


def convert_field_proposals(project_model, change_model, submission_model, version_model):
    """Turn each project's pending field proposals into one document awaiting the Mentor.

    The document is the approved text with every pending value applied, as the old "Approve all" would have done
    with one proposal per field. Two proposals for the same field are both kept for the Mentor to choose.
    Takes model classes so the data migration can pass its historical ones."""
    pending = change_model.objects.filter(decision="PENDING").order_by("project_id", "proposed_at", "id")
    by_project = {}
    for change in pending:
        by_project.setdefault(change.project_id, []).append(change)
    for project_id, changes in by_project.items():
        if submission_model.objects.filter(project_id=project_id, state="AWAITING").exists():
            continue
        project = project_model.objects.get(pk=project_id)
        current = {key: getattr(project, key) or "" for key in ORDER}
        text, choices = dict(current), {}
        for field in ORDER:
            proposals = [c for c in changes if c.field_name == field]
            if len(proposals) == 1:
                text[field] = proposals[0].proposed_value.strip()
            elif proposals:
                choices[field] = [
                    {"text": c.proposed_value.strip(), "by": c.proposed_by_id, "at": c.proposed_at.isoformat()}
                    for c in proposals
                ]
        latest = changes[-1]
        number = (
            submission_model.objects.filter(project_id=project_id)
            .order_by("-number")
            .values_list("number", flat=True)
            .first()
            or 0
        ) + 1
        submission = submission_model.objects.create(
            project_id=project_id,
            number=number,
            text=text,
            basis=current,
            choices=choices,
            submitted_by_id=latest.proposed_by_id,
            submitted_at=latest.proposed_at,
        )
        version_model.objects.create(
            project_id=project_id,
            kind="SUBMIT",
            text=text,
            sections=[key for key in ORDER if key in choices or text[key] != current[key]],
            actor_id=latest.proposed_by_id,
            created_at=latest.proposed_at,
            updated_at=latest.proposed_at,
            submission=submission,
        )
