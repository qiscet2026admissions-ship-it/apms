"""The one thing the viewer should do next on this project, for the top of the Overview tab."""

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.core.permissions import can

from . import problem, services
from .deliverable_models import MilestoneDecision
from .deliverables import short_day, work_state
from .models import MilestoneProgress
from .policies import is_assigned_mentor, is_leader, is_member
from .problem_page import standing


def step(user, project):
    """{tone, title, detail, button, url}, or None when this person has nothing to do here."""
    if is_member(user, project):  # Admin passes every permission below, so membership decides, not permission
        return _for_member(user, project) if can(user, "project.propose", project) else None
    return _for_reviewer(user, project)


def _step(tone, title, detail, button, url):
    return {"tone": tone, "title": title, "detail": detail, "button": button, "url": url}


def _open_work(project):
    """[(progress, state)] for the unapproved milestones somebody has worked on, first milestone first."""
    rows = (
        MilestoneProgress.objects.filter(project=project, status=MilestoneProgress.Status.PENDING)
        .filter(Q(submissions__isnull=False) | Q(draft__isnull=False))
        .select_related("definition")
        .order_by("definition__sequence_no")
        .distinct()
    )
    return [(row, work_state(row)) for row in rows]


def _name(progress):
    return f"M{progress.definition.sequence_no} {progress.definition.name}"


def _for_member(user, project):
    """Returned work first, then work that is ready to send, then the definition nobody has finished."""
    now = standing(project)
    brief_url = services.url(project, "problem")
    if now["stage"] == "returned":
        return _step("bad", "Problem definition returned for revision", now["latest"].feedback, "Correct", brief_url)
    work = _open_work(project) if can(user, "milestone.note", project) else []
    for state in ("changes", "resubmit", "ready"):
        for progress, found in work:
            if found == state:
                return _milestone_step(project, progress, state)
    if now["stage"] == "draft":
        return _write(user, project, now, brief_url)
    return None


def _milestone_step(project, progress, state):
    url = f"{services.url(project, 'milestones')}&milestone={progress.pk}"
    if state == "changes":
        decision = progress.milestone_decisions.filter(
            kind__in=[MilestoneDecision.Kind.RETURN, MilestoneDecision.Kind.REVOKE]
        ).last()
        return _step("bad", f"{_name(progress)} needs changes", decision.reason if decision else "", "Correct", url)
    detail = "Your corrections are saved" if state == "resubmit" else "Every required document is added"
    return _step("role", f"{_name(progress)} is ready to submit", detail, "Submit", url)


def _write(user, project, now, url):
    draft = problem.draft_text(now["draft"]) if now["draft"] else now["current"]
    gaps = problem.missing(draft)
    if not gaps:
        leader = project.batch.leader
        if is_leader(user, project):
            return _step("role", "Send the problem definition to your Mentor", "", "Send", url)
        detail = f"{leader.user.full_name}, your Batch Leader, sends it" if leader else "Your Batch has no Leader yet"
        return _step("role", "Problem definition is ready to send", detail, "Open", url)
    needed = f"Still needed: {problem.join_words([problem.SHORT[key].lower() for key in gaps])}"
    if any(draft[key] for key in problem.ORDER if key != "title"):
        return _step("role", "Finish the problem definition", needed, "Continue", url)
    return _step("role", "Write the problem definition", needed, "Start writing", url)


def _for_reviewer(user, project):
    """Whatever has waited longest for this Mentor's (or, for the definition, an Admin's) decision."""
    waiting = []
    if can(user, "project.review_proposal", project):
        sent = problem.awaiting(project)
        if sent is not None:
            waiting.append(
                (sent.submitted_at, "Problem definition is waiting for your review", services.url(project, "problem"))
            )
    if is_assigned_mentor(user, project) and can(user, "milestone.approve", project):
        for progress, state in _open_work(project):
            if state == "submitted":
                version = progress.submissions.order_by("-version_no").first()
                title = f"{_name(progress)} is waiting for your approval"
                waiting.append((version.submitted_at, title, reverse("projects:review", args=[version.pk])))
    if not waiting:
        return None
    sent_at, title, url = min(waiting)
    return _step("wait", title, f"Submitted {_ago(sent_at)}", "Review", url)


def _ago(moment):
    days = (timezone.localdate() - timezone.localdate(moment)).days
    if days < 2:
        return "today" if days < 1 else "yesterday"
    return f"{short_day(moment)}, {days} days ago"
