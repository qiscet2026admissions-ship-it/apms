"""The Admin dashboard: what waits for Admin or the Head, and the blocks below it (stuck.py has the second list)."""

import datetime
from collections import Counter

from django.db.models import Count, Q
from django.template.defaultfilters import pluralize
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Faculty, Student
from apps.accounts.models import User
from apps.achievements.outside import mentor_approval_queue, waiting_for_hod
from apps.achievements.services import queue_for
from apps.audit.models import AuditLog
from apps.batches import changes, workspace
from apps.batches.models import Batch, BatchChangeRequest, BatchConfirmation
from apps.core import roles
from apps.core.backup import list_backups
from apps.core.permissions import can
from apps.disputes.models import Challenge
from apps.evaluations.models import Evaluation
from apps.feedback import services as feedback
from apps.feedback.models import Report
from apps.results.services import readiness as result_readiness
from apps.reviews.models import Review
from apps.reviews.scheduling import section_readiness
from apps.reviews.services import review_problems
from apps.years.services import readiness, readiness_tab

from . import college, overview, progress, record_changes, stuck, tasks, viz
from .services import active_semester

BACKUP_DUE = datetime.timedelta(days=7)
MARKS_SOON = datetime.timedelta(days=30)  # a review whose marks are due this soon needs its Sections ready now
ASKED = datetime.timedelta(days=30)  # how long a Mentor's question about a student's record is kept
CHANGES = 8  # lines under Recent changes
# What a Section can lack for a review (reviews.scheduling.section_readiness), as counted on its row.
LACKS = [
    ("without sessions", ("sessions_none", "sessions_some")),
    ("without Reviewers", ("reviewers_none", "reviewers_some")),
    ("not finalised", ("formation",)),
    ("without a Mentor", ("mentor",)),
]


def context(user):
    now, semester = timezone.now(), active_semester()
    offerings = workspace.offerings_for(user)[0]
    states = overview.batch_states(semester, now) if semester else []
    owed = stuck.on_mentors(semester, states, now)
    waiting = attention(user, semester, offerings, now)
    overdue = any(row["key"] == "backup" for row in waiting)  # its row says how old the backup is
    return {
        "semester": semester,
        "totals": _totals(semester, offerings, states, now),
        "backup_age": "" if overdue else viz.backup_age(last_backup(), now),
        "waiting": waiting,
        "stuck": stuck.rows(semester, states, offerings, owed, now),
        "bars": signed_in(offerings),
        "changes": record_changes.recent(CHANGES, now),
        "offices": college.offices(offerings, now),
        "missing": college.missing(),
        "sections": college.sections(offerings, states, now),
        "mentors": college.mentors(semester, offerings, states, owed, now),
        **(_progress(semester, states, now) if semester else {}),
    }


def _progress(semester, states, now):
    return {
        "projects": progress.projects(semester),
        "milestones": progress.milestones(semester, states, now),
        "reviews": progress.reviews(semester, now),
        "coming": progress.coming_up(semester, now),
        "hours": progress.hours(semester, now),
    }


def _totals(semester, offerings, states, now):
    """[(how many, of what)] for the heading."""
    students = Student.objects.filter(status=Student.Status.ACTIVE).count()
    people = User.objects.filter(last_login__gte=now - datetime.timedelta(days=7)).count()
    counted = [
        (students, f"active student{pluralize(students)}"),
        (Faculty.objects.filter(status=Faculty.Status.ACTIVE).count(), "active faculty"),
    ]
    if semester is not None:
        titles = sum(s.titled for s in states)
        counted += [
            (len(offerings), f"Section{pluralize(len(offerings))}"),
            (len(states), f"Batch{pluralize(len(states), 'es')}"),
            (titles, f"project title{pluralize(titles)}"),
        ]
    return [*counted, (people, f"{pluralize(people, 'person,people')} signed in within 7 days")]


def last_backup():
    backups = list_backups()
    return datetime.datetime.fromtimestamp(backups[0].stat().st_mtime, tz=datetime.UTC) if backups else None


def attention(user, semester, offerings, now=None):
    """What waits for Admin or the Head: one row per problem (tasks.row), the red ones first. Updates shows the same."""
    return tasks.red_first(_problems(user, semester, offerings, now or timezone.now()))


def _moments(queryset, field):
    """That time of every record. The pk is read too, so that a distinct queryset keeps equal times."""
    return [moment for _, moment in queryset.values_list("pk", field)]


def _problems(user, semester, offerings, now):
    if not User.objects.filter(is_active=True, roles__code=roles.HEAD).exists():
        yield tasks.row("head", None, "bad", "no Head of Projects is assigned", reverse("accounts:user_list"), "Choose")
    if semester is None:
        yield tasks.row("semester", None, "bad", "no semester is active", reverse("years:list"), "Open")
    else:
        for problem in readiness(semester):
            yield tasks.row(
                f"set-up:{problem}",
                None,
                "bad",
                f"{problem[0].lower()}{problem[1:].rstrip('.')}",
                reverse("years:semester", args=[semester.pk, readiness_tab(problem)]),
                "Set up",
            )

    reasons = Counter(o.tile.reason for o in offerings if o.tile.key == "setup")
    if reasons:
        n = reasons.total()
        counted = [f"{reason} ({count})" for reason, count in sorted(reasons.items())]
        yield tasks.row(
            "setup",
            n,
            "bad",
            f"Section{pluralize(n)} with incomplete set-up",
            tasks.sections("setup"),
            "Set up",
            ", ".join(counted) if len(reasons) > 1 else next(iter(reasons)),
        )

    n = sum(o.unassigned for o in offerings)
    if n:
        # The Mentors are reminded from the row of Sections awaiting them, or from here when there is none.
        awaiting = any(o.tile.key == "awaiting" for o in offerings)
        yield tasks.row(
            "unassigned",
            n,
            "bad",
            f"student{pluralize(n)} without a Batch",
            tasks.sections("unassigned"),
            "Assign",
            remind=None if awaiting else stuck.formation_reminder(offerings, now),
        )

    if semester is not None:
        yield from _reviews(semester, now)
        yield from _records(user, semester, now)

    waiting = changes.visible_requests(user).filter(
        offering__semester__academic_year__status="ACTIVE", status=BatchChangeRequest.Status.PENDING
    )
    if asked_at := _moments(waiting, "requested_at"):
        n = len(asked_at)
        yield tasks.row(
            "changes",
            n,
            "wait",
            f"Batch change request{pluralize(n)}",
            reverse("batches:changes"),
            "Open",
            tasks.since(asked_at, now),
        )

    asked = dict(
        BatchConfirmation.objects.filter(
            offering__semester=semester, reopen_requested=True, mentor_assignment__active=True
        )
        .values_list("offering")
        .annotate(Count("pk"))
    )
    for o in offerings:
        if o.pk in asked and can(user, "batch.reopen", o):
            yield tasks.row(
                f"reopen:{o.pk}",
                1,
                "wait",
                "request to reopen Batches",
                workspace.section_url(o),
                "Open",
                f"{o}, {asked[o.pk]} of {o.mentor_count} Mentor{pluralize(o.mentor_count)} asked",
            )

    for key, queue, one, many, action in (
        ("achievements", queue_for(user), "achievement to verify", "achievements to verify", "Verify"),
        (
            "outside",
            mentor_approval_queue(user),
            "outside event with no Mentor to approve it",
            "outside events with no Mentor to approve them",
            "Open",
        ),
    ):
        if sent_at := _moments(queue, "submitted_at"):
            n = len(sent_at)
            yield tasks.row(
                key,
                n,
                "wait",
                one if n == 1 else many,
                reverse("achievements:list"),
                action,
                tasks.since(sent_at, now),
            )

    vacant = list(college.vacant_branches())
    if vacant:
        n, events = len(vacant), waiting_for_hod(vacant).count()
        yield tasks.row(
            "hod",
            n,
            "bad" if events else "wait",
            f"branch{pluralize(n, 'es')} without an HoD",
            reverse("accounts:hod_list"),
            "Appoint",
            f"{events} outside event{pluralize(events, ' waits,s wait')} for one" if events else "",
        )

    held = college.coordinators()
    years = [str(year) for year in dict.fromkeys(o.year for o in offerings) if year.pk not in held]
    if years:
        n = len(years)
        yield tasks.row(
            "coordinator",
            n,
            "wait",
            f"Year{pluralize(n)} without a coordinator",
            reverse("batches:coordinators"),
            "Assign",
            ", ".join(years),
        )

    if feedback.enabled():
        if sent_at := _moments(Report.objects.filter(status=Report.Status.OPEN), "created_at"):
            n = len(sent_at)
            yield tasks.row(
                "feedback",
                n,
                "wait",
                f"new feedback report{pluralize(n)}",
                reverse("feedback:list") + "?status=OPEN",
                "Open",
                tasks.since(sent_at, now),
            )

    made = last_backup()
    if made is None or now - made > BACKUP_DUE:
        n, text = ((now - made).days, "days since the last backup") if made else (None, "no backup has been made yet")
        yield tasks.row("backup", n, "wait", text, reverse("core:backups"), "Back up now", post=True)


def _reviews(semester, now):
    """The next review with Sections to prepare and any whose marks are due soon; then marks and results held up."""
    nearest = True
    for review in semester.reviews.exclude(status=Review.Status.COMPLETED).order_by("number"):
        due = review.evaluation_deadline
        soon = due is not None and due - now <= MARKS_SOON
        rows = (
            [r for r in section_readiness(review) if r["problems"] or not r["publication"]] if nearest or soon else []
        )
        if rows:
            nearest = False
            yield _review_row(review, rows, soon, now)
        if review.status == Review.Status.CONFIGURATION:
            continue
        n = _without_all_marks(review).count() if due is not None and due < now else 0
        if n:
            yield tasks.row(
                f"marks:{review.number}",
                n,
                "bad",
                f"Batch{pluralize(n, 'es')} without all {pluralize(n, 'its,their')} marks for {review}",
                reverse("evaluations:progress", args=[review.pk]) + "?state=pending",
                "Extend",
                f"entry closed {viz.day(due, now)}",
            )
        n = sum(not r["release"] and not r["problems"] for r in result_readiness(review))
        if n:
            yield tasks.row(
                f"results:{review.number}",
                n,
                "wait",
                f"Section{pluralize(n)} whose {review} results can be released",
                reverse("results:release") + f"?review={review.pk}",
                "Release",
            )
    yield from _issues(now)


def _review_row(review, rows, soon, now):
    n, due = len(rows), review.evaluation_deadline
    missing = [p.rstrip(".") for p in review_problems(review, named=False)] if review.is_configurable else []
    lacks = Counter(need for r in rows for need in r["needs"])
    facts = [f"marks {'closed' if due < now else 'due'} {viz.day(due, now)}"] if due else []
    facts += [f"{problem[0].lower()}{problem[1:]}" for problem in missing[:2]]
    if len(missing) > 2:
        facts.append(f"{len(missing) - 2} more to set up")
    facts += [f"{count} {words}" for words, keys in LACKS if (count := sum(lacks[key] for key in keys))]
    ready = 0 if missing else sum(not r["problems"] for r in rows)
    if 0 < ready < n:
        facts.append(f"{ready} ready to schedule")
    return tasks.row(
        f"review:{review.number}",
        n,
        "bad" if soon else "wait",
        f"Section{pluralize(n)} {'ready to schedule' if ready == n else 'to prepare'} for {review}",
        reverse("reviews:detail", args=[review.pk]) + "?tab=sections&status=needs",
        "Publish" if ready == n else "Set up",
        " · ".join(facts),
    )


def _without_all_marks(review):
    """The Batches the review's evaluation progress lists as pending."""
    kinds = [k for k, on in (("MENTOR", review.mentor_evaluates), ("REVIEWER", review.reviewer_evaluates)) if on]
    submitted = Q(
        evaluations__review=review, evaluations__status=Evaluation.Status.SUBMITTED, evaluations__kind__in=kinds
    )
    return (
        Batch.objects.filter(offering__in=review.publications.values("offering"))
        .annotate(submitted=Count("evaluations", filter=submitted))
        .filter(submitted__lt=len(kinds))
    )


def _issues(now):
    """Milestone and TRL issues hold back results; Admin or the Head sets the date by which one is settled."""
    found = Challenge.objects.filter(
        status=Challenge.Status.UNRESOLVED, review__semester__academic_year__status="ACTIVE"
    )
    dates = list(found.values_list("pk", "resolution_deadline"))
    undated = sum(date is None for _, date in dates)
    late = sum(date is not None and date < now for _, date in dates)
    if undated or late:
        n = len(dates)
        facts = [f"{undated} without a date"] if undated else []
        facts += [f"{late} past {pluralize(late, 'its,their')} date"] if late else []
        yield tasks.row(
            "issues",
            n,
            "bad",
            f"unresolved Milestone or TRL issue{pluralize(n)}",
            reverse("disputes:detail", args=[dates[0][0]]) if n == 1 else reverse("disputes:list"),
            "Set date" if undated else "Open",
            " · ".join(facts),
        )


def _records(user, semester, now):
    """Students whose record keeps them out of the Batch a Mentor wants them in (batches.changes.ask_admin)."""
    asked = {}
    entries = AuditLog.objects.filter(action_code="batch.ask_admin", created_at__gte=now - ASKED).select_related("user")
    for entry in entries:  # newest first
        asked.setdefault((entry.entity_id, entry.new_value["student"].upper()), entry)
    batches = (
        Batch.objects.filter(offering__semester=semester)
        .select_related("offering")
        .in_bulk({batch for batch, _ in asked})
    )
    for (batch, roll), entry in asked.items():
        finding = workspace.locate_student(user, batches[batch], roll, "") if batch in batches else {}
        if "action" in finding:
            yield tasks.row(
                f"record:{batch}:{roll}",
                1,
                "bad",
                "student record to check",
                finding["action"]["href"],
                finding["action"]["label"],
                f"{finding['text']} {entry.user.full_name} asked {viz.day(entry.created_at, now)}.",
            )


def signed_in(offerings):
    """Who has signed in: active students of each Year with Sections, then active faculty; the link lists the others."""
    years = dict.fromkeys(o.year for o in offerings)
    counts = {
        row["current_year"]: row
        for row in Student.objects.filter(status=Student.Status.ACTIVE, current_year__in=years)
        .order_by()
        .values("current_year")
        .annotate(total=Count("pk"), n=Count("pk", filter=Q(user__last_login__isnull=False)))
    }
    students = reverse("academics:student_list")
    bars = [
        _bar(str(year), counts[year.pk], f"{students}?year={year.pk}&status=ACTIVE&signin=never")
        for year in years
        if year.pk in counts
    ]
    faculty = Faculty.objects.filter(status=Faculty.Status.ACTIVE).aggregate(
        total=Count("pk"), n=Count("pk", filter=Q(user__last_login__isnull=False))
    )
    if faculty["total"]:
        bars.append(_bar("Faculty", faculty, reverse("academics:faculty_list") + "?status=ACTIVE&signin=never"))
    return bars


def _bar(who, count, url):
    n, total = count["n"], count["total"]
    return {"text": who, "n": n, "total": total, "share": viz.percent(n, total, 1), "url": url}
