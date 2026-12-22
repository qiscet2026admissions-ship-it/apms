"""What each role sees first after signing in (Interface §6–§10, UC-01).

Every list here links to the page where the work is done; nothing is changed
from the dashboard itself.
"""

import datetime
from itertools import groupby

from django.core.paginator import Paginator
from django.db.models import Count, F, Max, Q
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Faculty, Student, offering_sort_key, roman
from apps.academics.services import optional_project_year
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.batches.models import Batch, BatchConfirmation, BatchMember, MentorAssignment, SectionOffering
from apps.batches.services import cohorts
from apps.core import roles
from apps.core.backup import list_backups
from apps.disputes.models import Challenge
from apps.evaluations.models import Evaluation
from apps.evaluations.services import missing_documents, my_worklist, submissions_for
from apps.notifications.models import Notification
from apps.projects.models import ProblemSubmission, Project
from apps.projects.services import latest_project_hour, milestone_rows, progress_summaries, summarize_progress
from apps.resources.services import latest_for_dashboard
from apps.results import services as results
from apps.reviews.models import Review, ReviewerAssignment, ReviewSession, SessionBatch
from apps.reviews.scheduling import reviewer_for
from apps.submissions.models import FinalSubmission
from apps.years.models import AcademicYear, SemesterProject

from . import viz

UPCOMING_DAYS = 14


def active_semester():
    return (
        SemesterProject.objects.filter(status=SemesterProject.Status.ACTIVE, academic_year__status="ACTIVE")
        .select_related("academic_year")
        .first()
    )


def _achievements(user, scope):
    from apps.achievements import services as achievements  # achievements imports this module
    from apps.achievements.models import Achievement

    queryset = {
        "all": Achievement.objects.all,
        "mentor": lambda: achievements.mentor_scope(user),
        "own": lambda: Achievement.objects.filter(students__user=user),
    }[scope]()
    return achievements.dashboard_block(user, achievements.visible_project_records(user, queryset))


def _item(text, link, level="warning"):
    return {"text": text, "link": link, "level": level}


def _stat(label, value, link=None, level=""):
    """One dashboard tile; counts are shown with thousands separators (2,375)."""
    tile = {"label": label, "value": value, "display": f"{value:,}" if isinstance(value, int) else value}
    if link:
        tile["link"] = link
    if level:
        tile["level"] = level
    return tile


def _plural(n, word, plural=None):
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def _not_released(qs):
    """Sessions whose Section's results for that review are not out yet (a released Section has no review to come)."""
    from django.db.models import Exists, OuterRef

    from apps.results.models import ResultRelease

    return qs.exclude(
        Exists(ResultRelease.objects.filter(review=OuterRef("review"), offering=OuterRef("offering")))
    )


def _upcoming_sessions(qs):
    today = timezone.localdate()
    return (
        qs.filter(
            status=ReviewSession.Status.SCHEDULED, date__gte=today, date__lte=today + datetime.timedelta(UPCOMING_DAYS)
        )
        .exclude(review__status=Review.Status.COMPLETED)  # nothing left to attend (T-16)
        .exclude(pk__in=qs.exclude(pk__in=_not_released(qs)).values("pk"))  # results already out
        .select_related("review", "venue", "offering__year", "offering__branch", "offering__section")
        .prefetch_related("batches")
        .order_by("date", "start_time")
        .distinct()
    )


# ------------------------------------------------------------------ Admin


def admin(user):
    head = User.objects.filter(userrole__role__code=roles.HEAD, is_active=True).first()
    backups = list_backups()
    last_backup = datetime.datetime.fromtimestamp(backups[0].stat().st_mtime, tz=datetime.UTC) if backups else None
    attention = []
    waiting = User.objects.filter(is_active=True, must_change_password=True).count()
    if waiting:
        attention.append(
            _item(
                f"{_plural(waiting, 'user')} still on the default password.",
                reverse("accounts:user_list") + "?password=default",
                "info",
            )
        )
    from apps.achievements.services import queue_for  # achievements imports this module

    pending = queue_for(user).count()  # achievements with no active Mentor come to the Admin
    if pending:
        verb = "is" if pending == 1 else "are"
        attention.append(
            _item(
                f"{_plural(pending, 'achievement')} {verb} waiting for verification.",
                reverse("achievements:list"),
            )
        )
    from apps.feedback.models import Report
    from apps.feedback.services import enabled as feedback_on

    if feedback_on():
        reports = Report.objects.filter(status__in=[Report.Status.OPEN, Report.Status.NEEDS_INFO])
        count = reports.count()
        if count:
            verb = "needs" if count == 1 else "need"
            level = "warning" if reports.filter(status=Report.Status.OPEN).exists() else "info"
            attention.append(
                _item(f"{_plural(count, 'feedback report')} {verb} a look.", reverse("feedback:list"), level)
            )
    if head is None:
        attention.append(_item("No Head of Projects is assigned.", reverse("accounts:user_list"), "danger"))
    if last_backup is None or timezone.now() - last_backup > datetime.timedelta(days=7):
        attention.append(
            _item(
                "No backup in the last 7 days." if last_backup else "No backup has been made yet.",
                reverse("core:backups"),
            )
        )
    active = User.objects.filter(is_active=True).aggregate(
        total=Count("pk"), signed_in=Count("pk", filter=Q(last_login__isnull=False))
    )
    signed_in = _stat("Users Who Have Signed In", active["signed_in"])
    signed_in["meter"] = viz.meter(active["signed_in"], active["total"], "Active users who have signed in")
    return {
        "stats": [
            _stat(
                "Active Students",
                Student.objects.filter(status="ACTIVE").count(),
                link=reverse("academics:student_list") + "?status=ACTIVE",
            ),
            _stat(
                "Active Faculty",
                Faculty.objects.filter(status="ACTIVE").count(),
                link=reverse("academics:faculty_list") + "?status=ACTIVE",
            ),
            signed_in,
        ],
        "year": AcademicYear.objects.exclude(status="ARCHIVED").order_by("-start_year").first(),
        "head": head,
        "last_backup": last_backup,
        "backup": viz.backup_age(last_backup),
        "attention": attention,
        # The assistant logs every question; that is usage, not administrative activity. Consecutive
        # entries by the same person for the same action share a row ("Finalised Batches in 3 Sections").
        "audit": viz.group_activity(
            AuditLog.objects.exclude(action_code__startswith="assistant.")
            .select_related("user")
            .order_by("-created_at", "-id")[:120]
        ),
    }


# ------------------------------------------------------------------- Head


def _section_blockers(semester, reviews):
    """Per review: ({offering_id: [reasons]} for Sections not yet scheduled, [ready offering ids], scheduled count).

    Mirrors reviews.scheduling.section_readiness (formation, Mentors, sessions, Reviewers) but reads ids
    only, once per semester, so the Head's dashboard stays quick with hundreds of Sections.
    """
    batches = {}
    for pk, offering_id, mentor_active in Batch.objects.filter(offering__semester=semester).values_list(
        "pk", "offering_id", "mentor_assignment__active"
    ):
        batches.setdefault(offering_id, []).append((pk, mentor_active))
    open_formation = set(
        SectionOffering.objects.filter(pk__in=batches, formation_status=SectionOffering.Status.OPEN).values_list(
            "pk", flat=True
        )
    )
    result = {}
    for review in reviews:
        scheduled = set(
            SessionBatch.objects.filter(
                session__review=review, session__status=ReviewSession.Status.SCHEDULED
            ).values_list("batch_id", flat=True)
        )
        assigned = set(review.reviewer_assignments.values_list("batch_id", flat=True))
        published = set(review.publications.values_list("offering_id", flat=True))
        blocked, ready = {}, []
        for offering_id, rows in batches.items():
            if offering_id in published:
                continue
            reasons = []
            if offering_id in open_formation:
                reasons.append("Batches not finalised")
            if not all(active for _, active in rows):
                reasons.append("no active Mentor")
            if any(pk not in scheduled for pk, _ in rows):
                reasons.append("no sessions")
            if review.reviewer_evaluates and any(pk not in assigned for pk, _ in rows):
                reasons.append("no Reviewers")
            if reasons:
                blocked[offering_id] = reasons
            else:
                ready.append(offering_id)
        result[review.pk] = (blocked, ready, len(published & batches.keys()))
    return result


def _open_reviews(semester):
    return list(semester.reviews.exclude(status=Review.Status.COMPLETED).order_by("number"))


def _late_by_section(semester):
    """{offering_id: Batches past a milestone deadline}."""
    return dict(
        Project.objects.filter(
            batch__offering__semester=semester,
            milestones__status="PENDING",
            milestones__effective_deadline__lt=timezone.now(),
        )
        .values_list("batch__offering")
        .annotate(n=Count("pk", distinct=True))
    )


def _most_overdue(semester, offerings, late, blocked=()):
    """The Section with the most Batches past a milestone deadline. On a tie, one that blocks a review or has an
    open issue comes first (the Head can act on it), then the first in list order."""
    if not offerings:
        return None
    issues = set(
        Challenge.objects.filter(
            project__batch__offering__semester=semester, status=Challenge.Status.UNRESOLVED
        ).values_list("project__batch__offering", flat=True)
    )
    return max(  # max keeps the first of equals
        offerings, key=lambda o: (late.get(o.pk, 0), o.pk in blocked or o.pk in issues)
    )


def matrix_summary(rows):
    """ "All 12 Batches: M1 overdue · TRL 1" when every row reads the same; else ""."""
    if len(rows) < 2:
        return ""
    keys = {
        (
            r["approved"],
            r["current"].definition.sequence_no if r["current"] else None,
            r["current"].display if r["current"] else None,
            r["project"].current_trl,
            r["issue"],
            r["project"].status,
        )
        for r in rows
    }
    if len(keys) > 1:
        return ""
    first = rows[0]
    where = (
        f"M{first['current'].definition.sequence_no} {first['current'].display.lower()}"
        if first["current"]
        else "every milestone approved"
    )
    return f"All {len(rows)} Batches: {where} · TRL {first['project'].current_trl}"


def progress_matrix(offering):
    """One row per Batch: milestones, TRL and anything holding it up (Interface §7)."""
    rows = []
    open_issues = set(
        Challenge.objects.filter(project__batch__offering=offering, status=Challenge.Status.UNRESOLVED).values_list(
            "project_id", flat=True
        )
    )
    projects = (
        Project.objects.filter(batch__offering=offering)
        .select_related("batch__mentor_assignment__faculty__user")
        .order_by("batch__number")
    )
    for project in projects:
        milestones = milestone_rows(project)
        current = next((m for m in milestones if m.is_current), None)
        rows.append(
            {
                "project": project,
                "milestones": milestones,
                "approved": sum(1 for m in milestones if m.is_approved),
                "current": current,
                "overdue": bool(current and current.display == "Overdue"),
                "issue": project.pk in open_issues,
            }
        )
    return rows


def _register_review(semester, reviews, selected):
    """The review the register's Review column follows for this Section: the first open review with a session
    for it, else the first one past set-up, else the first open one."""
    if not reviews or selected is None:
        return None
    with_session = set(
        SessionBatch.objects.filter(session__offering=selected, session__review__in=reviews).values_list(
            "session__review_id", flat=True
        )
    )
    return (
        next((r for r in reviews if r.pk in with_session), None)
        or next((r for r in reviews if r.status != Review.Status.CONFIGURATION), None)
        or reviews[0]
    )


def _review_cells(review, selected, matrix):
    """{batch_id: cell} for the register's Review column: the Batch's session date and Reviewer's surname, "no
    Reviewer" when none is set, and how many evaluations are in."""
    if review is None or not matrix:
        return {}
    batch_ids = [r["project"].batch_id for r in matrix]
    session = {}
    for sb in SessionBatch.objects.filter(
        session__review=review, session__status=ReviewSession.Status.SCHEDULED, batch_id__in=batch_ids
    ).select_related("session"):
        session[sb.batch_id] = sb.session
    reviewer = {
        a.batch_id: a.reviewer.user.full_name
        for a in ReviewerAssignment.objects.filter(review=review, batch_id__in=batch_ids).select_related(
            "reviewer__user"
        )
    }
    done = dict(
        Evaluation.objects.filter(review=review, batch_id__in=batch_ids, status="SUBMITTED")
        .values_list("batch_id")
        .annotate(n=Count("pk"))
    )
    cells = {}
    for batch_id in batch_ids:
        sess, name = session.get(batch_id), reviewer.get(batch_id)
        cells[batch_id] = {
            "date": sess.date if sess else None,
            "reviewer": name.removeprefix("Dr. ") if name else "",
            "reviewer_full": name or "",
            "needs_reviewer": review.reviewer_evaluates and not name,
            "evaluated": done.get(batch_id, 0),
        }
    return cells


TODAY_TOP = 3  # sessions shown before "Show all"
TODAY_PER_PAGE = 25


def today_block(semester, reviews, params):
    """The day's review sessions for the Head, built to stay readable at 100 sessions: a headline, the sessions
    happening now or next, and the full list grouped by start time (paged, filterable by venue).
    The day is today when it has sessions, else the next day that does."""
    now = timezone.localtime()
    today = now.date()
    base = _not_released(
        ReviewSession.objects.filter(review__semester=semester, status=ReviewSession.Status.SCHEDULED).exclude(
            review__status=Review.Status.COMPLETED
        )
    )
    day = base.filter(date__gte=today).order_by("date").values_list("date", flat=True).first()
    if day is None:
        return None
    sessions = list(
        base.filter(date=day)
        .select_related("review", "venue", "offering__year", "offering__branch", "offering__section")
        .order_by("start_time", "venue__name", "offering__year__year_number", "offering__branch__code")
    )
    review_by_pk = {r.pk: r for r in reviews}
    links = list(SessionBatch.objects.filter(session__in=sessions).values_list("session_id", "batch_id"))
    batches_of = {}
    for sid, bid in links:
        batches_of.setdefault(sid, []).append(bid)
    all_batches = {bid for _, bid in links}
    assigned = set(
        ReviewerAssignment.objects.filter(
            review__in={x.review_id for x in sessions}, batch_id__in=all_batches
        ).values_list("review_id", "batch_id")
    )
    done = {}
    for rid, bid, n in (
        Evaluation.objects.filter(
            review__in={x.review_id for x in sessions}, batch_id__in=all_batches, status="SUBMITTED"
        )
        .values_list("review_id", "batch_id")
        .annotate(n=Count("pk"))
        .values_list("review_id", "batch_id", "n")
    ):
        done[(rid, bid)] = n
    rows = []
    for sess in sessions:
        review = review_by_pk.get(sess.review_id) or sess.review
        expected = int(review.mentor_evaluates) + int(review.reviewer_evaluates)
        batch_ids = batches_of.get(sess.pk, [])
        marks = sum(1 for b in batch_ids if expected and done.get((sess.review_id, b), 0) >= expected)
        missing = sum(1 for b in batch_ids if review.reviewer_evaluates and (sess.review_id, b) not in assigned)
        status = "later"
        if day == today:
            status = (
                "now"
                if sess.start_time <= now.time() <= sess.end_time
                else ("done" if sess.end_time < now.time() else "later")
            )
        rows.append(
            {
                "session": sess,
                "batches": len(batch_ids),
                "marks": marks,
                "missing_reviewers": missing,
                "status": status,
                "link": f"?section={sess.offering_id}#progress",
            }
        )
    venues = sorted({r["session"].venue for r in rows}, key=lambda v: v.name)
    venue_id = str(params.get("venue") or "")
    shown = [r for r in rows if not venue_id or str(r["session"].venue_id) == venue_id]
    # What to look at first: the sessions on now, else the next ones to start.
    live = [r for r in rows if r["status"] == "now"]
    upcoming = [r for r in rows if r["status"] == "later"]
    top = (live + upcoming)[:TODAY_TOP] or rows[:TODAY_TOP]
    page = Paginator(shown, TODAY_PER_PAGE).get_page(params.get("tp"))
    grouped = []
    for start, group in groupby(page.object_list, key=lambda r: (r["session"].start_time, r["session"].end_time)):
        grouped.append({"start": start[0], "end": start[1], "rows": list(group)})
    return {
        "day": day,
        "is_today": day == today,
        "sessions": len(rows),
        "venues": len(venues),
        "batches": len(all_batches),
        "needs_reviewer": sum(1 for r in rows if r["missing_reviewers"]),
        "top": top,
        "grouped": grouped,
        "page": page,
        "venue_options": venues,
        "venue_id": venue_id,
        "open": bool(venue_id or params.get("tp")),
    }


def _shared_tasks(user, role, semester):
    from apps.core.updates import tasks

    return tasks(user, role, semester)


def _param_int(params, name):
    try:
        return int(params.get(name))
    except (TypeError, ValueError):
        return None


def _head_progress(semester, params):
    """Institution overview counts (institution-wide) and the Sections or Mentors progress view.

    Year and branch filters apply to the Mentors list only; unknown values fall back to all.
    """
    from apps.academics.models import Branch, YearDefinition

    from . import overview

    counts = overview.overview(semester)
    here = SectionOffering.objects.filter(semester=semester)
    years = list(YearDefinition.objects.filter(pk__in=here.values("year_id")).order_by("year_number"))
    branches = list(Branch.objects.filter(pk__in=here.values("branch_id")).order_by("code"))
    year = _param_int(params, "year")
    branch = _param_int(params, "branch")
    year = year if any(y.pk == year for y in years) else None
    branch = branch if any(b.pk == branch for b in branches) else None
    has_prime = here.filter(branch__isnull=True).exists()
    if params.get("branch") == "prime" and has_prime:
        branch = "prime"  # shared Prime Sections: one offering with no branch
    view = "mentors" if params.get("view") == "mentors" else "sections"
    return {
        "overview": counts,
        "progress_view": view,
        "filter_years": years,
        "filter_branches": branches,
        "filter_year": year,
        "filter_branch": branch,
        "filter_prime": has_prime,
        "mentor_rows": (
            overview.mentor_rows(semester, counts["states"], counts["late_mark_rows"], year=year, branch=branch)
            if view == "mentors"
            else []
        ),
    }


def head(user, section_id=None, params=None):
    semester = active_semester()
    if semester is None:
        return {"semester": None}
    offerings = sorted(
        SectionOffering.objects.filter(semester=semester, batches__isnull=False)
        .distinct()
        .select_related("year", "branch", "section", "semester"),
        key=offering_sort_key,
    )
    params = params or {}
    reviews = _open_reviews(semester)
    sessions = list(_upcoming_sessions(ReviewSession.objects.filter(review__semester=semester))[:10])
    next_session = sessions[0] if sessions else None
    today = today_block(semester, reviews, params)
    selected = next((o for o in offerings if str(o.pk) == str(section_id)), None)
    if selected is None and next_session is not None:  # opens on the Section about to be reviewed
        selected = next((o for o in offerings if o.pk == next_session.offering_id), None)
    if selected is None and offerings:
        selected = _most_overdue(semester, offerings, _late_by_section(semester))
    matrix = progress_matrix(selected) if selected else []
    review = _register_review(semester, reviews, selected)
    cells = _review_cells(review, selected, matrix)
    for row in matrix:
        row["review_cell"] = cells.get(row["project"].batch_id)
    # Several Mentors: list each Mentor's (and Reviewer's) Batches together, so each group header appears once.
    if len({r["project"].batch.mentor_assignment_id for r in matrix}) > 1:
        matrix.sort(
            key=lambda r: (
                r["project"].batch.mentor_assignment.faculty.user.full_name,
                str((r["review_cell"] or {}).get("reviewer") or ""),
                r["project"].batch.number,
            )
        )
    # A fact every Batch shares is said once (the header), not on every row.
    same_date = len(cells) > 1 and len({c["date"] for c in cells.values()}) == 1
    same_evaluated = len(cells) > 1 and len({c["evaluated"] for c in cells.values()}) == 1
    # Evaluations expected per Batch: one from the Mentor and one from the Reviewer, when each evaluates this review.
    expected = (int(review.mentor_evaluates) + int(review.reviewer_evaluates)) if review else 0
    at = offerings.index(selected) if selected else 0
    section_session = (
        next((s for s in sessions if review and s.review_id == review.pk and s.offering_id == selected.pk), None)
        if selected
        else None
    )
    if section_session is None and review and selected:  # a session already held still counts: not "not scheduled"
        section_session = (
            review.sessions.filter(offering=selected, status=ReviewSession.Status.SCHEDULED)
            .select_related("venue")
            .order_by("-date", "-start_time")
            .first()
        )
    return {
        "semester": semester,
        "stats": [
            _stat("Sections", len(cohorts(semester)), link=reverse("batches:formation")),
            _stat(
                "Batches", Batch.objects.filter(offering__semester=semester).count(), link=reverse("batches:formation")
            ),
            _stat(
                "Students",
                BatchMember.objects.filter(batch__offering__semester=semester).count(),
                link=reverse("batches:formation"),
            ),
        ],
        "next_session": next_session,
        "today": today,
        "sessions": sessions,
        # Priority work: the same decisions as Updates, three rows first (plan phase 1).
        "tasks": _task_rows(_shared_tasks(user, roles.HEAD, semester)),
        **_head_progress(semester, params),
        "offerings": offerings,
        "selected": selected,
        "selected_mentor": next(
            (
                r["project"].batch.mentor_assignment.faculty.user.full_name
                for r in matrix
                if r["project"].batch.mentor_assignment_id
            ),
            "",
        ),
        "register_review": review,
        "same_date": same_date,
        "no_reviewers": bool(cells) and all(c["needs_reviewer"] for c in cells.values()),
        "same_evaluated": same_evaluated and any(c["evaluated"] for c in cells.values()),
        "evaluated_each": next(iter(cells.values()))["evaluated"] if cells else 0,
        "evaluations_expected": expected,
        # Marks only mean something once the review has been held: before that the header says so instead.
        "marks_due": bool(section_session and section_session.date <= timezone.localdate()),
        "marks_batches": sum(1 for c in cells.values() if expected and c["evaluated"] >= expected),
        "register_session": section_session,
        # Released results end the story for this review, whatever the session date says.
        "register_released": (
            review.releases.filter(offering=selected).values_list("released_at", flat=True).first()
            if review and selected
            else None
        ),
        "register_setup_url": (
            reverse("reviews:detail", args=[review.pk]) + f"?tab=sections&sec={selected.pk}#sec-{selected.pk}"
            if review and selected
            else ""
        ),
        "previous_section": offerings[at - 1] if selected and at > 0 else None,
        "next_section": offerings[at + 1] if selected and at + 1 < len(offerings) else None,
        "matrix": matrix,
        "matrix_summary": matrix_summary(matrix),
        "one_mentor": len({r["project"].batch.mentor_assignment_id for r in matrix}) == 1 if matrix else False,
        "all_completed": bool(matrix) and all(r["project"].status == Project.Status.COMPLETED for r in matrix),
        "milestone_numbers": [m.definition.sequence_no for m in matrix[0]["milestones"]] if matrix else [],
    }


# ----------------------------------------------------------------- Mentor


def mentor(user):
    semester = active_semester()
    if semester is None:
        return {"semester": None}
    batches = list(
        Batch.objects.filter(
            offering__semester=semester, mentor_assignment__active=True, mentor_assignment__faculty__user=user
        )
        .select_related("project", "offering__year", "offering__branch", "offering__section")
        .annotate(size=Count("members"))
        .order_by("offering__year__year_number", "offering__section__code", "number")
    )
    projects = [b.project for b in batches if hasattr(b, "project")]
    problems = set(  # one waiting problem definition per Batch at most
        ProblemSubmission.objects.filter(project__in=projects, state=ProblemSubmission.State.AWAITING).values_list(
            "project_id", flat=True
        )
    )
    finals = {f.project_id: f for f in FinalSubmission.objects.filter(project__in=projects)}
    issues = set(
        Challenge.objects.filter(project__in=projects, status=Challenge.Status.UNRESOLVED).values_list(
            "project_id", flat=True
        )
    )
    summaries = progress_summaries(projects)  # every Batch's milestones in a few queries
    milestones = viz.milestone_rows_bulk(projects)  # the same rows with their states, for the M1–M8 icons
    cards = []
    for batch in batches:
        project = getattr(batch, "project", None)
        summary = summaries.get(project.pk) if project else None
        final = finals.get(project.pk) if project else None
        notes = []
        if project and project.pk in problems:
            notes.append(("Problem definition", "warning", "problem"))
        if final and final.awaiting_mentor:
            notes.append(("Final submission", "warning", "final"))
        if project and project.pk in issues:
            notes.append(("Open issue", "danger", "overview"))
        rows = milestones.get(project.pk, []) if project else []
        cards.append(
            {
                "batch": batch,
                "project": project,
                "summary": summary,
                "notes": notes,
                "milestones": rows,
                "milestones_aria": viz.milestone_aria(rows) if rows else "",
            }
        )

    achievements = _achievements(user, "mentor")
    confirmed = BatchConfirmation.objects.filter(confirmed=True).values("mentor_assignment")
    unconfirmed = (
        MentorAssignment.objects.filter(
            faculty__user=user,
            active=True,
            offering__semester=semester,
            offering__formation_status=SectionOffering.Status.OPEN,
        )
        .exclude(pk__in=confirmed)
        .select_related("offering__year", "offering__branch", "offering__section")
    )
    formation_tasks = []
    for assignment in unconfirmed:
        offering = assignment.offering
        formation_tasks.append(
            {
                "text": (
                    f"{roman(offering.year.year_number)} "
                    + (f"{offering.branch.code} " if offering.branch_id else "")
                    + offering.section.label
                ),
                "label": f"Form batches · {offering}",
                "link": reverse("batches:board", args=[offering.pk]),
            }
        )
    attention = []
    # Overdue milestones are not an item here: the per-Section bars (viz.section_bars) on the same dashboard chart them.
    for card in cards:
        for text, level, tab in card["notes"]:  # each opens the tab where it is dealt with (T-09)
            attention.append(
                _item(
                    f"{text} · {card['batch'].offering} · Batch {card['batch'].number}",
                    reverse("projects:detail", args=[card["project"].pk])
                    + ("" if tab == "overview" else f"?tab={tab}"),
                    level,
                )
            )
    if achievements["to_verify_count"]:  # the queue sits in the Achievements card at the foot of the page
        attention.append(
            _item(
                f"{_plural(achievements['to_verify_count'], 'achievement')} to verify",
                reverse("achievements:list") + "#to-verify",
            )
        )
    sections = {}
    for card in cards:  # the dashboard shows one table per Section
        sections.setdefault(card["batch"].offering, []).append(card)
    section_rows = viz.section_bars(list(sections.items()))
    return {
        "semester": semester,
        "cards": cards,
        "sections": section_rows,
        "sections_split": any(
            r["overdue"] and r["on_track"] for r in section_rows
        ),  # both states exist: the legend is needed
        "attention": attention,
        "formation_tasks": formation_tasks,
        "evaluations": _pending_evaluations(user, "MENTOR"),
        "sessions": _upcoming_sessions(
            ReviewSession.objects.filter(batches__in=batches, review__publications__offering=F("offering"))
        ),
        "achievements": achievements,
    }


def _task_rows(items):
    """Shared tasks as dashboard rows: the first three show, the rest open under Show all."""
    rows = [
        {
            "text": t["title"],
            "detail": t["detail"],
            "link": t["link"],
            "level": t["level"],
            "label": " · ".join(filter(None, [t["title"], t["detail"]])),
        }
        for t in items
    ]
    return {"rows": rows, "count": len(rows), "first": rows[:TASKS_SHOWN], "more": rows[TASKS_SHOWN:]}


TASKS_SHOWN = 3


def mentor_home(user, session=None):
    """The Mentor's landing page: who needs them, today's sessions and their Batches (plan phase 1)."""
    from apps.core.updates import tasks
    from apps.projects import hours
    from apps.projects.models import ProgressLog

    semester = active_semester()
    work = _task_rows(tasks(user, roles.MENTOR, semester))
    if semester is None:
        return {"semester": None, "is_mentor": True, "tasks": work}
    batches = list(
        Batch.objects.filter(
            offering__semester=semester, mentor_assignment__active=True, mentor_assignment__faculty__user=user
        )
        .select_related("project", "offering__year", "offering__branch", "offering__section")
        .annotate(size=Count("members"))
        .order_by("offering__year__year_number", "offering__section__code", "number")
    )
    from . import overview, remind

    projects = [b.project for b in batches if hasattr(b, "project")]
    states = {s.batch.pk: s for s in overview.batch_states(semester, mentor=user)}
    milestones = viz.milestone_rows_bulk(projects)
    last_hour = dict(
        ProgressLog.objects.visible()
        .filter(project__in=projects)
        .values_list("project_id")
        .annotate(last=Max("created_at"))
    )
    sections = {}
    for batch in batches:
        project = getattr(batch, "project", None)
        rows = milestones.get(project.pk, []) if project else []
        row = {
            "batch": batch,
            "project": project,
            "milestones": rows,
            "milestones_aria": viz.milestone_aria(rows) if rows else "",
            "approved": sum(1 for r in rows if r.is_approved),
            "current": next((r for r in rows if r.is_current), None),
            "last_hour": last_hour.get(project.pk) if project else None,
            "state": states.get(batch.pk),
            "remindable": bool(project) and getattr(states.get(batch.pk), "state", None) in remind.REMINDABLE,
        }
        group = sections.setdefault(batch.offering, {"offering": batch.offering, "active": [], "closed": []})
        group["closed" if project and project.is_closed else "active"].append(row)
    hour_open = any(p and not p.is_closed for p in projects)
    upcoming = list(
        _upcoming_sessions(
            ReviewSession.objects.filter(batches__in=batches, review__publications__offering=F("offering"))
        )
    )
    today = timezone.localdate()
    return {
        "semester": semester,
        "is_mentor": True,
        "tasks": work,
        "sections": list(sections.values()),
        "any_remindable": any(r["remindable"] for g in sections.values() for r in g["active"]),
        "hour_open": hour_open,
        "hour_resume": hours.resumable(session, user) if session is not None and hour_open else None,
        "today_sessions": [s for s in upcoming if s.date == today],
        "next_session": next((s for s in upcoming if s.date > today), None),
    }


def _pending_evaluations(user, kind):
    rows = [r for r in my_worklist(user) if r["kind"] == kind]
    for r in rows:
        r["missing"] = missing_documents(r["review"], r["batch"])
        r["done"] = bool(r["evaluation"] and r["evaluation"].status == "SUBMITTED")
    return sorted(rows, key=lambda r: (r["done"], r["review"].number, r["batch"].number))


# --------------------------------------------------------------- Reviewer


def reviewer(user):
    semester = active_semester()
    if semester is None:
        return {"semester": None}
    rows = _pending_evaluations(user, "REVIEWER")
    batches = ReviewerAssignment.objects.filter(review__semester=semester, reviewer__user=user).values("batch")
    my_sessions = ReviewSession.objects.filter(
        review__semester=semester, batches__in=batches, review__publications__offering=F("offering")
    )
    attention = []
    now = timezone.now()
    for r in rows:
        if (
            not r["done"]
            and r["review"].evaluation_deadline
            and r["review"].evaluation_deadline < now + datetime.timedelta(days=2)
        ):
            attention.append(
                _item(
                    f"Evaluate by {timezone.localtime(r['review'].evaluation_deadline):%d %b} · "
                    f"{r['review'].name} · {r['batch'].offering} · Batch {r['batch'].number}",
                    reverse("evaluations:form", args=[r["review"].pk, r["batch"].pk, "reviewer"]),
                    "danger",
                )
            )
    for c in Challenge.objects.filter(reviewer__user=user, status=Challenge.Status.UNRESOLVED).select_related(
        "review",
        "project__batch__offering__year",
        "project__batch__offering__branch",
        "project__batch__offering__section",
    ):
        attention.append(
            _item(
                f"Open issue · {c.review.name} · {c.project.batch.offering} · Batch {c.project.batch.number}",
                reverse("disputes:detail", args=[c.pk]),
            )
        )
    return {
        "semester": semester,
        "stats": [
            {
                "label": "Batches to Evaluate",
                "value": sum(1 for r in rows if not r["done"]),
                "link": reverse("evaluations:list"),
            },
        ],
        "evaluations": rows,
        "attention": attention,
        "sessions": _upcoming_sessions(my_sessions),
    }


# ---------------------------------------------------------------- Faculty


def evaluation_groups(rows, limit=2):
    """The first ``limit`` evaluations grouped under their Review · Section, which carries the due date.

    Rows keep their order (open work first); a group appears where its first row falls.
    """
    groups = {}
    for r in rows[:limit]:
        key = (r["review"].pk, getattr(r["batch"], "offering_id", None) or str(r["batch"].offering))
        if key not in groups:
            groups[key] = {"review": r["review"], "offering": r["batch"].offering, "rows": []}
        groups[key]["rows"].append(r)
    return list(groups.values())


def faculty(user, role=None):
    """The Mentor or Reviewer dashboard: faculty holding both roles see only the work of the selected role."""
    as_mentor = mentor(user) if user.has_role(roles.MENTOR) and role in (None, roles.MENTOR) else None
    as_reviewer = reviewer(user) if user.has_role(roles.REVIEWER) and role in (None, roles.REVIEWER) else None
    parts = [p for p in (as_mentor, as_reviewer) if p]
    is_mentor = as_mentor is not None
    resources = list(latest_for_dashboard(user)) if is_mentor else []
    if not parts or parts[0]["semester"] is None:
        return {"semester": None, "is_mentor": is_mentor, "resources": resources}
    evaluations = sorted(
        (r for p in parts for r in p["evaluations"]),
        key=lambda r: (r["done"], r["review"].number, r["batch"].offering_id, r["batch"].number, r["kind"]),
    )
    sessions = {s.pk: s for p in parts for s in p["sessions"]}
    attention = [a for p in parts for a in p["attention"]]
    formation_tasks = as_mentor["formation_tasks"] if as_mentor else []
    stats = []
    if as_mentor:
        stats.append({"label": "My Batches", "value": len(as_mentor["cards"]), "link": reverse("projects:list")})
    if as_reviewer:
        reviewing = {r["batch"].pk for r in as_reviewer["evaluations"]}
        stats.append({"label": "Batches I Review", "value": len(reviewing), "link": reverse("projects:list")})
    # The evaluation meter summarizes the full worklist.
    submitted = sum(1 for r in evaluations if r["done"])
    return {
        "semester": parts[0]["semester"],
        "is_mentor": is_mentor,
        "both_roles": len(parts) == 2,
        "cards": as_mentor["cards"] if as_mentor else [],
        "sections": as_mentor["sections"] if as_mentor else [],
        "stats": stats,
        "attention": attention,
        "formation_tasks": formation_tasks,
        "task_count": len(attention) + len(formation_tasks),
        "evaluations": evaluations,
        "evaluation_groups": evaluation_groups(evaluations),
        "to_evaluate": len(evaluations) - submitted,
        "evaluations_meter": viz.meter(submitted, len(evaluations), "Evaluations submitted") if evaluations else None,
        "sessions": sorted(sessions.values(), key=lambda s: (s.date, s.start_time)),
        "achievements": as_mentor["achievements"] if as_mentor else None,
        "resources": resources,
    }


# ---------------------------------------------------------------- Student


def student(user):
    member = (
        BatchMember.objects.filter(
            enrollment__student__user=user,
            batch__offering__semester__academic_year__status="ACTIVE",
            batch__offering__semester__status="ACTIVE",
        )
        .select_related(
            "batch__project",
            "batch__leader__user",
            "batch__venue",
            "batch__mentor_assignment__faculty__user",
            "batch__offering__semester",
            "batch__offering__year",
            "batch__offering__branch",
            "batch__offering__section",
        )
        .order_by("-batch__offering__semester__semester_no")
        .first()
    )
    notifications = Notification.objects.filter(user=user, cleared_at__isnull=True).order_by("-created_at")[:5]
    resources = list(latest_for_dashboard(user))
    if member is None:
        year = optional_project_year(user)
        return {
            "member": None,
            "notifications": notifications,
            "resources": resources,
            "project_optional": year is not None,
            "student_year": year,
        }
    batch = member.batch
    project = getattr(batch, "project", None)
    milestones = milestone_rows(project) if project else []
    summary = summarize_progress(milestones) if project else None
    reviews = []
    for review in batch.offering.semester.reviews.filter(publications__offering=batch.offering).order_by("number"):
        released = results.is_released(review, batch.offering)
        score = None
        if released:
            data = results.batch_results(review, batch, member)
            score = data["rows"][0]["total"] if data["rows"] else None
        session = (
            ReviewSession.objects.filter(review=review, batches=batch, status=ReviewSession.Status.SCHEDULED)
            .select_related("venue")
            .first()
        )
        docs = None if released else viz.documents(submissions_for(review, batch))
        total = review.total_marks
        has_marks = released and score is not None and total
        reviews.append(
            {
                "review": review,
                "released": released,
                "score": score,
                "session": session,
                "reviewer": reviewer_for(review, batch),
                "missing": [d["name"] for d in docs["items"] if not d["uploaded"]] if docs else [],
                "documents": docs,
                "marks": viz.meter(score, total, f"{review.name} marks") if has_marks else None,
            }
        )
    final = FinalSubmission.objects.filter(project=project).first() if project else None
    current = next((row for row in milestones if row.is_current), None)
    from apps.projects.deliverables import student_hint

    deliverable_hint = student_hint(current)
    return {
        "member": member,
        "batch": batch,
        "project": project,
        "summary": summary,
        "track": viz.student_track(milestones) if milestones else None,
        "deliverable_hint": deliverable_hint,
        "members": [
            {
                "name": m.enrollment.student.user.full_name,
                "roll": m.enrollment.student.roll_number,
                "initials": viz.initials(m.enrollment.student.user.full_name),
                "leader": m.enrollment.student_id == batch.leader_id,
            }
            for m in batch.members.select_related("enrollment__student__user").order_by(
                "enrollment__student__roll_number"
            )
        ],
        "reviews": reviews,
        **(latest_project_hour(project) if project else {}),
        "final": final,
        "notifications": notifications,
        "resources": resources,
        "achievements": _achievements(user, "own"),
    }


BUILDERS = {
    roles.ADMIN: admin,
    roles.HEAD: head,
    roles.MENTOR: mentor_home,
    roles.REVIEWER: lambda user: faculty(user, roles.REVIEWER),
    roles.STUDENT: student,
}
