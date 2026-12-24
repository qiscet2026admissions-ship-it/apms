"""Targeted Remind (Mentor and Head plan, phase 4).

The Head reminds one or several responsible Mentors about decisions and marks that wait on them; a Mentor
reminds one or several of their own Batches about student work that is overdue, due soon or returned.
The preview sends nothing. Confirming rechecks ownership, task state and delivery history together, then
reports what was sent, skipped inside the 24-hour rule and no longer pending. A reminder never closes the
work it is about.
"""

from dataclasses import dataclass

from django.urls import reverse

from apps.notifications import reminders

from . import overview


@dataclass
class Planned:
    recipient: object  # User
    task_key: str
    title: str
    link: str
    about: str  # what the preview says the reminder is about
    related: object = None
    duplicate: bool = False

    @property
    def token(self):
        return f"{self.recipient.pk}|{self.task_key}"


def _project_link(project, tab="milestones"):
    return reverse("projects:detail", args=[project.pk]) + f"?tab={tab}"


def head_plan(semester, faculty_ids):
    """Decisions and marks waiting on the selected Mentors, each to its current Mentor."""
    wanted = set(faculty_ids)
    out = []
    for s in overview.batch_states(semester):
        assignment = s.batch.mentor_assignment
        if s.state != overview.AWAITING or s.mentor is None or assignment.faculty_id not in wanted:
            continue
        project = s.batch.project
        where = f"{s.batch.offering} · Batch {s.batch.number}"
        submission = s.extra.get("submission")
        if submission:
            key = reminders.decision_key(submission)
            link = reverse("projects:review", args=[submission])
        else:  # a milestone with nothing to submit: the Mentor's progress check
            key = reminders.due_key(project.pk, s.milestone.definition_id, s.deadline)
            link = _project_link(project)
        out.append(Planned(s.mentor, key, f"Reminder: {s.reason}", link, f"{s.reason} · {where}", project))
    for batch, review, _evaluation in overview.overdue_evaluations(semester):
        assignment = batch.mentor_assignment
        if not assignment.active or assignment.faculty_id not in wanted:
            continue
        where = f"{batch.offering} · Batch {batch.number}"
        out.append(
            Planned(
                assignment.faculty.user,
                reminders.evaluation_key(review.pk, batch.pk),
                f"Reminder: {review} evaluation is past its deadline",
                reverse("evaluations:form", args=[review.pk, batch.pk, "mentor"]),
                f"{review} evaluation · {where}",
            )
        )
    return out


def waiting_on_mentors(states, titles, faculty=None):
    """{Mentor: {task key: (line, link)}}: every decision that waits for them, or for the one Mentor `faculty`.

    Batches of one Section waiting on the same milestone share a line. The keys are those of `head_plan`, so
    Admin's reminder and the Head's follow one 24-hour rule. Whoever has never signed in is left out: a notice
    shows inside APMS only, so they would count as reminded without seeing it.
    """
    groups = {}
    for s in states:
        if s.state != overview.AWAITING:
            continue
        project, submission = s.batch.project, s.extra.get("submission")
        definition = s.milestone.definition
        if submission:
            key, link = reminders.decision_key(submission), reverse("projects:review", args=[submission])
        else:
            key, link = reminders.due_key(project.pk, definition.pk, s.deadline), _project_link(project)
        work = f"{'Review' if submission else 'Check'} M{definition.sequence_no} {definition.name}"
        groups.setdefault((s.batch.mentor_assignment, s.batch.offering, work), []).append((s.batch, key, link))
    for title in titles:
        batch = title.project.batch
        task = (batch, reminders.proposal_key(title.pk), _project_link(title.project, "problem"))
        groups.setdefault((batch.mentor_assignment, batch.offering, "Review the project title"), []).append(task)

    bundles = {}
    for (assignment, offering, work), tasks in groups.items():
        mentor = assignment.faculty
        here = assignment.active and mentor.status == mentor.Status.ACTIVE and mentor.user.is_active
        if not here or mentor.user.last_login is None or faculty not in (None, mentor.pk):
            continue
        which = f"Batch {tasks[0][0].number}" if len(tasks) == 1 else f"{len(tasks)} Batches"
        lines = {key: (f"{work}: {which} of {offering}", link) for _, key, link in tasks}
        bundles.setdefault(mentor.user, {}).update(lines)
    return bundles


REMINDABLE = (overview.OVERDUE, overview.DUE_SOON, overview.CHANGES)


def mentor_plan(user, semester, project_ids):
    """Student work on the selected Batches of this Mentor, to each current member."""
    from apps.projects import services as projects

    wanted = set(project_ids)
    out = []
    for s in overview.batch_states(semester, mentor=user):
        project = getattr(s.batch, "project", None)
        if project is None or project.pk not in wanted or s.state not in REMINDABLE:
            continue
        submission = s.extra.get("submission")
        key = (
            reminders.changes_key(submission)
            if s.state == overview.CHANGES
            else reminders.due_key(project.pk, s.milestone.definition_id, s.deadline)
        )
        title = f"Reminder from your Mentor: {s.reason}"
        where = f"{s.batch.offering} · Batch {s.batch.number}"
        for member in projects.members(project):
            out.append(Planned(member, key, title, _project_link(project), f"{s.label}: {s.reason} · {where}", project))
    return out


def mark_duplicates(planned, now=None):
    """Flag the reminders the 24-hour rule would skip, for the preview. Sends nothing."""
    seen = reminders.recent([p.recipient.pk for p in planned], [p.task_key for p in planned], now)
    for p in planned:
        p.duplicate = (p.recipient.pk, p.task_key) in seen
    return planned


def send(planned, confirmed_tokens, notification_type, now=None):
    """Deliver the confirmed reminders that are still pending. Returns (sent, skipped, gone)."""
    current = {p.token: p for p in planned}
    sent, skipped = [], []
    gone = [t for t in confirmed_tokens if t not in current]
    for token in dict.fromkeys(confirmed_tokens):
        p = current.get(token)
        if p is None:
            continue
        ok = reminders.deliver(
            p.recipient, p.task_key, notification_type, p.title, related=p.related, link=p.link, now=now
        )
        (sent if ok else skipped).append(p)
    return sent, skipped, gone
