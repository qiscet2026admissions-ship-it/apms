"""Achievement reports: filters and row builders. Each builder is (request, queryset) -> (title, headers, rows)."""

from collections import defaultdict

from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Student
from apps.years.models import AcademicYear

from .models import Achievement
from .services import WIN_RESULTS

K = Achievement.Kind
L = Achievement.Level


def filtered(request, default_status=(Achievement.Status.VERIFIED,), force_status=False):
    """Achievements matching the GET filters; status defaults to VERIFIED. Invalid values are ignored.

    `default_status` is the statuses used when none is chosen; `force_status` ignores the GET status.
    """
    get = request.GET
    qs = Achievement.objects.all()
    status = get.get("status")
    if status in Achievement.Status.values and not force_status:
        qs = qs.filter(status=status)
    else:
        qs = qs.filter(status__in=default_status)
    if get.get("project", "").isdigit():
        qs = qs.filter(project_id=int(get["project"]))
    if get.get("year", "").isdigit():
        qs = qs.filter(academic_year_id=int(get["year"]))
    # Year of study, Branch and Section are where the student was in the achievement's own academic year (their
    # enrollment that year), not where they are now: a promoted student's old achievements stay in their old class.
    placed = {}
    for key, field in (("study_year", "year_id"), ("branch", "branch_id"), ("section", "section_id")):
        if get.get(key, "").isdigit():
            placed[f"students__enrollments__offering__{field}"] = int(get[key])
    if placed:
        from apps.batches.models import StudentEnrollment

        qs = qs.filter(
            **placed,
            students__enrollments__offering__semester__academic_year=F("academic_year"),
            students__enrollments__in=StudentEnrollment.objects.current(),
        )
    if get.get("kind") in K.values:
        qs = qs.filter(kind=get["kind"])
    if get.get("level") in L.values:
        qs = qs.filter(level=get["level"])
    return (
        qs.select_related("academic_year", "decided_by", "project__batch__offering__section")
        .prefetch_related("students__user", "students__branch")
        .distinct()
    )


def _students(a):
    return list(a.students.all())


def _roll_name(student):
    return f"{student.roll_number} — {student.user.full_name}"


def _joined(a):
    return "; ".join(_roll_name(s) for s in _students(a))


def _proof(request, a):
    parts = []
    if a.proof_file_id:
        parts.append(request.build_absolute_uri(reverse("files:download", args=[a.proof_file_id])))
    if a.proof_url:
        parts.append(a.proof_url)
    return " ; ".join(parts)


def _details(a):
    return a.organiser or a.venue or a.application_number


def _label(a):
    return " / ".join(p for p in (a.get_level_display(), a.badge) if p)


def register(request, queryset):
    headers = [
        "Kind",
        "Title",
        "Students",
        "Branch",
        "Academic year",
        "Date",
        "Level / Indexing / Status",
        "Details",
        "Proof",
        "Verified by",
        "Verified on",
    ]
    rows = []
    for a in queryset:
        branches = sorted({s.branch.code for s in _students(a)})
        rows.append(
            [
                a.get_kind_display(),
                a.title,
                _joined(a),
                ", ".join(branches),
                a.academic_year.name,
                a.achieved_on,
                _label(a),
                _details(a),
                _proof(request, a),
                a.decided_by.full_name if a.decided_by else "",
                timezone.localtime(a.decided_at).date() if a.decided_at else "",  # the college's date, not UTC
            ]
        )
    return "Achievements register", headers, rows


def _placements(achievements):
    """{(student pk, academic year pk): [SectionOffering]}: where each student was enrolled in that year."""
    from apps.batches.models import StudentEnrollment

    students = {s.pk for a in achievements for s in _students(a)}
    years = {a.academic_year_id for a in achievements}
    found = defaultdict(list)
    for e in (
        StudentEnrollment.objects.current()
        .filter(student_id__in=students, offering__semester__academic_year_id__in=years)
        .select_related("offering__semester")
    ):
        found[(e.student_id, e.offering.semester.academic_year_id)].append(e.offering)
    return found


def summary(request, queryset):
    headers = [
        "Academic year",
        "Branch",
        "Papers (Scopus)",
        "Papers (SCI)",
        "Papers (UGC-CARE)",
        "Papers (other)",
        "Patents filed",
        "Patents published",
        "Patents granted",
        "Competitions — International",
        "Competitions — National",
        "Competitions — State",
        "Competitions — College",
        "Wins",
        "Other",
    ]
    wanted = {
        field: int(request.GET[key])
        for key, field in (("study_year", "year_id"), ("branch", "branch_id"), ("section", "section_id"))
        if request.GET.get(key, "").isdigit()
    }
    placements = _placements(queryset) if wanted else {}

    def counted(s, a):  # with class filters on, a student counts only where they were placed that year
        offerings = placements.get((s.pk, a.academic_year_id), [])
        return not wanted or any(all(getattr(o, f) == v for f, v in wanted.items()) for o in offerings)

    groups = defaultdict(list)
    for a in queryset:
        for code in {s.branch.code for s in _students(a) if counted(s, a)}:
            groups[(a.academic_year.start_year, a.academic_year.name, code)].append(a)
    P = Achievement.Indexing
    S = Achievement.PatentStatus
    rows = []
    for (_, year_name, code), items in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][2])):
        papers = [a for a in items if a.kind == K.PAPER]
        patents = [a for a in items if a.kind == K.PATENT]
        comps = [a for a in items if a.kind == K.COMPETITION]
        listed = (P.SCOPUS, P.SCI, P.UGC_CARE)
        rows.append(
            [
                year_name,
                code,
                *(sum(a.indexing == i for a in papers) for i in listed),
                sum(a.indexing not in listed for a in papers),
                *(sum(a.patent_status == s for a in patents) for s in (S.FILED, S.PUBLISHED, S.GRANTED)),
                *(sum(a.level == lv for a in comps) for lv in (L.INTERNATIONAL, L.NATIONAL, L.STATE, L.COLLEGE)),
                sum(a.result in WIN_RESULTS for a in comps),
                sum(a.kind == K.OTHER for a in items),
            ]
        )
    return "Achievements summary", headers, rows


# The summary's measures in column order (after Academic year and Branch), grouped for the printable page.
SUMMARY_GROUPS = (
    ("Papers", ("Scopus", "SCI", "UGC-CARE", "Other")),
    ("Patents", ("Filed", "Published", "Granted")),
    ("Competitions", ("International", "National", "State", "College", "Wins")),
    ("Other achievements", ("Count",)),
)


def summary_by_measure(rows):
    """The summary turned on its side for the printable page: one column per year and Branch, one row per measure.

    Returns {"columns": [(year, branch)], "groups": [(group, [(measure, [value per column])])]}. Excel keeps the
    original one-row-per-Branch layout.
    """
    columns = [(r[0], r[1]) for r in rows]
    groups, index = [], 2
    for group, measures in SUMMARY_GROUPS:
        lines = []
        for measure in measures:
            lines.append((measure, [r[index] for r in rows]))
            index += 1
        groups.append((group, lines))
    return {"columns": columns, "groups": groups}


def papers(request, queryset):
    headers = ["Title", "Authors", "Venue", "Type", "Identifier", "Indexing", "Year", "Students"]
    rows = [
        [
            a.title,
            a.authors,
            a.venue,
            a.get_venue_type_display(),
            a.identifier,
            a.get_indexing_display(),
            a.academic_year.name,
            _joined(a),
        ]
        for a in queryset.filter(kind=K.PAPER)
    ]
    return "Papers", headers, rows


def patents(request, queryset):
    headers = ["Title", "Inventors", "Application no.", "Office", "Status", "Filed", "Published", "Granted", "Students"]
    rows = [
        [
            a.title,
            a.inventors,
            a.application_number,
            a.get_patent_office_display(),
            a.get_patent_status_display(),
            a.filed_on,
            a.published_on,
            a.granted_on,
            _joined(a),
        ]
        for a in queryset.filter(kind=K.PATENT)
    ]
    return "Patents", headers, rows


def competitions(request, queryset):
    headers = ["Event", "Organiser", "Level", "Result", "Date", "Team", "Status"]
    rows = [
        [
            a.title,
            a.organiser,
            a.get_level_display(),
            a.get_result_display(),
            a.achieved_on,
            _joined(a),
            a.get_status_display(),
        ]
        for a in queryset.filter(kind=K.COMPETITION)
    ]
    return "Competitions", headers, rows


def _student_batches(achievements):
    """{(student pk, academic year pk): Batch} for the students on these achievements, in one query.

    A personal achievement has no project, but its students still belong to a Batch that year: the reports place it
    there (its Section, its Mentor) instead of leaving it blank or naming the verifier. The latest semester wins.
    """
    from apps.batches.models import BatchMember

    students = {s.pk for a in achievements for s in _students(a)}
    years = {a.academic_year_id for a in achievements}
    found = {}
    for m in (
        BatchMember.objects.filter(
            enrollment__student_id__in=students, batch__offering__semester__academic_year_id__in=years
        )
        .select_related(
            "enrollment",
            "batch__offering__year",
            "batch__offering__branch",
            "batch__offering__section",
            "batch__offering__semester",
            "batch__mentor_assignment__faculty__user",
        )
        .order_by("batch__offering__semester__semester_no")
    ):
        found[(m.enrollment.student_id, m.batch.offering.semester.academic_year_id)] = m.batch
    return found


def _batch_of(a, batches, student=None):
    """The achievement's Batch: its project's, else the given (or first) student's Batch that academic year."""
    if a.project_id:
        return a.project.batch
    people = [student] if student is not None else _students(a)
    return next((batches[(s.pk, a.academic_year_id)] for s in people if (s.pk, a.academic_year_id) in batches), None)


def _mentor_name(batch):
    return batch.mentor_assignment.faculty.user.full_name if batch and batch.mentor_assignment_id else ""


def mentor_wise(request, queryset):
    headers = ["Mentor", "Section", "Batch", "Kind", "Title", "Students", "Date"]
    queryset = list(
        queryset.select_related(
            "project__batch__mentor_assignment__faculty__user",
            "project__batch__offering__year",
            "project__batch__offering__branch",
            "project__batch__offering__section",
        )
    )
    batches = _student_batches(queryset)
    rows = []
    for a in queryset:
        batch = _batch_of(a, batches)
        rows.append(
            [
                _mentor_name(batch),
                str(batch.offering) if batch else "",
                f"Batch {batch.number}" if batch else "",
                a.get_kind_display(),
                a.title,
                _joined(a),
                a.achieved_on,
            ]
        )
    rows.sort(key=lambda r: (r[0], r[1], r[2], r[6], r[4]))
    return "Achievements by Mentor", headers, rows


def batch(request, queryset):
    headers = ["Section", "Batch", "Project", "Student", "Kind", "Title", "Date"]
    queryset = list(
        queryset.select_related(
            "project__batch__offering__year", "project__batch__offering__branch", "project__batch__offering__section"
        )
    )
    batches = _student_batches(queryset)
    rows = []
    for a in queryset:
        for s in _students(a):
            b = _batch_of(a, batches, s)
            title = getattr(getattr(b, "project", None), "title", "") if b else ""
            rows.append(
                [
                    str(b.offering) if b else "",
                    f"Batch {b.number}" if b else "",
                    title,
                    _roll_name(s),
                    a.get_kind_display(),
                    a.title,
                    a.achieved_on,
                ]
            )
    rows.sort(key=lambda r: (r[0], r[1], r[3], r[6], r[5]))
    return "Achievements by Batch", headers, rows


def portfolio_student(request):
    """The Student a portfolio is for: ?student=<pk>, else the signed-in Student. None when neither."""
    value = request.GET.get("student", "")
    if value.isdigit():
        return Student.objects.select_related("user").filter(pk=int(value)).first()
    own = Student.objects.select_related("user").filter(user=request.user).first()
    return own if not value else None


def _portfolio_label(achievement):
    label = _label(achievement)
    if not achievement.outside:
        return label
    status = achievement.get_status_display()
    return f"{label} · {status}" if label else status


def portfolio(request, queryset):
    student = portfolio_student(request)
    headers = ["Kind", "Title", "Details", "Date", "Level / Status"]
    rows = [
        [a.get_kind_display(), a.title, _details(a), a.achieved_on, _portfolio_label(a)]
        for a in queryset.filter(students=student).order_by("-achieved_on", "-pk")
    ]
    return f"{student.user.full_name} ({student.roll_number}) — Achievements", headers, rows


def verification(request, queryset):
    headers = ["Title", "Kind", "Students", "Verifier", "Status", "Submitted on", "Days waiting", "Reason"]
    today = timezone.localdate()
    rows = []
    backlog = defaultdict(int)
    for a in queryset.select_related("verifier__user").order_by("submitted_at", "pk"):
        verifier = a.verifier.user.full_name if a.verifier_id else "Head"
        submitted = timezone.localtime(a.submitted_at).date()
        waiting = a.status == Achievement.Status.SUBMITTED
        if waiting:
            backlog[verifier] += 1
        rows.append(
            [
                a.title,
                a.get_kind_display(),
                _joined(a),
                verifier,
                a.get_status_display(),
                submitted,
                (today - submitted).days if waiting else "",
                a.rejection_reason,
            ]
        )
    if backlog:
        rows.append([])
        rows.append(["Verifier", "Waiting"])
        rows.extend([name, n] for name, n in sorted(backlog.items(), key=lambda kv: (-kv[1], kv[0])))
    return "Verification status", headers, rows


def trend(request, queryset):
    headers = ["Academic year", "Papers", "Patents", "Competitions", "Wins", "Other"]
    groups = defaultdict(list)
    for a in queryset:
        groups[(a.academic_year.start_year, a.academic_year.name)].append(a)
    rows = []
    for (_, name), items in sorted(groups.items()):
        comps = [a for a in items if a.kind == K.COMPETITION]
        rows.append(
            [
                name,
                sum(a.kind == K.PAPER for a in items),
                sum(a.kind == K.PATENT for a in items),
                len(comps),
                sum(a.result in WIN_RESULTS for a in comps),
                sum(a.kind == K.OTHER for a in items),
            ]
        )
    return "Achievements trend", headers, rows


BUILDERS = {
    "register": register,
    "summary": summary,
    "papers": papers,
    "patents": patents,
    "competitions": competitions,
    "mentor-wise": mentor_wise,
    "batch": batch,
    "portfolio": portfolio,
    "verification": verification,
    "trend": trend,
}


def year_name(request):
    value = request.GET.get("year", "")
    if value.isdigit():
        year = AcademicYear.objects.filter(pk=int(value)).first()
        return year.name if year else ""
    return ""
