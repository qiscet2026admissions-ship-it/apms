"""Every document the Batch has submitted, for the Overview tab: milestones, then reviews, then final submission."""

from apps.core.permissions import can
from apps.evaluations.models import SubmissionVersion
from apps.submissions import services as final
from apps.submissions.models import FinalSubmission

from .deliverable_models import DeliverableItemOutcome, DeliverableSubmissionItem, MilestoneDecision
from .deliverables import may_read_submitted, short_day

APPROVED, ACCEPTED = ("Approved", "ok"), ("Accepted", "ok")
WAITING, RETURNED = ("Awaiting approval", "wait"), ("Changes requested", "bad")


def groups(user, project):
    """[{tag, title, rows, earlier}] with only what this person may open. Drafts are never included.

    The database is read a fixed number of times, however many versions there are.
    """
    found = _milestones(project) if may_read_submitted(user, project) else []
    if can(user, "progress.view", project):  # the rule for opening review and final files
        found += _reviews(project) + _final(project)
    return found


def _row(name, at, *, version=None, file=None, url="", feedback="", note=""):
    return {
        "name": name,
        "version": version,
        "at": at,
        "day": short_day(at),
        "file": file,
        "url": url,
        "kind": file.original_file_name.rpartition(".")[2].upper() if file else "Link",
        "feedback": feedback,  # the Mentor's words about it
        "note": note,  # the Batch's
    }


def _milestones(project):
    items = (
        DeliverableSubmissionItem.objects.filter(submission__progress__project=project)
        .select_related("file", "submission__progress__definition")
        .prefetch_related("submission__decisions", "outcomes")
        .order_by("submission__progress__definition__sequence_no", "submission__version_no", "sequence_no", "id")
    )
    milestones = {}
    for item in items:
        if item.file_id or item.url:
            milestones.setdefault(item.submission.progress, []).append(item)
    return [_milestone(progress, items) for progress, items in milestones.items()]


def _status(progress, item):
    """What the Mentor has decided about this document in the latest version."""
    if progress.is_approved:
        return APPROVED
    closed = {MilestoneDecision.Kind.RETURN, MilestoneDecision.Kind.REVOKE}
    if not any(decision.kind in closed for decision in item.submission.decisions.all()):
        return None if progress.submissions_suspended else WAITING
    said = _outcome(item)
    return ACCEPTED if said and said.outcome == DeliverableItemOutcome.Outcome.ACCEPTED else RETURNED


def _outcome(item):
    return next(reversed(item.outcomes.all()), None)  # oldest first


def _words(item):
    said = _outcome(item)
    return {"feedback": said.feedback if said else "", "note": item.note}


def _milestone(progress, items):
    """A resubmission carries every document forward, so one that did not change keeps its first version and date."""
    changes = {}  # requirement -> its different files or links, oldest first
    for item in items:
        history = changes.setdefault(item.requirement_id, [])
        if not history or (history[-1].file_id, history[-1].url) != (item.file_id, item.url):
            history.append(item)
    latest = items[-1].submission_id
    current = {item.requirement_id: item for item in items if item.submission_id == latest}
    rows, earlier = [], []
    for requirement, history in changes.items():
        documents = [
            _row(
                item.name,
                item.submission.submitted_at,
                version=item.submission.version_no,
                file=item.file,
                url=item.url,
                **_words(item),
            )
            for item in history
        ]
        if requirement in current:
            now = current[requirement]
            row = documents.pop() | _words(now) | {"status": _status(progress, now)}
            rows.append((history[-1].sequence_no, row))
        earlier += documents
    definition = progress.definition
    return {
        "tag": f"M{definition.sequence_no}",
        "title": f"Milestone {definition.sequence_no} · {definition.name}",
        "rows": [row for _, row in sorted(rows, key=lambda pair: pair[0])],
        "earlier": sorted(earlier, key=lambda row: row["at"], reverse=True),
    }


def _reviews(project):
    versions = (
        SubmissionVersion.objects.filter(submission__batch=project.batch)
        .select_related("file", "submission__document", "submission__review")
        .order_by("submission__review__number", "submission__document__order", "-version_no")
    )
    reviews, seen = {}, set()
    for version in versions:  # newest first within each document
        submission = version.submission
        review = submission.review
        group = reviews.setdefault(
            review.pk, {"tag": f"R{review.number}", "title": review.name, "rows": [], "earlier": []}
        )
        row = _row(submission.document.name, version.uploaded_at, version=version.version_no, file=version.file)
        group["earlier" if submission.pk in seen else "rows"].append(row)
        seen.add(submission.pk)
    for group in reviews.values():
        group["earlier"].sort(key=lambda row: row["at"], reverse=True)
    return list(reviews.values())


def _final(project):
    """Only what stands submitted: a returned or unsent submission may hold files nobody has submitted."""
    submission = FinalSubmission.objects.filter(project=project).first()
    if submission is None or submission.editable_by_students:
        return []
    rows = [
        _row(item.item_name, submission.submitted_at, file=held.file)
        for item, held in final.checklist(submission)
        if held is not None
    ]
    return [{"tag": "Final", "title": "Final submission", "rows": rows, "earlier": []}] if rows else []
