"""Project → Problem: what the similarity panel shows each viewer (analysis/project-idea-similarity-plan.md).

The Batch's students get the count and percentage only. The Batch's Mentor, the Head of Projects and Admin also get the
matching Batches, and each row holds only what that viewer may already read elsewhere: the definition itself, or just
the title the Project Titles report publishes, or neither. Pages read stored results; no model is asked here.
"""

import datetime
import math

from django.conf import settings
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.batches.models import Batch
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, decide
from apps.reviews.models import ReviewSession, SessionBatch

from . import problem, similarity, similarity_worker
from .models import SimilarityText
from .policies import is_own_mentor

STAFF, MEMBER = "staff", "member"
KINDS = {similarity.PROPOSED: "Proposed", similarity.APPROVED: "Approved"}
STATUS = {
    frozenset({similarity.APPROVED}): "Approved",
    frozenset({similarity.PROPOSED}): "Pending",
    frozenset({similarity.APPROVED, similarity.PROPOSED}): "Approved and pending",
}
DOT = {  # the colour beside each matching Batch; its words say the same
    frozenset({similarity.APPROVED}): "approved",
    frozenset({similarity.PROPOSED}): "pending",
    frozenset({similarity.APPROVED, similarity.PROPOSED}): "both",
}
RING = 2 * math.pi * 28  # the ring's length: radius 28 in a 72-unit square
RING_LEAST = 3.0  # one match among a thousand Batches still shows as a sliver
POLL = 10  # seconds between looks while a stored check is running
PREVIEW_POLL = 2  # previews go first, one request every few seconds


def enabled():
    return settings.APMS_SIMILARITY_ENABLED


def audience(user, project):
    """STAFF, MEMBER or None: what this viewer may see of the project's similar ideas."""
    if not enabled():
        return None
    if can(user, "project.similar_ideas", project):
        return STAFF
    if can(user, "project.similarity_count", project):
        return MEMBER
    return None


def require_audience(user, project):
    who = audience(user, project)
    if who is None:
        action = "project.similarity_count" if user.has_role(roles.STUDENT) else "project.similar_ideas"
        raise ActionNotAllowed(decide(user, action, project).reason or "You cannot see similar ideas for this Batch.")
    return who


def kinds(project):
    """The project's versions there are to check, the proposed one first."""
    found = []
    if problem.awaiting(project) is not None:
        found.append(similarity.PROPOSED)
    if problem.has_text(problem.official(project)):
        found.append(similarity.APPROVED)
    return found


# -- the sentences


def _batches(n):
    return f"{n} other Batch" if n == 1 else f"{n} other Batches"


def _clock(moment):
    when = timezone.localtime(datetime.datetime.fromtimestamp(moment, tz=datetime.UTC))
    return when.strftime("%I:%M %p").lstrip("0")


def say(result):
    """(line, note): the result in words. An unfinished or failed check never reads as a rate."""
    state = result.state
    if state == "counted":
        return " ".join(_count_words(result)), ""
    if state == "none":
        return "No other complete ideas to compare yet", ""
    if state == "incomplete":
        missing = problem.join_words([problem.LABELS[key].lower() for key in result.missing])
        return f"Add the {missing} to check this idea", ""
    if state == "vague":
        return "Too general to compare", "Say who it is for, what problem it solves and what it will achieve."
    if state == "failed":
        return "Check unavailable", ""
    worker = similarity_worker.get()
    if worker is not None and worker.paused():
        if worker.limited:
            return "Checking…", f"Resumes at {_clock(worker.paused_until)}."
        return "Check unavailable", f"Trying again at {_clock(worker.paused_until)}."
    if result.total and result.done < result.total:
        return "Checking…", f"{result.done} of {result.total} other ideas read."
    return "Checking…", ""


def _count_words(result):
    """(lead, rest): a finished count in words; the lead stands out beside the ring."""
    if result.count:
        noun = "other Batch" if result.others == 1 else "other Batches"
        return f"{result.count} of {result.others}", f"{noun} {'has' if result.count == 1 else 'have'} this idea"
    return "No clear matches", f"among {_batches(result.others)}"


def ring(result):
    """A finished count drawn: a ring that fills with its share of the other Batches, the count inside and its words
    beside. Its label gives the share as a rate. None while there is no count to draw."""
    if result.state != "counted":
        return None
    share = result.count / result.others if result.others else 0
    arc = min(RING, max(RING_LEAST, RING * share)) if result.count else 0
    lead, rest = _count_words(result)
    return {
        "count": result.count,
        "digits": len(str(result.count)),
        "arc": f"{arc:.1f}" if arc else "",
        "label": f"{result.percent} of the other Batches",
        "lead": lead,
        "rest": rest,
    }


def _polls(result):
    worker = similarity_worker.get()
    return result.state == "checking" and not (worker is not None and worker.paused())


# -- the matching Batches, as this viewer may see them


def shared_venues(batch_id, other_ids):
    """{other Batch id: "Review N"} where both Batches sit the same review in the same venue, as the published schedules
    show it. Cancelled sessions and the Batches' own rooms play no part."""
    sessions = SessionBatch.objects.filter(
        session__status__in=(ReviewSession.Status.SCHEDULED, ReviewSession.Status.COMPLETED),
        session__review__publications__offering=F("session__offering"),
    )
    mine = set(sessions.filter(batch_id=batch_id).values_list("session__review_id", "session__venue_id"))
    if not mine:
        return {}
    found = {}
    theirs = sessions.filter(batch_id__in=other_ids).values_list(
        "batch_id", "session__review_id", "session__venue_id", "session__review__number"
    )
    for other, review, venue, number in theirs.order_by("session__review__number"):
        if (review, venue) in mine:
            found.setdefault(other, f"Review {number}")
    return found


def _reason(lines):
    need, users = (lines or {}).get("need", ""), (lines or {}).get("users", "")
    if not need or need == "not stated":
        return ""
    reason = need[:1].upper() + need[1:]
    return f"{reason}, for {users}." if users and users != "not stated" else f"{reason}."


def rows(user, project, result):
    """The matching Batches for staff: a shared review venue first, then the closest match."""
    if not result.matches:
        return []
    batches = Batch.objects.select_related(
        "offering__year", "offering__branch", "offering__section", "mentor_assignment__faculty__user", "project"
    ).in_bulk([m.batch_id for m in result.matches])
    venues = shared_venues(project.batch_id, list(batches))
    digests = {v.digest for m in result.matches for v in m.versions.values()}
    lines = dict(
        SimilarityText.objects.filter(semester=project.semester, digest__in=digests).values_list("digest", "lines")
    )
    titles = can(user, "report.project_titles")
    out = []
    for match in result.matches:
        batch = batches[match.batch_id]
        other = batch.project
        approved = match.versions.get(similarity.APPROVED)
        pending = match.versions.get(similarity.PROPOSED)
        # Who may read each version: the definition as the project page shows it, and a waiting version only to its
        # Batch's own Mentor and Admin, as on the Problem tab. An approved title never stands in for a pending idea.
        read_approved = approved is not None and can(user, "project.view", other)
        read_pending = pending is not None and (user.has_role(roles.ADMIN) or is_own_mentor(user, other))
        readable = approved if read_approved else pending if read_pending else None
        if approved is not None and (read_approved or titles):
            title = approved.fields["title"]
        elif read_pending:
            title = pending.fields["title"]
        else:
            title = ""
        out.append(
            {
                "batch": str(batch),
                "mentor": batch.mentor_assignment.faculty.user.full_name,
                "status": STATUS[frozenset(match.kinds)],
                "dot": DOT[frozenset(match.kinds)],
                "venue": venues.get(batch.pk, ""),
                "title": title,
                "reason": _reason(lines.get(readable.digest)) if readable is not None else "",
                "link": f"{reverse('projects:detail', args=[other.pk])}?tab=problem" if readable is not None else "",
                "contact": pending is not None and approved is None and not read_pending,
            }
        )
    out.sort(key=lambda row: not row["venue"])  # stable: by match strength within each group
    return out


# -- what the page and the panel's requests render


def panel(user, project, kind=None, *, who=None):
    """The panel for one of the project's versions; None when the Batch has no version to check yet."""
    who = who or audience(user, project)
    available = kinds(project)
    if who is None or not available:
        return None
    kind = kind if kind in available else available[0]
    result = similarity.result(project, kind)
    worker = similarity_worker.get()
    if worker is not None and result.state == "checking":
        worker.kick()
    line, note = say(result)
    url = reverse("projects:similar", args=[project.pk])
    return {
        "kind": kind,
        "kinds": [{"key": k, "label": KINDS[k], "url": f"{url}?kind={k}", "current": k == kind} for k in available],
        "line": line,
        "note": note,
        "state": result.state,
        "retry": result.state == "failed",
        "retry_url": reverse("projects:similar_retry", args=[project.pk]),
        "url": f"{url}?kind={kind}",
        "poll": POLL if _polls(result) else 0,
        "ring": ring(result),
        "rows": rows(user, project, result) if who == STAFF else [],
    }


def check_source(user, project, pd):
    """Which unsaved text this viewer can check on this page: the Batch's draft, the Mentor's direct definition or the
    Mentor's edits to a waiting version; None when there is none they may edit."""
    if not enabled() or audience(user, project) is None:
        return None
    if pd["mode"] == "edit" and pd["may"]["edit"]:
        return "draft"
    if pd["mode"] == "define" and pd["may"]["define"]:
        return "define"
    if pd["mode"] == "review" and pd.get("editing") and pd["may"]["review"] and not pd.get("confirm"):
        return "review"
    return None


SHOWN_IN = {"edit", "submitted", "approved", "official", "review", "define"}  # not an old version or the draft preview


def for_page(request, project, pd):
    """What the Problem tab shows: the panel, and the source of Check similarity."""
    if not enabled():
        return None
    who = audience(request.user, project)
    if who is None:
        return None
    return {
        "panel": panel(request.user, project, request.GET.get("similar"), who=who) if pd["mode"] in SHOWN_IN else None,
        "check": check_source(request.user, project, pd),
        "check_url": reverse("projects:similar_check", args=[project.pk]),
    }


def _clean(values, base):
    return {key: problem.clean(key, values[key]) if key in values else base.get(key, "") for key in problem.ORDER}


def preview_fields(user, project, data):
    """The unsaved text to check, as saving it would store it; None when this viewer may not edit that text."""
    source = data.get("source")
    if source == "draft" and can(user, "project.propose", project):
        draft = problem.draft_of(project)
        base = problem.draft_text(draft) if draft is not None else problem.official(project)
        return _clean({key: data[key] for key in problem.ORDER if key in data}, base)
    if source == "define" and can(user, "project.define", project):
        return _clean({key: data[key] for key in problem.ORDER if key in data}, problem.official(project))
    if source == "review" and can(user, "project.review_proposal", project):
        waiting = problem.awaiting(project)
        if waiting is None:
            return None
        picks = {key: data[f"pick-{key}"] for key in problem.ORDER if data.get(f"pick-{key}", "") != ""}
        text, unpicked = problem.chosen_text(waiting, picks)
        sent = problem.sent_text(waiting)
        text.update({key: sent[key] for key in unpicked})  # not chosen yet: the newest, as the Batch sees it
        if data.get("editing") == "1":
            choices = waiting.choices or {}
            edits = {key: data[f"edit-{key}"] for key in problem.ORDER if f"edit-{key}" in data and key not in choices}
            text = _clean(edits, text)
        return text
    return None


def may_check(user, project):
    return any(
        can(user, action, project) for action in ("project.propose", "project.define", "project.review_proposal")
    )


def preview(project, found):
    """The private check as its owner sees it: the count only, for staff as for students."""
    result = found.result or similarity.Result("checking", similarity.PREVIEW)  # not picked up yet
    line, note = say(result)
    return {
        "token": found.token,
        "line": line,
        "note": note,
        "url": reverse("projects:similar_preview", args=[project.pk, found.token]),
        "poll": PREVIEW_POLL if _polls(result) else 0,
        "ring": ring(result),
    }
