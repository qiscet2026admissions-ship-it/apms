"""What is stuck although nobody reported it: the rows on Admin's dashboard and the Batches they open."""

import datetime
import shutil
from collections import Counter
from typing import NamedTuple

from django.conf import settings
from django.db.models import Count, Exists, OuterRef, Q
from django.template.defaultfilters import pluralize
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Faculty, Student
from apps.accounts import refusals
from apps.accounts.models import User
from apps.batches.models import Batch, BatchMember
from apps.batches.services import left_out
from apps.core import failures, roles, scheduler
from apps.notifications import reminders
from apps.projects.models import ProblemSubmission, Project
from apps.reviews.scheduling import sections_started

from . import overview, remind, tasks, viz

LONG = datetime.timedelta(days=overview.FOLLOW_UP_DAYS)  # a decision that waited this long turns red
JOBS_LATE = datetime.timedelta(hours=2)  # they run every half hour
JOBS_WAIT = "reminders and deadline notices wait for them"
LOW_DISK = 5 * 2**30


def _can_act(student):
    """Active, switched on, and has signed in at least once."""
    return Q(
        **{
            f"{student}__status": Student.Status.ACTIVE,
            f"{student}__user__is_active": True,
            f"{student}__user__last_login__isnull": False,
        }
    )


def members_in():
    """Batch members who have signed in and could lead."""
    return BatchMember.objects.filter(_can_act("enrollment__student"))


def leader_blocked(semester):
    """Batches that cannot send a project title: only the Leader can send one, and this one cannot act.

    `other_in` says that another member has signed in and could lead instead.
    """
    return (
        Batch.objects.filter(offering__semester=semester, project__title="")
        .exclude(project__status__in=Project.CLOSED_STATUSES)
        .exclude(project__problem_submissions__state=ProblemSubmission.State.AWAITING)
        .exclude(_can_act("leader"))
        .annotate(other_in=Exists(members_in().filter(batch=OuterRef("pk"))))
    )


def why_leader(batch):
    """Why this Batch's Leader cannot send its title, in words that follow the Leader's name."""
    leader = batch.leader
    if leader is None:
        return ""
    if leader.status != Student.Status.ACTIVE:
        return f"is {leader.get_status_display()}"
    return "has never signed in" if leader.user.is_active else "cannot sign in: the account is switched off"


def titles_waiting(semester):
    """Project titles sent to a Mentor and not decided yet, the oldest first."""
    return (
        ProblemSubmission.objects.filter(
            state=ProblemSubmission.State.AWAITING, project__batch__offering__semester=semester
        )
        .exclude(project__status__in=Project.CLOSED_STATUSES)
        .select_related(
            "project__batch__mentor_assignment__faculty__user",
            *(f"project__batch__offering__{part}" for part in ("year", "branch", "section")),
        )
        .order_by("submitted_at", "pk")
    )


class OnMentors(NamedTuple):
    titles: list  # titles_waiting
    due: dict  # remind.waiting_on_mentors; empty while reminders are switched off
    told: dict  # reminders.recent for those


def on_mentors(semester, states, now=None):
    """Everything that waits on the Mentors, read once: the second list and the Mentors block both show it."""
    titles = list(titles_waiting(semester))
    due = remind.waiting_on_mentors(states, titles) if settings.APMS_TARGETED_REMINDERS else {}
    told = reminders.recent([user.pk for user in due], [key for waiting in due.values() for key in waiting], now)
    return OnMentors(titles, due, told)


def next_steps(offerings, now=None):
    """[(Section, assignment, reminder key)] for the Mentors who must act before a Section can go on.

    The same people and keys as batches.services.remind_mentors.
    """
    started = sections_started([o.pk for o in offerings if o.tile.key in ("awaiting", "unassigned")], now)
    steps = []
    for o in offerings:
        if o.pk in started:  # its Batches are locked
            continue
        if o.tile.key == "awaiting":
            steps += [(o, a, f"formation-confirm:{o.pk}") for a in o.pending_mentors]
        elif o.tile.key == "unassigned":
            steps += [(o, a, f"formation-allocate:{o.pk}") for a in o.active_mentors]
    reachable = set(
        User.objects.filter(
            pk__in={a.faculty.user_id for _, a, _ in steps},
            is_active=True,
            roles__code=roles.MENTOR,
            faculty__status=Faculty.Status.ACTIVE,
        ).values_list("pk", flat=True)
    )
    return [step for step in steps if step[1].faculty.user_id in reachable]


def formation_reminder(offerings, now=None):
    """The button that reminds the Mentors of every Section whose Batches are not finalised."""
    steps = [(a.faculty.user_id, key) for _, a, key in next_steps(offerings, now)]
    return tasks.reminder(steps, tasks.sections("pending"), "remind", now)


def rows(semester, states, offerings, owed, now):
    """One row per problem while it exists (tasks.row), the red ones first.

    `states` is overview.batch_states, `owed` is on_mentors.
    """
    found = [*_people(semester, now)]
    if semester is not None:
        found += [*_batches(semester, states, owed, now), *_sections(semester, offerings, now)]
    return tasks.red_first([*found, *_system(now)])


def _counted(counts):
    """One reason as it is; several with how many each."""
    if len(counts) == 1:
        return next(iter(counts))
    return ", ".join(f"{reason} ({n})" for reason, n in counts.items())


def _people(semester, now):
    reasons = Counter(
        sorted(refusal["reason"] for refusal in refusals.locked_out(now).values_list("refusal", flat=True))
    )
    if reasons:
        n = reasons.total()
        yield tasks.row(
            "refused",
            n,
            "bad",
            "person who could not sign in" if n == 1 else "people who could not sign in",
            reverse("accounts:user_list") + "?password=refused",
            "Phone list",
            _counted(reasons),
        )

    faculty = Faculty.objects.filter(status=Faculty.Status.ACTIVE, user__last_login__isnull=True)
    n = faculty.count()
    if n:
        theirs = Batch.objects.filter(
            offering__semester=semester, mentor_assignment__active=True, mentor_assignment__faculty__in=faculty
        )
        held = theirs.exclude(project__status__in=Project.CLOSED_STATUSES).count()
        yield tasks.row(
            "never",
            n,
            "bad" if held else "wait",
            "faculty member who has never signed in" if n == 1 else "faculty who have never signed in",
            reverse("academics:faculty_list") + "?status=ACTIVE&signin=never",
            "Phone list",
            f"{held} Batch{pluralize(held, ' is,es are')} theirs" if held else "",
        )


def _batches(semester, states, owed, now):
    unable = Q(leader__isnull=False, leader__user__last_login__isnull=True)
    found = leader_blocked(semester).aggregate(
        n=Count("pk"), never=Count("pk", filter=unable), other=Count("pk", filter=Q(other_in=True))
    )
    if n := found["n"]:
        facts = [f"{found['never']} Leader{pluralize(found['never'])} never signed in"] if found["never"] else []
        facts += [f"in {found['other']} another member has"] if found["other"] else []
        yield tasks.row(
            "leader",
            n,
            "bad",
            f"Batch{pluralize(n, 'es')} that cannot send a project title",
            _listed("leader"),
            "Open",
            " · ".join(facts),
        )

    button = tasks.reminder(
        [(mentor.pk, key) for mentor, waiting in owed.due.items() for key in waiting],
        reverse("dashboard:remind_mentors"),
        now=now,
        told=owed.told,
    )
    waiting = [s for s in states if s.state == overview.AWAITING]
    if waiting:
        n, since = len(waiting), [s.since for s in waiting]
        yield tasks.row(
            "decisions",
            n,
            "bad" if now - min(since) >= LONG else "wait",
            f"Batch{pluralize(n, 'es')} waiting for {pluralize(n, 'its,their')} Mentor's decision",
            _listed("awaiting"),
            "Open",
            f"{_milestones(waiting)} · {tasks.since(since, now)}",
            remind=button,
        )
    if owed.titles:
        n, since = len(owed.titles), [title.submitted_at for title in owed.titles]
        yield tasks.row(
            "title",
            n,
            "bad" if now - min(since) >= LONG else "wait",
            f"project title{pluralize(n)} waiting for a Mentor",
            _listed("title"),
            "Open",
            tasks.since(since, now),
            remind=None if waiting else button,  # one button reminds of both
        )

    late = [s for s in states if s.state == overview.OVERDUE]
    if late:
        n = len(late)
        yield tasks.row(
            "overdue",
            n,
            "wait",
            f"Batch{pluralize(n, 'es')} that sent nothing by the deadline",
            _listed("overdue"),
            "Open",
            _milestones(late),
        )


def _milestones(states):
    definitions = sorted((s.milestone.definition for s in states), key=lambda d: d.sequence_no)
    return _counted(Counter(f"M{d.sequence_no} {d.name}" for d in definitions))


def _listed(state):
    return reverse("dashboard:head_batches") + f"?state={state}"


def _sections(semester, offerings, now):
    open_ = [o for o in offerings if o.tile.key == "awaiting"]
    if open_:
        n = len(open_)
        yield tasks.row(
            "formation",
            n,
            "wait",
            f"Section{pluralize(n)} whose Mentors have not finalised {pluralize(n, 'its,their')} Batches",
            tasks.sections("awaiting"),
            "Open",
            remind=formation_reminder(offerings, now),
        )

    n = left_out(semester).count()
    if n:
        yield tasks.row(
            "left",
            n,
            "bad",
            f"student{pluralize(n)} in no Batch of a finalised Section",
            reverse("academics:student_list") + "?year=&status=ACTIVE&missing=batch",
            "Open",
        )


def _system(now):
    errors = failures.recent(now)
    n = errors.count()
    if n:
        last = errors.order_by("-created_at", "-pk").first()
        yield tasks.row(
            "failed",
            n,
            "bad",
            f"page error{pluralize(n)} in the last {failures.DAYS} days",
            f"{reverse('audit:log')}?action={failures.CODE}&from={failures.first_day(now)}",
            "Audit log",
            f"the last on {last.new_value['page']}, {viz.day(last.created_at, now)}",
        )

    ran = scheduler.last_run()
    if ran is None:
        yield tasks.row("jobs", None, "wait", "the automatic jobs have never run", "", "", JOBS_WAIT)
    elif now - ran > JOBS_LATE:
        when = timezone.localtime(ran)
        yield tasks.row(
            "jobs",
            None,
            "bad",
            "the automatic jobs have stopped",
            "",
            "",
            f"last run {viz.day(when, now)} at {when:%H:%M}; {JOBS_WAIT}",
        )

    free = shutil.disk_usage(settings.BASE_DIR).free
    if free < LOW_DISK:
        yield tasks.row(
            "disk",
            None,
            "bad",
            f"only {free / 2**30:.1f} GB of disk space left",
            "",
            "",
            "uploads and backups fail when the disk is full",
        )
