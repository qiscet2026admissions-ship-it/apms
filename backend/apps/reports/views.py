from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ObjectDoesNotExist
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.academics.models import (
    Branch,
    Faculty,
    ProjectDomain,
    Section,
    Student,
    YearDefinition,
    branch_choices,
    section_choices,
)
from apps.batches.models import Batch, BatchMember, MentorAssignment, SectionOffering, StudentEnrollment
from apps.core import roles
from apps.core.permissions import can, require
from apps.disputes.models import Challenge
from apps.evaluations.models import Evaluation
from apps.evaluations.services import student_scores
from apps.projects.finder import sees_everything
from apps.projects.models import ProgressLog, Project
from apps.projects.services import progress_summaries
from apps.results.models import ResultRelease
from apps.reviews.models import Review, Venue
from apps.saved import controls as saved
from apps.years.access import visible_semesters
from apps.years.models import SemesterProject

from .excel import respond, safe_filename, workbook


def _semester(request):
    semesters = list(
        visible_semesters(request.user, SemesterProject.objects.exclude(academic_year__status="DRAFT"))
        .select_related("academic_year")
        .order_by("-academic_year__start_year", "semester_no")
    )
    chosen = next((s for s in semesters if str(s.pk) == request.GET.get("semester")), None)
    return chosen or next(
        (s for s in semesters if s.status == "ACTIVE"), semesters[0] if semesters else None
    ), semesters


SCOPE = ("year", "branch", "section")


def _scope(request):
    """Year / Branch / Section chosen on the Reports page (Interface §45)."""
    return {k: n for k in SCOPE if (n := _plain_int(request.GET.get(k, ""))) is not None}


def _scoped(qs, scope, path="offering__"):
    for key, value in scope.items():
        qs = qs.filter(**{f"{path}{key}_id": value})
    return qs


def _print_scope(request, semester, marked_review=None):
    """Exactly the scope chosen on the Reports page, for print and Excel alike: "All" Years or Branches means all of
    them, never a Year and Branch picked on the user's behalf."""
    return _scope(request)


def _section_label(request, scope, offering):
    """Print: the title already names the Year and Branch, so the Section column says only "Section I".
    Excel (and a print without a Year and Branch) keeps the full "IV Year · EEE · Section I"."""
    if request.GET.get("format") != "xlsx" and "year" in scope and "branch" in scope:
        return f"Section {offering.section.label}"
    return str(offering)


def _scope_note(request, scope):
    """Print only: says when the Year or Branch was filled in rather than chosen."""
    chosen = _scope(request)
    if request.GET.get("format") == "xlsx" or chosen == scope:
        return ""
    return (
        "Printing covers one Year and Branch at a time. "
        "Choose another on the Reports page, or use Excel for the full list."
    )


def _scope_text(scope):
    """The chosen Year / Branch / Section as "IV Year · EEE · I" ("" when nothing is chosen)."""
    parts = []
    if "year" in scope:
        parts.append(str(YearDefinition.objects.filter(pk=scope["year"]).first() or ""))
    if "branch" in scope:
        parts.append(getattr(Branch.objects.filter(pk=scope["branch"]).first(), "code", ""))
    if "section" in scope:
        parts.append(str(Section.objects.filter(pk=scope["section"]).first() or ""))
    return " · ".join(p for p in parts if p)


def _titled(title, scope):
    """Adds the chosen Year / Branch / Section to a report title."""
    if not scope:
        return title
    return f"{title} · {_scope_text(scope)}"


def _achievement_filters(request):
    """Filter form and query string for the Achievements card (separate names so they never touch the scope)."""
    if not can(request.user, "achievement.report"):
        return {}
    from apps.achievements.models import Achievement
    from apps.years.models import AcademicYear

    chosen = {
        k: v
        for k in ("year", "study_year", "branch", "section", "kind", "level", "status")
        if (v := request.GET.get(f"a_{k}", ""))
    }
    valid = {
        "year": lambda v: v.isdigit(),
        "study_year": lambda v: v.isdigit(),
        "branch": lambda v: v.isdigit(),
        "section": lambda v: v.isdigit(),
        "kind": lambda v: v in Achievement.Kind.values,
        "level": lambda v: v in Achievement.Level.values,
        "status": lambda v: v in Achievement.Status.values,
    }
    chosen = {k: v for k, v in chosen.items() if valid[k](v)}
    return {
        "may_achievements": True,
        "ach_years": AcademicYear.objects.exclude(status="DRAFT").order_by("-start_year"),
        "ach_study_years": YearDefinition.objects.order_by("year_number"),
        "ach_branches": Branch.objects.order_by("code"),
        "ach_sections": Section.objects.in_display_order(),
        "ach_reports": [
            ("register", "Register"),
            ("summary", "Summary by year and Branch"),
            ("papers", "Papers"),
            ("patents", "Patents"),
            ("competitions", "Competitions"),
            ("mentor-wise", "By Mentor"),
            ("batch", "By Batch"),
            ("verification", "Verification status"),
            ("trend", "Year-wise trend"),
        ],
        "ach_kinds": Achievement.Kind.choices,
        "ach_levels": Achievement.Level.choices,
        "ach_statuses": Achievement.Status.choices,
        "ach": chosen,
        "ach_query": urlencode(chosen),
    }


def _ratio(done, total):
    if not total:
        return "—"
    return f"{done}/{total} ({done / total * 100:.1f}%)"


@login_required
def deliverables_report(request):
    """Submission and waiting figures. Mentors see their assigned Batches."""
    from apps.projects.deliverables import report_rows, storage_bytes

    require(request.user, "report.deliverables")
    semester, semesters = _semester(request)
    if semester is None:
        return render(request, "reports/deliverables.html", {"semester": None})
    projects = Project.objects.filter(batch__offering__semester=semester).exclude(status__in=Project.CLOSED_STATUSES)
    scoped = request.user.has_role(roles.ADMIN) or request.user.has_role(roles.HEAD)
    scope = _scope(request) if scoped else {}
    if scoped:
        projects = _scoped(projects, scope, path="batch__offering__")
    else:
        projects = projects.filter(
            batch__mentor_assignment__faculty__user=request.user,
            batch__mentor_assignment__active=True,
        )
    mentor_raw = request.GET.get("mentor", "")
    milestone_raw = request.GET.get("milestone", "")
    mentor_id = int(mentor_raw) if mentor_raw.isdigit() else None
    milestone_id = int(milestone_raw) if milestone_raw.isdigit() else None
    if scoped and mentor_id:
        projects = projects.filter(
            batch__mentor_assignment__faculty_id=mentor_id,
            batch__mentor_assignment__active=True,
        )
    if request.GET.get("format") == "xlsx":
        require(request.user, "report.export")
    summary, detail = report_rows(
        projects.select_related(
            "batch__offering__section",
            "batch__offering__semester",
            "batch__mentor_assignment__faculty__user",
        ),
        definition_id=milestone_id,
    )
    summary["submitted_label"] = _ratio(summary["submitted"], summary["denominator"])
    summary["on_time_label"] = _ratio(summary["on_time"], summary["submitted_total"])
    used, files = storage_bytes(semester)
    warn = semester.storage_warn_bytes
    if request.GET.get("format") == "xlsx":
        headers = [
            "Section",
            "Batch",
            "Mentor",
            "Milestone",
            "Submitted",
            "On time",
            "Waiting",
            "Resubmissions",
            "Missing",
            "Exception",
        ]
        rows = [
            [
                row["section"],
                row["batch"],
                row["mentor"],
                row["milestone"],
                row["submitted"],
                row["on_time"],
                row["pending"],
                row["resubmissions"],
                row["missing"],
                row["exception"],
            ]
            for row in detail
        ]
        return workbook("Deliverables", headers, rows, safe_filename(f"deliverables-{semester}"))
    return render(
        request,
        "reports/deliverables.html",
        {
            "semester": semester,
            "semesters": semesters,
            "summary": summary,
            "detail": detail,
            "storage_bytes": used,
            "storage_files": files,
            "storage_warning": bool(warn and used >= warn),
            "scoped": scoped,
            "scope": scope,
            "mentors": list(
                Faculty.objects.filter(
                    mentor_assignments__offering__semester=semester,
                    mentor_assignments__active=True,
                )
                .select_related("user")
                .distinct()
                .order_by("user__full_name", "pk")
            )
            if scoped
            else [],
            "milestones": list(semester.milestones.filter(active=True).order_by("sequence_no")),
            "mentor_id": mentor_id,
            "milestone_id": milestone_id,
        },
    )


@login_required
def index(request):
    require(request.user, "report.export")
    semester, semesters = _semester(request)
    reviews = semester.reviews.order_by("number") if semester else []
    offerings = (
        SectionOffering.objects.filter(semester=semester, batches__isnull=False)
        .distinct()
        .select_related("year", "branch", "section")
        if semester
        else []
    )
    scope = _scope(request)
    ach = _achievement_filters(request)
    return render(
        request,
        "reports/index.html",
        {
            **ach,
            "semester": semester,
            "semesters": semesters,
            "reviews": reviews,
            "may_users": can(request.user, "report.users"),
            "year_levels": sorted({o.year for o in offerings}, key=lambda y: y.year_number),
            "branches": branch_choices(o.branch for o in offerings),
            "sections": section_choices(o.section for o in offerings),
            "scope": scope,
            "scope_query": "&".join(f"{k}={v}" for k, v in scope.items()),
            "open_scope": _scope_text(scope),
        },
    )


def _batches(semester, scope):
    """Batches in print order: Year, Branch, Section, Batch number."""
    return (
        _scoped(Batch.objects.filter(offering__semester=semester), scope)
        .select_related(
            "offering__year",
            "offering__branch",
            "offering__section",
            "project__final_submission",
            "mentor_assignment__faculty__user",
            "leader__user",
            "venue",
        )
        .prefetch_related(Prefetch("members", queryset=BatchMember.objects.select_related("enrollment__student__user")))
        .order_by("offering__year__year_number", "offering__branch__code", "offering__section__code", "number")
    )


def _final(project):
    try:
        return project.final_submission
    except ObjectDoesNotExist:
        return None


@login_required
def projects_report(request, semester_id):
    require(request.user, "report.export")
    semester = get_object_or_404(SemesterProject, pk=semester_id)
    scope = _print_scope(request, semester)
    batches = list(_batches(semester, scope))
    projects = [b.project for b in batches]
    progress = progress_summaries(projects)  # a fixed number of queries, not one set per Batch
    challenged = set(
        Challenge.objects.filter(project__in=projects, status=Challenge.Status.UNRESOLVED).values_list(
            "project_id", flat=True
        )
    )
    # Print: the title already names the Year and Branch, so the Section column says only "Section I", the
    # Leader is marked inside Members (one per line) and person names do not break. Excel keeps every column.
    printing = request.GET.get("format") != "xlsx"
    rows = []
    for b in batches:
        p = b.project
        final = _final(p)
        people = [
            f"{m.enrollment.student.roll_number} {m.enrollment.student.user.full_name}"
            + (" (Leader)" if printing and m.enrollment.student_id == b.leader_id else "")
            for m in b.members.all()
        ]
        rows.append(
            [
                _section_label(request, scope, b.offering),
                b.number,
                p.title,
                b.mentor_assignment.faculty.user.full_name,
                people if printing else ", ".join(people),
                *([] if printing else [b.leader.user.full_name if b.leader else ""]),
                b.venue.name if b.venue else NOT_SET,
                f"{progress[p.pk]['approved']} / {progress[p.pk]['total']}",
                p.current_trl,
                "Unresolved" if p.pk in challenged else "",
                final.get_status_display() if final else "Not submitted",
                p.get_status_display(),
            ]
        )
    headers = [
        "Section",
        "Batch",
        "Problem",
        "Mentor",
        "Members",
        *([] if printing else ["Leader"]),
        "Venue",
        "Milestones",
        "TRL",
        "Milestone/TRL issue",
        "Final submission",
        "Status",
    ]
    title = _titled(f"Projects — {semester}", scope)
    status_note = ""
    if printing and rows:
        # Print drops a Status that is the same on every row (a line above the table states it) and an issue column with
        # nothing in it. Both come after Mentor and Members, so nowrap and list_cols keep their positions. Venue always
        # shows, "Not set" included.
        statuses = {r[-1] for r in rows}
        if len(statuses) == 1:
            status_note = f"Status: {statuses.pop()} for every Batch."
            headers, rows = headers[:-1], [r[:-1] for r in rows]
        at = headers.index("Milestone/TRL issue")
        if not any(r[at] for r in rows):
            headers, rows = headers[:at] + headers[at + 1 :], [r[:at] + r[at + 1 :] for r in rows]
    return respond(
        request,
        title,
        headers,
        rows,
        f"projects-{semester.academic_year.name}-sem{semester.semester_no}",
        scope_note=_scope_note(request, scope),
        status_note=status_note,
        nowrap=[3],  # Mentor
        list_cols=[4] if printing else [],  # Members, one per line
    )


@login_required
def review_report(request, review_id):
    """Rubric totals per student for one review, with release status (BR-306)."""
    require(request.user, "report.export")
    review = get_object_or_404(Review.objects.select_related("semester__academic_year"), pk=review_id)
    scope = _print_scope(request, review.semester, marked_review=review)
    released = set(ResultRelease.objects.filter(review=review).values_list("offering_id", flat=True))
    batches = list(_batches(review.semester, scope))
    by_pk = {b.pk: b for b in batches}
    scores = {}  # (batch, kind) -> {member: score}
    for ev in (
        Evaluation.objects.filter(review=review, status="SUBMITTED", batch__in=batches)
        .select_related("rubric", "review")
        .prefetch_related("rubric__sections__criteria", "marks", "absences")
    ):
        ev.batch = by_pk[ev.batch_id]  # reuse the Batch loaded with its students
        scores[(ev.batch_id, ev.kind)] = {s.member.pk: s for s in student_scores(ev)}
    rows = []
    for b in batches:
        for m in b.members.all():
            mentor = scores.get((b.pk, "MENTOR"), {}).get(m.pk)
            reviewer = scores.get((b.pk, "REVIEWER"), {}).get(m.pk)
            total = sum(s.scaled for s in (mentor, reviewer) if s)
            rows.append(
                [
                    _section_label(request, scope, b.offering),
                    b.number,
                    m.enrollment.student.roll_number,
                    m.enrollment.student.user.full_name,
                    "AB" if (mentor and mentor.absent) or (reviewer and reviewer.absent) else "",
                    mentor.scaled if mentor else None,
                    reviewer.scaled if reviewer else None,
                    total if (mentor or reviewer) else None,
                    "Released" if b.offering_id in released else "Not released",
                ]
            )
    headers = [
        "Section",
        "Batch",
        "Roll Number",
        "Student",
        "AB",
        f"Mentor (/{review.mentor_score_max.normalize():f})",
        f"Reviewer (/{review.reviewer_score_max.normalize():f})",
        f"Total (/{review.total_marks.normalize():f})",
        "Release",
    ]
    title = _titled(f"{review} results — {review.semester}", scope)
    filename = f"review-{review.number}-{review.semester.academic_year.name}-sem{review.semester.semester_no}"
    if request.GET.get("format") == "xlsx":
        return respond(request, title, headers, rows, filename)
    headers, rows, extra = _review_print(rows, headers, bool(scores), scope)
    return respond(request, title, headers, rows, filename, scope_note=_scope_note(request, scope), **extra)


def _review_print(rows, headers, any_marks, scope):
    """Print: rows grouped under a Section header, with Release said once (or per Section when it differs).
    Returns headers, rows, and the extra print context."""
    if not any_marks:
        where = _scope_text(scope) or "this review"
        return headers, [], {"empty_note": f"No marks submitted yet for {where}."}
    releases = {row[-1] for row in rows}
    groups = []
    for row in rows:
        label = row[0] if len(releases) == 1 else f"{row[0]} · {row[-1]}"
        if not groups or groups[-1][0] != label:
            groups.append((label, []))
        groups[-1][1].append(row[1:-1])
    # A Section with no marks at all prints as one line, not a page of blank rows (the Excel keeps every row).
    groups = [
        (f"{label} · no marks yet · {len(lines)} students", [])
        if not any(line[-1] not in (None, "") for line in lines)
        else (label, lines)
        for label, lines in groups
    ]
    out = headers[1:-1]
    if "AB" in out:  # a column that is empty on every printed row is left out
        i = out.index("AB")
        if not any(line[i] for _, lines in groups for line in lines):
            out = out[:i] + out[i + 1 :]
            groups = [(label, [line[:i] + line[i + 1 :] for line in lines]) for label, lines in groups]
    context = {"groups": groups}
    if len(releases) == 1:
        context["status_note"] = "Results released." if releases == {"Released"} else "Results not released yet."
    return out, rows, context


@login_required
def progress_report(request, semester_id):
    require(request.user, "report.export")
    semester = get_object_or_404(SemesterProject, pk=semester_id)
    scope = _print_scope(request, semester)
    logs = (
        _scoped(
            ProgressLog.objects.visible().filter(project__batch__offering__semester=semester),
            scope,
            "project__batch__offering__",
        )
        .select_related(
            "project__batch__offering__section",
            "project__batch__offering__year",
            "project__batch__offering__branch",
            "mentor__user",
        )
        .annotate(comment_count=Count("comments"))
        .order_by(
            "project__batch__offering__year__year_number",
            "project__batch__offering__branch__code",
            "project__batch__offering__section__code",
            "project__batch__number",
            "created_at",
        )
    )
    rows = [
        [
            _section_label(request, scope, log.project.batch.offering),
            log.project.batch.number,
            log.created_at.strftime("%Y-%m-%d"),
            log.mentor.user.full_name,
            log.work_completed,
            log.pending_work,
            log.issues_blockers,
            log.next_action,
            log.comment_count,
        ]
        for log in logs
    ]
    return respond(
        request,
        _titled(f"Project-hour progress — {semester}", scope),
        [
            "Section",
            "Batch",
            "Date",
            "Mentor",
            "Work completed",
            "Pending work",
            "Issues / blockers",
            "Next action",
            "Comments",
        ],
        rows,
        f"progress-{semester.academic_year.name}-sem{semester.semester_no}",
        scope_note=_scope_note(request, scope),
    )


MENTOR_HEADERS = [
    "Section",
    "Mentor",
    "Employee ID",
    "Department",
    "Batches",
    "Batch numbers",
    "Students",
    "Phone",
    "Email",
]


@login_required
def mentors_report(request, semester_id):
    """Every Mentor of the semester, one row per Section mentored, with the Batches and students they guide."""
    require(request.user, "report.export")
    semester = get_object_or_404(SemesterProject, pk=semester_id)
    scope = _print_scope(request, semester)
    assignments = (
        _scoped(MentorAssignment.objects.filter(offering__semester=semester, active=True), scope)
        .select_related(
            "offering__year", "offering__branch", "offering__section", "faculty__user", "faculty__department"
        )
        .prefetch_related(
            Prefetch("batches", queryset=Batch.objects.order_by("number").annotate(member_count=Count("members")))
        )
        .order_by(
            "offering__year__year_number",
            "offering__branch__code",
            "offering__section__code",
            "faculty__user__full_name",
        )
    )
    rows = []
    for a in assignments:
        batches = list(a.batches.all())
        rows.append(
            [
                _section_label(request, scope, a.offering),
                a.faculty.user.full_name,
                a.faculty.employee_id,
                a.faculty.department.code,
                len(batches),
                ", ".join(str(b.number) for b in batches),
                sum(b.member_count for b in batches),
                a.faculty.user.phone,
                a.faculty.user.email,
            ]
        )
    headers = MENTOR_HEADERS
    if request.GET.get("format") != "xlsx":  # print drops a column that is blank on every row (e.g. no phone numbers)
        keep = (
            [i for i in range(len(headers)) if any(row[i] not in ("", None) for row in rows)]
            if rows
            else range(len(headers))
        )
        headers, rows = [headers[i] for i in keep], [[row[i] for i in keep] for row in rows]
    return respond(
        request,
        _titled(f"Mentors — {semester}", scope),
        headers,
        rows,
        f"mentors-{semester.academic_year.name}-sem{semester.semester_no}",
        scope_note=_scope_note(request, scope),
    )


@login_required
def users_report(request, kind):
    require(request.user, "report.users")
    if kind == "students":
        rows = [
            [
                s.roll_number,
                s.user.full_name,
                s.branch.code,
                str(s.current_year or ""),
                s.term,
                s.current_section.code if s.current_section else "",
                s.get_status_display(),
                s.user.email,
            ]
            for s in Student.objects.select_related("user", "branch", "current_year", "current_section")
        ]
        headers = ["Roll Number", "Name", "Branch", "Year", "Semester", "Section", "Status", "Email"]
    else:
        rows = [
            [
                f.employee_id,
                f.user.full_name,
                f.department.code,
                ", ".join(r.name for r in f.user.roles.all()),
                f.get_status_display(),
                f.user.email,
            ]
            for f in Faculty.objects.select_related("user", "department").prefetch_related("user__roles")
        ]
        headers = ["Employee ID", "Name", "Department", "Roles", "Status", "Email"]
    return respond(request, kind.title(), headers, rows, kind)


TITLES_HEADERS = [
    "Year",
    "Branch",
    "Section",
    "Batch",
    "Venue",
    "Title",
    "Domain",
    "Type",
    "Technologies",
    "TRL",
    "Mentor",
]
TITLES_PER_PAGE = 50
NOT_SET = "Not set"
TRL_LEVELS = range(1, 10)


def _plain_int(value):
    """An ASCII number of at most 9 digits (fits any integer column), else None."""
    return int(value) if value.isascii() and value.isdecimal() and len(value) <= 9 else None


def _titles_filters(request):
    """Valid year, branch, section, batch, trl, mentor, venue, domain, type and q filters; drop anything else."""
    chosen = {
        k: n
        for k in ("year", "branch", "section", "batch", "trl", "mentor", "domain")
        if (n := _plain_int(request.GET.get(k, ""))) is not None
    }
    if request.GET.get("domain") == "none":
        chosen["domain"] = "none"
    if (project_type := request.GET.get("type", "")) in [*Project.ProjectType.values, "none"]:
        chosen["type"] = project_type
    venue = request.GET.get("venue", "")
    if (n := _plain_int(venue)) is not None:
        chosen["venue"] = n
    elif venue == "none":
        chosen["venue"] = "none"
    if q := request.GET.get("q", "").strip():
        chosen["q"] = q
    return chosen


def _title_batches(qs, filters):
    for key in ("year", "branch", "section"):
        if key in filters:
            qs = qs.filter(**{f"offering__{key}_id": filters[key]})
    if "batch" in filters:
        qs = qs.filter(number=filters["batch"])
    if "trl" in filters:
        qs = qs.filter(project__current_trl=filters["trl"])
    if "mentor" in filters:
        qs = qs.filter(mentor_assignment__faculty_id=filters["mentor"])
    if filters.get("venue") == "none":
        qs = qs.filter(venue__isnull=True)
    elif "venue" in filters:
        qs = qs.filter(venue_id=filters["venue"])
    if filters.get("domain") == "none":
        qs = qs.filter(project__domain__isnull=True)
    elif "domain" in filters:
        qs = qs.filter(project__domain_id=filters["domain"])
    if "type" in filters:
        qs = qs.filter(project__project_type="" if filters["type"] == "none" else filters["type"])
    if "q" in filters:
        qs = qs.filter(project__title__icontains=filters["q"])
    return qs.select_related(
        "offering__year",
        "offering__branch",
        "offering__section",
        "venue",
        "project",
        "project__domain",
        "mentor_assignment__faculty__user",
    ).order_by("offering__year__year_number", "offering__branch__code", "offering__section__code", "number")


def _titles_title(semester, filters, year_levels, branches, sections, mentors=(), domains=()):
    """ "Project Titles — <semester>" plus the chosen Year, Branch, Section, Mentor, TRL, domain and type."""
    parts = []
    if "year" in filters:
        parts += [str(y) for y in year_levels if y.pk == filters["year"]]
    if "branch" in filters:
        parts += [b.code for b in branches if b.pk == filters["branch"]]
    if "section" in filters:
        parts += [str(s) for s in sections if s.pk == filters["section"]]
    if "mentor" in filters:
        parts += [f"Mentor {m.user.full_name}" for m in mentors if m.pk == filters["mentor"]]
    if "trl" in filters:
        parts.append(f"TRL {filters['trl']}")
    if filters.get("domain") == "none":
        parts.append("Domain not set")
    elif "domain" in filters:
        parts += [f"Domain {d.name}" for d in domains if d.pk == filters["domain"]]
    if "type" in filters:
        parts.append("Type not set" if filters["type"] == "none" else Project.ProjectType(filters["type"]).label)
    title = f"Project Titles — {semester}" if semester else "Project Titles"
    return f"{title} · {' · '.join(parts)}" if parts else title


@login_required
def titles_report(request):
    """Every Batch's venue, project title, TRL and Mentor for a semester; open to every role."""
    require(request.user, "report.project_titles")
    semester, semesters = _semester(request)
    batches = Batch.objects.filter(offering__semester=semester) if semester else Batch.objects.none()
    whole = sees_everything(request.user) or request.user.has_role(roles.PRINCIPAL)
    if semester and semester.is_closed and not whole:
        batches = batches.filter(mentor_assignment__faculty__user=request.user)
    offerings = (
        list(
            SectionOffering.objects.filter(pk__in=batches.values("offering_id"))
            .distinct()
            .select_related("year", "branch", "section")
        )
        if semester
        else []
    )
    year_levels = sorted({o.year for o in offerings}, key=lambda y: y.year_number)
    branches = branch_choices(o.branch for o in offerings)
    sections = section_choices(o.section for o in offerings)
    # Active Venues, plus inactive ones a Batch of this semester still uses.
    venues = list(
        Venue.objects.filter(Q(active=True) | Q(batches__in=batches)).distinct()
        if semester
        else Venue.objects.filter(active=True)
    )
    mentors = (
        list(
            Faculty.objects.filter(mentor_assignments__batches__in=batches)
            .distinct()
            .select_related("user", "department")
            .order_by("user__full_name")
        )
        if semester
        else []
    )
    domains = list(
        ProjectDomain.objects.filter(Q(active=True) | Q(projects__batch__in=batches)).distinct()
        if semester
        else ProjectDomain.objects.filter(active=True)
    )
    filters = _titles_filters(request)
    # Drop chosen values the selects cannot show, so no filter applies while looking unset.
    options = {
        "year": {y.pk for y in year_levels},
        "branch": {b.pk for b in branches},
        "section": {s.pk for s in sections},
        "venue": {v.pk for v in venues} | {"none"},
        "domain": {d.pk for d in domains} | {"none"},
        "type": set(Project.ProjectType.values) | {"none"},
        "trl": set(TRL_LEVELS),
        "mentor": {m.pk for m in mentors},
    }
    filters = {k: v for k, v in filters.items() if k not in options or v in options[k]}
    defaulted = False
    if semester and not any(k in request.GET for k in ("year", "branch", "section")) and not request.GET.get("format"):
        # A student opens on their own Section; "All" in the filters shows every Batch.
        own = _own_offering(request.user, semester)
        if own and own.year_id in options["year"]:
            filters.update(year=own.year_id, section=own.section_id)
            if own.branch_id:
                filters["branch"] = own.branch_id
            defaulted = True
        elif year_levels and not request.user.has_role(roles.STUDENT):
            filters["year"] = year_levels[0].pk  # staff open on one Year, not every Batch
    rows, projects = [], []
    if semester:
        for b in _title_batches(batches, filters):
            o = b.offering
            projects.append(b.project)
            rows.append(
                [
                    str(o.year),
                    o.branch.code if o.branch_id else "",
                    o.section.label,
                    b.number,
                    b.venue.name if b.venue else NOT_SET,
                    b.project.title.strip() or NOT_SET,
                    b.project.domain.name if b.project.domain else NOT_SET,
                    b.project.get_project_type_display() or NOT_SET,
                    b.project.technologies,
                    b.project.current_trl,
                    b.mentor_assignment.faculty.user.full_name,
                ]
            )
    fmt = request.GET.get("format")
    if fmt in ("xlsx", "print"):
        require(request.user, "report.download")
    title = _titles_title(semester, filters, year_levels, branches, sections, mentors, domains=domains)
    if fmt == "xlsx":
        return workbook(
            "Project Titles",
            TITLES_HEADERS,
            rows,
            safe_filename(f"project-titles-{semester.academic_year.name}-sem{semester.semester_no}")
            if semester
            else "project-titles",
        )
    if fmt == "print":
        back = f"{reverse('reports:titles')}?{urlencode({k: v for k, v in request.GET.items() if k != 'format'})}"
        return render(
            request,
            "reports/print.html",
            {
                "title": title,
                "headers": TITLES_HEADERS,
                "rows": rows,
                "back_url": back,
                "back_label": "Back to Project Titles",
            },
        )
    # A Year, Branch or Section set to "All" stays in the links, so the next page does not fall back to the default.
    cleared = {k: "" for k in ("year", "branch", "section") if k in request.GET and k not in filters}
    query = urlencode({**({"semester": semester.pk} if semester else {}), **cleared, **filters})
    all_sections_query = ""
    if defaulted:
        all_sections_query = urlencode({**filters, "semester": semester.pk, **dict.fromkeys(SCOPE, "")})
    page = Paginator(list(zip(rows, projects, strict=True)), TITLES_PER_PAGE).get_page(request.GET.get("page"))
    return render(
        request,
        "reports/titles.html",
        {
            "semester": semester,
            "semesters": semesters,
            "year_levels": year_levels,
            "branches": branches,
            "sections": sections,
            "venues": venues,
            "mentors": mentors,
            "trl_levels": TRL_LEVELS,
            "domains": domains,
            "project_types": Project.ProjectType.choices,
            "chosen": filters,
            "defaulted": defaulted,
            "all_sections_query": all_sections_query,
            "rows": [[*row, project.pk] for row, project in page.object_list],
            "saved": saved.states(request.user, [project for _, project in page.object_list]),
            "page": page,
            "not_set": NOT_SET,
            "count": len(rows),
            "query": query,
            "querystring": query,
            "may_download": can(request.user, "report.download"),
        },
    )


def _own_offering(user, semester):
    """The student's own Section this semester, if they are one."""
    if not user.has_role(roles.STUDENT):
        return None
    enrolled = StudentEnrollment.objects.current().filter(student__user=user).values("offering")
    return SectionOffering.objects.filter(semester=semester, pk__in=enrolled).first()
