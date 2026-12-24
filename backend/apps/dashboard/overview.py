"""The Head's institution overview and Mentor monitoring (Mentor and Head dashboard plan, phase 3).

One status per active Batch, from its first pending active milestone and the first rule that applies:

    Blocked            an unresolved milestone/TRL issue, or the milestone's submissions are suspended
    Awaiting Mentor    the current formal version waits for a decision (paused time excluded), or a milestone
                       with nothing to submit has passed its deadline and needs the Mentor's progress check
    Changes requested  the Mentor returned the work; keeps that detail state until the Batch resubmits
    Overdue            nothing submitted after the effective deadline (a saved draft never counts)
    Due soon           the effective deadline is within the Updates window (48 hours)
    On track           nothing is due

Completed and closed Batches are counted apart from active ones. Every count is of distinct Batch ids,
and every query here runs once for the whole semester, never once per Batch, Section or Mentor.
"""

import datetime
from dataclasses import dataclass, field

from django.db.models import Count, Max
from django.utils import timezone

from apps.batches.models import Batch, MentorAssignment, SectionOffering
from apps.disputes.models import Challenge
from apps.projects.deliverable_models import DeliverableSubmission, MilestoneDecision
from apps.projects.models import DeadlineExtension, MilestoneProgress, ProgressLog
from apps.projects.services import instant_from_parts

BLOCKED, AWAITING, CHANGES, OVERDUE, DUE_SOON, ON_TRACK, CLOSED = (
    "blocked",
    "awaiting",
    "changes",
    "overdue",
    "due_soon",
    "on_track",
    "closed",
)
LABELS = {
    BLOCKED: "Blocked",
    AWAITING: "Awaiting Mentor",
    CHANGES: "Changes requested",
    OVERDUE: "Overdue",
    DUE_SOON: "Due soon",
    ON_TRACK: "On track",
    CLOSED: "Closed",
}
SOON = datetime.timedelta(hours=48)
FOLLOW_UP_DAYS = 7  # a decision still waiting at seven active days becomes the Head's follow-up


@dataclass
class BatchState:
    batch: Batch
    state: str
    reason: str = ""
    since: datetime.datetime | None = None  # when the decision started waiting, paused time removed
    deadline: datetime.datetime | None = None
    milestone: MilestoneProgress | None = None
    extra: dict = field(default_factory=dict)

    @property
    def label(self):
        return LABELS[self.state]

    @property
    def mentor(self):
        assignment = self.batch.mentor_assignment
        return assignment.faculty.user if assignment and assignment.active else None

    @property
    def titled(self):
        project = getattr(self.batch, "project", None)
        return project is not None and bool(project.title.strip())

    @property
    def wait_days(self):
        return (timezone.now() - self.since).days if self.since else None


def _batches(semester, mentor=None, batch_ids=None):
    qs = Batch.objects.filter(offering__semester=semester)
    if batch_ids is not None:  # a caller's permitted Batches only (HoD scope)
        qs = qs.filter(pk__in=batch_ids)
    if mentor is not None:  # one Mentor's current Batches
        qs = qs.filter(mentor_assignment__active=True, mentor_assignment__faculty__user=mentor)
    return list(
        qs
        .select_related(
            "project",
            "offering__year",
            "offering__branch",
            "offering__section",
            "mentor_assignment__faculty__user",
        )
        .order_by("offering__year__year_number", "offering__branch__code", "offering__section__code", "number")
    )


def _current_milestones(semester, projects):
    """{project pk: the first pending active milestone}, including rows not created yet."""
    pending = MilestoneProgress.Status.PENDING
    definitions = list(
        semester.milestones.filter(active=True).annotate(required=Count("requirements")).order_by("sequence_no")
    )
    for definition in definitions:
        definition.semester = semester
    # A thousand Batches with 18 milestones each: ids and statuses first, then only the current rows. Unsorted: the
    # model's order joins eight tables, and here each record is looked up by its Batch.
    recorded = {
        (project_id, definition_id): (pk, status)
        for pk, project_id, definition_id, status in MilestoneProgress.objects.filter(
            project__in=projects, definition__in=definitions
        )
        .order_by()
        .values_list("pk", "project_id", "definition_id", "status")
    }
    extensions = {}
    for ext in DeadlineExtension.objects.filter(definition__semester=semester):
        extensions.setdefault((ext.definition_id, ext.project_id), ext.new_deadline)
    current, saved = {}, {}
    for project in projects:
        for definition in definitions:
            pk, status = recorded.get((project.pk, definition.pk), (None, pending))
            if status != pending:
                continue
            if pk is not None:
                saved[pk] = definition
            else:
                ext = extensions.get((definition.pk, project.pk), extensions.get((definition.pk, None)))
                current[project.pk] = MilestoneProgress(
                    project=project,
                    definition=definition,
                    effective_deadline=instant_from_parts(definition, project, ext),
                )
            break
    for row in MilestoneProgress.objects.filter(pk__in=saved).order_by():
        row.definition = saved[row.pk]
        current[row.project_id] = row
    return current, {d.pk: d.required > 0 for d in definitions}


def batch_states(semester, now=None, mentor=None, batch_ids=None):
    """[BatchState] for every Batch of the semester (or one Mentor's), in Year, Branch, Section and Batch order.

    Each active Batch also carries extra["flags"]: every rule that applies, not only the first, so a
    list that shows several reasons per Batch (the HoD's) uses the same rules as the single status.
    """
    now = now or timezone.now()
    batches = _batches(semester, mentor, batch_ids)
    projects = [b.project for b in batches if hasattr(b, "project")]
    active = [p for p in projects if not p.is_closed]
    issues = set(
        Challenge.objects.filter(project__in=active, status=Challenge.Status.UNRESOLVED).values_list(
            "project_id", flat=True
        )
    )
    current, needs_files = _current_milestones(semester, active)
    saved = [m.pk for m in current.values() if m.pk]
    latest = {}
    for sub in DeliverableSubmission.objects.filter(progress_id__in=saved).order_by("progress_id", "-version_no"):
        latest.setdefault(sub.progress_id, sub)
    undone = set(
        MilestoneDecision.objects.filter(
            submission__in=list(latest.values()), kind__in=[MilestoneDecision.Kind.RETURN, MilestoneDecision.Kind.REVOKE]
        ).values_list("submission_id", "kind")
    )
    returned = {pk for pk, kind in undone if kind == MilestoneDecision.Kind.RETURN}
    withdrawn = {pk for pk, _ in undone}
    out = []
    for batch in batches:
        project = getattr(batch, "project", None)
        if project is None:
            out.append(BatchState(batch, ON_TRACK, "No project yet"))
            continue
        if project.is_closed:
            out.append(BatchState(batch, CLOSED, project.get_status_display()))
            continue
        milestone = current.get(project.pk)
        name = f"M{milestone.definition.sequence_no} {milestone.definition.name}" if milestone else ""
        deadline = milestone.effective_deadline if milestone else None
        sub = latest.get(milestone.pk) if milestone and milestone.pk else None
        flags = _flags(project, milestone, sub, deadline, now, issues, needs_files, withdrawn, returned)
        if project.pk in issues:
            out.append(BatchState(batch, BLOCKED, "Open milestone/TRL issue", milestone=milestone))
        elif milestone and milestone.submissions_suspended:
            out.append(BatchState(batch, BLOCKED, f"{name}: submissions suspended", milestone=milestone))
        elif sub is not None and sub.pk not in withdrawn:
            since = sub.submitted_at + datetime.timedelta(seconds=sub.paused_seconds or 0)
            out.append(
                BatchState(
                    batch, AWAITING, f"{name}: V{sub.version_no} to review", since, deadline, milestone,
                    {"submission": sub.pk},
                )
            )
        elif milestone and not needs_files.get(milestone.definition_id) and deadline and deadline < now:
            out.append(BatchState(batch, AWAITING, f"{name}: progress check", deadline, deadline, milestone))
        elif sub is not None and sub.pk in returned:
            out.append(
                BatchState(
                    batch, CHANGES, f"{name}: returned for changes", deadline=deadline, milestone=milestone,
                    extra={"submission": sub.pk},
                )
            )
        elif milestone and needs_files.get(milestone.definition_id) and deadline and deadline < now:
            out.append(BatchState(batch, OVERDUE, f"{name}: not submitted", deadline=deadline, milestone=milestone))
        elif milestone and deadline and deadline <= now + SOON:
            out.append(BatchState(batch, DUE_SOON, f"{name}", deadline=deadline, milestone=milestone))
        else:
            out.append(BatchState(batch, ON_TRACK, name, deadline=deadline, milestone=milestone))
        out[-1].extra["flags"] = flags
    return out


def _flags(project, milestone, sub, deadline, now, issues, needs_files, withdrawn, returned):
    """Every status rule that applies to one active Batch (the single status keeps the first)."""
    files = bool(milestone and needs_files.get(milestone.definition_id))
    blocked = []
    if project.pk in issues:
        blocked.append("Open milestone/TRL issue")
    if milestone and milestone.submissions_suspended:
        blocked.append("Submissions suspended")
    since = None
    if sub is not None and sub.pk not in withdrawn:
        since = sub.submitted_at + datetime.timedelta(seconds=sub.paused_seconds or 0)
    elif milestone and not files and deadline and deadline < now:
        since = deadline
    unsent = sub is None or (sub.pk in withdrawn and sub.pk not in returned)  # a revoked version counts as unsent
    late = files and deadline is not None and deadline < now and unsent
    return {"blocked": blocked, "awaiting_since": since, "overdue": late}


def awaiting_formation(semester):
    """Sections with a Mentor whose Batches are not formed yet: shown, but never counted as Batches."""
    return list(
        SectionOffering.objects.filter(semester=semester, formation_status=SectionOffering.Status.OPEN)
        .filter(mentor_assignments__active=True, batches__isnull=True)
        .distinct()
        .select_related("year", "branch", "section")
    )


def overdue_evaluations(semester, now=None, batch_ids=None):
    """[(batch, review, evaluation or None)] for Mentor evaluations past their effective deadline.

    Only published Sections whose Batch session has started count; a Reviewer's marks are never
    counted against the Mentor, and a reopened evaluation runs to its reopen date.
    """
    from apps.evaluations.models import Evaluation
    from apps.reviews.models import Review, SessionBatch

    now = now or timezone.now()
    reviews = [
        r
        for r in semester.reviews.exclude(status__in=[Review.Status.CONFIGURATION, Review.Status.COMPLETED])
        if r.mentor_evaluates
    ]
    if not reviews:
        return []
    published = {
        (r.pk, offering_id) for r in reviews for offering_id in r.publications.values_list("offering_id", flat=True)
    }
    started = {}
    for review_id, batch_id, day, start in SessionBatch.objects.filter(
        session__review__in=reviews, session__status="SCHEDULED"
    ).values_list("session__review_id", "batch_id", "session__date", "session__start_time"):
        at = timezone.make_aware(datetime.datetime.combine(day, start))
        key = (review_id, batch_id)
        started[key] = min(at, started.get(key, at))
    evaluations = {
        (e.review_id, e.batch_id): e
        for e in Evaluation.objects.filter(review__in=reviews, kind="MENTOR").only(
            "pk", "review_id", "batch_id", "status", "reopened_until", "evaluator_id"
        )
    }
    out = []
    batches = Batch.objects.filter(offering__semester=semester)
    if batch_ids is not None:
        batches = batches.filter(pk__in=batch_ids)
    for batch in batches.select_related(
        "offering__year", "offering__branch", "offering__section", "mentor_assignment__faculty__user"
    ):
        for review in reviews:
            if (review.pk, batch.offering_id) not in published:
                continue
            at = started.get((review.pk, batch.pk))
            if at is None or at > now:  # no session yet, or a future one: nothing can be marked
                continue
            evaluation = evaluations.get((review.pk, batch.pk))
            if evaluation is not None and evaluation.status == "SUBMITTED":
                continue
            due = evaluation.reopened_until if evaluation and evaluation.status == "REOPENED" else review.evaluation_deadline
            if due and due < now:
                out.append((batch, review, evaluation))
    return out


def overview(semester, now=None):
    """The top counts; each opens the matching Batches (see filtered())."""
    states = batch_states(semester, now)
    active = [s for s in states if s.state != CLOSED]
    late_marks = overdue_evaluations(semester, now)
    return {
        "states": states,
        "batches": len(states),
        "active": len(active),
        "closed": len(states) - len(active),
        "overdue": sum(1 for s in active if s.state == OVERDUE),
        "awaiting": sum(1 for s in active if s.state == AWAITING),
        "blocked": sum(1 for s in active if s.state == BLOCKED),
        "late_marks": len(late_marks),
        "late_mark_rows": late_marks,
        "unformed": awaiting_formation(semester),
    }


def mentor_rows(semester, states, late_marks, *, year=None, branch=None):
    """One row per current Mentor (faculty identity), counted within the year and branch filters.

    A Mentor with two Sections in scope gets one combined row. The last entry is shown per Batch in the
    detail list, because a Mentor's newest entry can hide an older gap.
    """
    def in_scope(offering):
        if branch == "prime":
            return (year is None or offering.year_id == year) and offering.branch_id is None
        return (year is None or offering.year_id == year) and (branch is None or offering.branch_id == branch)

    rows = {}
    assignments = MentorAssignment.objects.filter(offering__semester=semester, active=True).select_related(
        "faculty__user", "offering"
    )
    for assignment in assignments:
        if in_scope(assignment.offering):
            rows.setdefault(
                assignment.faculty_id,
                {"faculty": assignment.faculty, "batches": 0, "awaiting": 0, "late_marks": 0, "last_hour": None},
            )
    projects = []
    for s in states:
        mentor = s.batch.mentor_assignment
        if not mentor or not mentor.active or not in_scope(s.batch.offering) or mentor.faculty_id not in rows:
            continue
        row = rows[mentor.faculty_id]
        row["batches"] += 1
        row["awaiting"] += s.state == AWAITING
        if hasattr(s.batch, "project"):
            projects.append(s.batch.project.pk)
    for batch, _review, _evaluation in late_marks:
        mentor = batch.mentor_assignment
        if mentor and mentor.active and mentor.faculty_id in rows and in_scope(batch.offering):
            rows[mentor.faculty_id]["late_marks"] += 1
    for faculty_id, last in (  # entries this Mentor wrote on the Batches in scope
        ProgressLog.objects.visible().filter(project_id__in=projects).values_list("mentor_id").annotate(last=Max("created_at"))
    ):
        if faculty_id in rows:
            rows[faculty_id]["last_hour"] = last
    return sorted(rows.values(), key=lambda r: r["faculty"].user.full_name)

