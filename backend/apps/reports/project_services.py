"""Scoping, filters and figures for the ten project reports.

Counts use distinct records. The query count does not grow with the number of batches.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlencode

from django.db.models import Count, Exists, OuterRef, Prefetch, Q

from apps.academics.models import Branch, Faculty, ProjectDomain, Section, YearDefinition, branch_choices, roman, section_choices
from apps.achievements.models import Achievement
from apps.batches import hod_scope
from apps.batches.models import Batch, BatchMember, SectionOffering
from apps.core import permissions, roles
from apps.core.permissions import ActionNotAllowed
from apps.evaluations.models import Evaluation
from apps.evaluations.services import student_scores
from apps.projects.models import MilestoneDefinition, MilestoneProgress, Project
from apps.rankings import services as ranking_services
from apps.results.models import ResultRelease
from apps.years.access import closed_semesters
from apps.years.models import AcademicYear, SemesterProject

from .project_catalogue import ReportDef, get_report_for_role

NOT_SET = "Not set"
TRL_LEVELS = tuple(range(1, 10))
DASH = "—"
PER_PAGE = 50
PERFORMANCE_GROUPS = (("", 1), ("Projects", 4), ("Progress", 3), ("Achievements", 5))
MENTOR_SCOPE_CHOICES = (
    ("batches", "My Batches"),
    ("sections", "My Sections"),
)
ACHIEVEMENT_FILTER_CHOICES = (
    ("all", "All"),
    ("with", "With achievements"),
    ("without", "Without achievements"),
)
ACH_KINDS = (
    Achievement.Kind.PAPER,
    Achievement.Kind.PATENT,
    Achievement.Kind.COMPETITION,
    Achievement.Kind.OTHER,
)
KIND_INDEX = {k: i for i, k in enumerate(ACH_KINDS)}


def _plain_int(value):
    text = str(value).strip() if value is not None else ""
    if text.isascii() and text.isdecimal() and len(text) <= 9:
        val = int(text)
        return val if val > 0 else None
    return None


def _fmt_pct(part, whole) -> str:
    """Percentage to 1 decimal place, dash when denominator is zero, genuine zero kept."""
    if not whole:
        return DASH
    val = (Decimal(part) * Decimal(100) / Decimal(whole)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{val:.1f}%"


def _fmt_avg(total, count) -> str:
    """Average to 1 decimal place, dash when denominator is zero, genuine zero kept."""
    if not count:
        return DASH
    val = (Decimal(total) / Decimal(count)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{val:.1f}"


def _fmt_avg_marks(values) -> str:
    if not values:
        return DASH
    mean = sum(values, Decimal(0)) / Decimal(len(values))
    val = mean.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{val:.1f}%"


@dataclass
class ReportContext:
    user: object
    role: str
    report: ReportDef
    hod: object = None  # HodScope when role == HOD
    academic_years: list = field(default_factory=list)
    selected_ay: object = None
    semesters: list = field(default_factory=list)
    semester: object = None
    year_levels: list = field(default_factory=list)
    branches: list = field(default_factory=list)
    sections: list = field(default_factory=list)
    mentors: list = field(default_factory=list)
    domains: list = field(default_factory=list)
    filters: dict = field(default_factory=dict)
    mentor_scope: str = "batches"
    closed_semester_clamped: bool = False
    batches: list = field(default_factory=list)
    participation: dict = field(default_factory=dict)  # batch_id -> (is_prime, tuple[Branch], label)
    permitted_branch_ids: set | None = None  # set for HoD, None otherwise
    permitted_student_ids: set | None = None  # set for HoD, None otherwise
    period_label: str = ""
    scope_label: str = ""
    filters_label: str = ""
    querystring: str = ""
    has_advanced_filters: bool = False
    advanced_count: int = 0
    project_types: tuple = tuple(Project.ProjectType.choices)
    trl_levels: tuple = TRL_LEVELS
    status_choices: tuple = tuple(Project.Status.choices)
    achievement_choices: tuple = ACHIEVEMENT_FILTER_CHOICES
    dropped: list = field(default_factory=list)

    @property
    def is_mentor(self) -> bool:
        return self.role == roles.MENTOR

    @property
    def mentor_closed(self) -> bool:
        if self.role != roles.MENTOR or self.semester is None:
            return False
        year = self.semester.academic_year
        return self.semester.is_closed or year.status == AcademicYear.Status.ARCHIVED

    @property
    def can_switch_mentor_scope(self) -> bool:
        return (
            self.role == roles.MENTOR
            and self.semester is not None
            and not self.semester.is_closed
            and self.semester.academic_year.status == AcademicYear.Status.ACTIVE
        )

    @property
    def is_viewer(self) -> bool:
        return self.role in roles.VIEWERS


@dataclass
class ReportResult:
    report: ReportDef
    headers: list
    rows: list
    totals_row: list | None = None
    print_headers: list | None = None
    groups: list = field(default_factory=list)  # for TRL: list of (label, count, trl_value, list[row_dict])
    print_groups: list = field(default_factory=list)  # [(group label, rows)]
    trl_summary: list = field(default_factory=list)  # [(trl_int, count)] for TRL 1..9
    row_meta: list = field(default_factory=list)  # parallel per-row metadata for screen rendering
    overlap_note: str = ""
    right_cols: tuple = ()
    paginate: bool = False
    total_distinct_projects: int = 0
    empty_message: str = "No projects match the selected filters."
    filename_stem: str = "report"
    header_groups: list = field(default_factory=list)


def _eligible_semesters_qs(user, role: str):
    """Semesters this role may open. A Mentor's closed semesters stay off a Reviewer session."""
    base = SemesterProject.objects.exclude(academic_year__status=AcademicYear.Status.DRAFT).select_related(
        "academic_year"
    )
    if role in (roles.ADMIN, roles.HEAD):
        return base
    if role == roles.MENTOR:
        visible = ~closed_semesters() | Q(offerings__batches__mentor_assignment__faculty__user=user)
        return base.filter(visible).distinct()
    if role == roles.REVIEWER:
        return base.filter(~closed_semesters()).distinct()
    return base.none()


def _base_batches_for_role(user, role: str, semester, mentor_scope: str, hod=None):
    """The batches this role may see, before any filter is applied."""
    if semester is None:
        return Batch.objects.none(), False
    if role in (roles.ADMIN, roles.HEAD):
        return Batch.objects.filter(offering__semester=semester), False
    if role in roles.VIEWERS:
        return hod.batches_queryset(), False
    if role == roles.REVIEWER:
        return (
            Batch.objects.filter(
                offering__semester=semester,
                reviewer_assignments__reviewer__user=user,
            ).distinct(),
            False,
        )
    if role == roles.MENTOR:
        is_closed = semester.is_closed or semester.academic_year.status == AcademicYear.Status.ARCHIVED
        if is_closed:
            return (
                Batch.objects.filter(
                    offering__semester=semester,
                    mentor_assignment__faculty__user=user,
                ).distinct(),
                mentor_scope == "sections",
            )
        if mentor_scope == "sections":
            return (
                Batch.objects.filter(
                    offering__semester=semester,
                    offering__mentor_assignments__faculty__user=user,
                    offering__mentor_assignments__active=True,
                ).distinct(),
                False,
            )
        return (
            Batch.objects.filter(
                offering__semester=semester,
                mentor_assignment__faculty__user=user,
                mentor_assignment__active=True,
            ).distinct(),
            False,
        )
    return Batch.objects.none(), False


def _filter_batches_queryset(qs, filters, *, is_viewer: bool, semester=None):
    """Apply shared filters to an already-permission-scoped Batch queryset."""
    if "year" in filters:
        qs = qs.filter(offering__year_id=filters["year"])
    if not is_viewer and "branch" in filters:
        branch_id = filters["branch"]
        prime_member = BatchMember.objects.filter(
            batch_id=OuterRef("pk"),
            enrollment__student__branch_id=branch_id,
        )
        qs = qs.filter(Q(offering__branch_id=branch_id) | (Q(offering__branch__isnull=True) & Exists(prime_member)))
    if "section" in filters:
        qs = qs.filter(offering__section_id=filters["section"])
    if "mentor" in filters:
        qs = qs.filter(mentor_assignment__faculty_id=filters["mentor"])
    if "batch" in filters:
        qs = qs.filter(number=filters["batch"])
    if "q" in filters:
        qs = qs.filter(project__title__icontains=filters["q"])
    if filters.get("type") == "none":
        qs = qs.filter(project__project_type="")
    elif "type" in filters:
        qs = qs.filter(project__project_type=filters["type"])
    if filters.get("domain") == "none":
        qs = qs.filter(project__domain__isnull=True)
    elif "domain" in filters:
        qs = qs.filter(project__domain_id=filters["domain"])
    if filters.get("trl_state") == "default":
        qs = qs.filter(project__trl_updated_at__isnull=True)
    elif "trl" in filters:
        qs = qs.filter(project__current_trl=filters["trl"])
    if filters.get("rank") == "awaiting" and semester is not None:
        released_ids = ResultRelease.objects.filter(review__semester=semester).values("offering_id")
        qs = qs.exclude(project__status=Project.Status.INCOMPLETE).exclude(offering_id__in=released_ids)
    if "status" in filters:
        qs = qs.filter(project__status=filters["status"])
    ach_mode = filters.get("achievements")
    if ach_mode in ("with", "without"):
        has_verified = Achievement.objects.filter(
            project__batch_id=OuterRef("pk"),
            status=Achievement.Status.VERIFIED,
            scope=Achievement.Scope.PROJECT,
        )
        qs = qs.filter(Exists(has_verified) if ach_mode == "with" else ~Exists(has_verified))
    return qs


def _load_participation(batches, *, hod=None) -> dict:
    """{batch_id: (is_prime, tuple[Branch], branch_label)} in at most 2 queries."""
    if hod is not None:
        raw = hod.participation_map(batches)
        return {
            bid: (info.is_prime, info.branches, info.branch_label)
            for bid, info in raw.items()
        }
    prime_ids = [b.pk for b in batches if b.offering.branch_id is None]
    prime_branches = defaultdict(dict)  # batch_id -> {branch_id: Branch}
    if prime_ids:
        for bm in (
            BatchMember.objects.filter(batch_id__in=prime_ids)
            .select_related("enrollment__student__branch")
            .only("batch_id", "enrollment__student__branch__id", "enrollment__student__branch__code", "enrollment__student__branch__name")
        ):
            br = bm.enrollment.student.branch
            prime_branches[bm.batch_id][br.pk] = br
    out = {}
    for b in batches:
        if b.offering.branch_id is not None:
            br = b.offering.branch
            out[b.pk] = (False, (br,), br.code)
        else:
            brs = tuple(sorted(prime_branches.get(b.pk, {}).values(), key=lambda x: x.code))
            label = f"Prime ({', '.join(x.code for x in brs)})" if brs else "Prime"
            out[b.pk] = (True, brs, label)
    return out


def _filters_description(ctx: ReportContext) -> str:
    parts = []
    f = ctx.filters
    if "year" in f:
        match = next((y for y in ctx.year_levels if y.pk == f["year"]), None)
        if match:
            parts.append(f"Year: {match.display_name}")
    if ctx.is_viewer:
        if not ctx.hod.all_branches_selected:
            parts.append(f"Branch: {', '.join(b.code for b in ctx.hod.selected_branches)}")
    elif "branch" in f:
        match = next((b for b in ctx.branches if b.pk == f["branch"]), None)
        if match:
            parts.append(f"Branch: {match.code}")
    if "section" in f:
        match = next((s for s in ctx.sections if s.pk == f["section"]), None)
        if match:
            parts.append(f"Section: {match.label}")
    if "mentor" in f:
        match = next((m for m in ctx.mentors if m.pk == f["mentor"]), None)
        if match:
            parts.append(f"Mentor: {match.user.full_name}")
    if "batch" in f:
        parts.append(f"Batch: {f['batch']}")
    if "q" in f:
        parts.append(f'Title contains: "{f["q"]}"')
    if f.get("type") == "none":
        parts.append("Type: Not set")
    elif "type" in f:
        parts.append(f"Type: {Project.ProjectType(f['type']).label}")
    if f.get("domain") == "none":
        parts.append("Domain: Not set")
    elif "domain" in f:
        match = next((d for d in ctx.domains if d.pk == f["domain"]), None)
        if match:
            parts.append(f"Domain: {match.name}")
    if f.get("trl_state") == "default":
        parts.append("TRL: still at the default")
    elif "trl" in f:
        parts.append(f"TRL: {f['trl']}")
    if f.get("rank") == "awaiting":
        parts.append("Rank: Awaiting release")
    if "status" in f:
        parts.append(f"Status: {Project.Status(f['status']).label}")
    if f.get("achievements") == "with":
        parts.append("Achievements: With achievements")
    elif f.get("achievements") == "without":
        parts.append("Achievements: Without achievements")
    return " · ".join(parts) if parts else "None"


def _build_querystring(ctx: ReportContext) -> str:
    pairs = []
    if ctx.selected_ay is not None:
        pairs.append(("ay", ctx.selected_ay.pk))
    if ctx.semester is not None:
        pairs.append(("semester", ctx.semester.pk))
    if ctx.is_mentor and ctx.can_switch_mentor_scope and ctx.mentor_scope == "sections":
        pairs.append(("scope", "sections"))
    if ctx.is_viewer and not ctx.hod.all_branches_selected:
        for b in ctx.hod.selected_branches:
            pairs.append(("branch", b.pk))
    for key in (
        "year",
        "branch",
        "section",
        "mentor",
        "batch",
        "q",
        "type",
        "domain",
        "trl",
        "trl_state",
        "rank",
        "status",
        "achievements",
    ):
        if key == "branch" and ctx.is_viewer:
            continue
        if key in ctx.filters:
            pairs.append((key, ctx.filters[key]))
    return urlencode(pairs)


def _prime_branches_by_offering(base_qs, offerings):
    """Prime offerings map to the branches of their students. At most two queries."""
    prime_ids = [offering.pk for offering in offerings if offering.branch_id is None]
    by_offering = defaultdict(set)
    branches = {}
    if not prime_ids:
        return by_offering, branches
    pairs = (
        BatchMember.objects.filter(batch__in=base_qs, batch__offering_id__in=prime_ids)
        .values_list("batch__offering_id", "enrollment__student__branch_id")
        .distinct()
    )
    branch_ids = set()
    for offering_id, branch_id in pairs:
        if branch_id:
            by_offering[offering_id].add(branch_id)
            branch_ids.add(branch_id)
    if branch_ids:
        branches = {branch.pk: branch for branch in Branch.objects.filter(pk__in=branch_ids)}
    return by_offering, branches


def _offering_matches(offering, *, year_id, branch_ids, section_id, prime_by_offering):
    if year_id is not None and offering.year_id != year_id:
        return False
    if section_id is not None and offering.section_id != section_id:
        return False
    if branch_ids:
        if offering.branch_id is not None:
            return offering.branch_id in branch_ids
        return bool(prime_by_offering.get(offering.pk, ()) & set(branch_ids))
    return True


def _branches_on(offerings, prime_by_offering, prime_branches):
    found = {}
    for offering in offerings:
        if offering.branch_id is not None:
            found[offering.branch_id] = offering.branch
        else:
            for branch_id in prime_by_offering.get(offering.pk, ()):
                branch = prime_branches.get(branch_id)
                if branch is not None:
                    found[branch_id] = branch
    return found


def resolve_context(request, slug: str) -> ReportContext:
    return context_for(request.user, roles.current_role(request), slug, request.GET)


def context_for(user, role, slug: str, params) -> ReportContext:
    permissions.require(user, "report.project_common")
    report = get_report_for_role(role, slug)
    if report.analytics_only:
        permissions.require(user, "report.project_analytics")

    hod = None
    permitted_branch_ids = None
    permitted_student_ids = None

    is_viewer = role in roles.VIEWERS
    if is_viewer:
        # The Chairman has the reports without the HoD's pages, so not the rule for those.
        rule = "report.project_common" if role == roles.CHAIRMAN else "hod.view"
        hod = hod_scope.resolve_hod_scope(user, params, require_access=True, rule=rule)
        # Validate explicit academic year if passed
        raw_ay = str(params.get("ay", "")).strip()
        if raw_ay:
            ay_id = _plain_int(raw_ay)
            if hod.academic_year is None or ay_id != hod.academic_year.pk:
                raise ActionNotAllowed("You do not have access to the requested academic year.")
        academic_years = [hod.academic_year] if hod.academic_year is not None else []
        selected_ay = hod.academic_year
        semesters = list(hod.eligible_semesters)
        semester = hod.semester
        permitted_branch_ids = set(hod.selected_branch_ids)
        permitted_student_ids = set(
            hod.members_queryset().values_list("enrollment__student_id", flat=True)
        )
    else:
        all_semesters = list(
            _eligible_semesters_qs(user, role).order_by("-academic_year__start_year", "semester_no")
        )
        academic_years = []
        seen_ay = set()
        for s in all_semesters:
            if s.academic_year_id not in seen_ay:
                seen_ay.add(s.academic_year_id)
                academic_years.append(s.academic_year)

        raw_ay = str(params.get("ay", "")).strip()
        raw_sem = str(params.get("semester", "")).strip()
        selected_ay = None
        semester = None

        if raw_sem:
            sem_id = _plain_int(raw_sem)
            semester = next((s for s in all_semesters if s.pk == sem_id), None)
            if semester is None:
                raise ActionNotAllowed("You do not have access to the requested semester.")
            selected_ay = semester.academic_year
            if raw_ay and _plain_int(raw_ay) != selected_ay.pk:
                # User switched Academic Year while an old semester param was still in the query string
                ay_match = next((y for y in academic_years if y.pk == _plain_int(raw_ay)), None)
                if ay_match is None:
                    raise ActionNotAllowed("You do not have access to the requested academic year.")
                selected_ay = ay_match
                ay_sems = [s for s in all_semesters if s.academic_year_id == selected_ay.pk]
                semester = next((s for s in ay_sems if s.status == SemesterProject.Status.ACTIVE), ay_sems[0] if ay_sems else None)
        elif raw_ay:
            ay_id = _plain_int(raw_ay)
            selected_ay = next((y for y in academic_years if y.pk == ay_id), None)
            if selected_ay is None:
                raise ActionNotAllowed("You do not have access to the requested academic year.")
            ay_sems = [s for s in all_semesters if s.academic_year_id == selected_ay.pk]
            semester = next((s for s in ay_sems if s.status == SemesterProject.Status.ACTIVE), ay_sems[0] if ay_sems else None)
        else:
            semester = next(
                (s for s in all_semesters if s.status == SemesterProject.Status.ACTIVE),
                all_semesters[0] if all_semesters else None,
            )
            selected_ay = semester.academic_year if semester else (academic_years[0] if academic_years else None)

        semesters = (
            sorted(
                [s for s in all_semesters if s.academic_year_id == selected_ay.pk],
                key=lambda s: s.semester_no,
            )
            if selected_ay
            else []
        )

    mentor_scope = "batches"
    if role == roles.MENTOR and params.get("scope") == "sections":
        mentor_scope = "sections"

    base_qs, clamped = _base_batches_for_role(user, role, semester, mentor_scope, hod=hod)
    if clamped:
        mentor_scope = "batches"

    offerings = (
        list(
            SectionOffering.objects.filter(pk__in=base_qs.values("offering_id"))
            .select_related("year", "branch", "section")
            .distinct()
        )
        if semester
        else []
    )
    prime_by_offering, prime_branches = _prime_branches_by_offering(base_qs, offerings)
    all_years = sorted({offering.year for offering in offerings}, key=lambda year: year.year_number)
    if is_viewer:
        all_branches = list(hod.assigned_branches)
    else:
        all_branches = branch_choices(_branches_on(offerings, prime_by_offering, prime_branches).values())
    all_sections = section_choices(offering.section for offering in offerings)
    year_by_id = {year.pk: year for year in all_years}
    branch_by_id = {branch.pk: branch for branch in all_branches}
    section_by_id = {section.pk: section for section in all_sections}
    dropped = []

    def take_choice(raw, choices, label):
        text = str(raw or "").strip()
        if not text:
            return None
        chosen = _plain_int(text)
        if chosen not in choices:
            dropped.append(f"{label} {text}")
            return None
        return chosen

    year_id = take_choice(params.get("year"), year_by_id, "Year")
    section_id = take_choice(params.get("section"), section_by_id, "Section")
    branch_id = None if is_viewer else take_choice(params.get("branch"), branch_by_id, "Branch")
    hod_branches = (
        set(hod.selected_branch_ids) if is_viewer and not hod.all_branches_selected else None
    )

    def rows_for(*, year, branches, section):
        return [
            offering
            for offering in offerings
            if _offering_matches(
                offering,
                year_id=year,
                branch_ids=branches,
                section_id=section,
                prime_by_offering=prime_by_offering,
            )
        ]

    def branch_constraint(kind):
        if is_viewer:
            return hod_branches
        if kind == "branch" or branch_id is None:
            return None
        return {branch_id}

    for kind in ("section", "branch", "year"):
        if is_viewer and kind == "branch":
            continue
        current = {"section": section_id, "branch": branch_id, "year": year_id}[kind]
        if current is None:
            continue
        rows = rows_for(
            year=None if kind == "year" else year_id,
            branches=branch_constraint(kind),
            section=None if kind == "section" else section_id,
        )
        if kind == "year":
            kept = current in {offering.year_id for offering in rows}
            label = year_by_id[current].display_name
        elif kind == "section":
            kept = current in {offering.section_id for offering in rows}
            label = section_by_id[current].label
        else:
            kept = current in _branches_on(rows, prime_by_offering, prime_branches)
            label = branch_by_id[current].code
        if kept:
            continue
        dropped.append(label)
        if kind == "section":
            section_id = None
        elif kind == "branch":
            branch_id = None
        else:
            year_id = None

    active_branches = hod_branches if is_viewer else ({branch_id} if branch_id is not None else None)
    year_levels = sorted(
        {offering.year for offering in rows_for(year=None, branches=active_branches, section=section_id)},
        key=lambda year: year.year_number,
    )
    sections = section_choices(
        offering.section for offering in rows_for(year=year_id, branches=active_branches, section=None)
    )
    branch_rows = rows_for(year=year_id, branches=None, section=section_id)
    if is_viewer:
        present = set(_branches_on(branch_rows, prime_by_offering, prime_branches))
        selected_ids = set(hod.selected_branch_ids)
        branches = [
            branch for branch in hod.assigned_branches if branch.pk in present or branch.pk in selected_ids
        ]
    else:
        branches = branch_choices(_branches_on(branch_rows, prime_by_offering, prime_branches).values())

    mentors = (
        list(
            Faculty.objects.filter(mentor_assignments__batches__in=base_qs)
            .select_related("user", "department")
            .distinct()
            .order_by("user__full_name", "employee_id")
        )
        if semester
        else []
    )
    domains = (
        list(
            ProjectDomain.objects.filter(Q(active=True) | Q(projects__batch__in=base_qs))
            .distinct()
            .order_by("name")
        )
        if semester
        else []
    )

    filters = {}
    if year_id is not None:
        filters["year"] = year_id
    if not is_viewer and branch_id is not None:
        filters["branch"] = branch_id
    if section_id is not None:
        filters["section"] = section_id
    raw_mentor = str(params.get("mentor") or "").strip()
    if raw_mentor:
        mentor_id = _plain_int(raw_mentor)
        if mentor_id is not None and mentor_id in {mentor.pk for mentor in mentors}:
            filters["mentor"] = mentor_id
        else:
            dropped.append(f"Mentor {raw_mentor}")
    if (batch_no := _plain_int(params.get("batch"))) is not None:
        filters["batch"] = batch_no
    if q := (params.get("q") or "").strip():
        filters["q"] = q
    raw_type = str(params.get("type") or "").strip()
    if raw_type:
        if raw_type in [*Project.ProjectType.values, "none"]:
            filters["type"] = raw_type
        else:
            dropped.append(f"Project type {raw_type}")
    raw_domain = str(params.get("domain") or "").strip()
    if raw_domain == "none":
        filters["domain"] = "none"
    elif raw_domain:
        domain_id = _plain_int(raw_domain)
        if domain_id is not None and domain_id in {domain.pk for domain in domains}:
            filters["domain"] = domain_id
        else:
            dropped.append(f"Domain {raw_domain}")
    raw_trl_state = str(params.get("trl_state") or "").strip()
    raw_trl = str(params.get("trl") or "").strip()
    if raw_trl_state == "default":
        filters["trl_state"] = "default"
    elif raw_trl_state:
        dropped.append(f"TRL {raw_trl_state}")
    if "trl_state" not in filters and raw_trl:
        trl_level = _plain_int(raw_trl)
        if trl_level is not None and 1 <= trl_level <= 9:
            filters["trl"] = trl_level
        else:
            dropped.append(f"TRL {raw_trl}")
    raw_status = str(params.get("status") or "").strip()
    if raw_status:
        if raw_status in Project.Status.values:
            filters["status"] = raw_status
        else:
            dropped.append(f"Project status {raw_status}")
    raw_achievements = str(params.get("achievements") or "").strip()
    if raw_achievements and raw_achievements != "all":
        if raw_achievements in ("with", "without"):
            filters["achievements"] = raw_achievements
        else:
            dropped.append(f"Achievements {raw_achievements}")
    raw_rank = str(params.get("rank") or "").strip()
    if raw_rank == "awaiting":
        filters["rank"] = "awaiting"
    elif raw_rank:
        dropped.append(f"Rank {raw_rank}")

    filtered_qs = _filter_batches_queryset(base_qs, filters, is_viewer=is_viewer, semester=semester)
    batches = (
        list(
            filtered_qs.select_related(
                "offering__year",
                "offering__branch",
                "offering__section",
                "offering__semester__academic_year",
                "mentor_assignment__faculty__user",
                "mentor_assignment__faculty__department",
                "project__domain",
            ).order_by(
                "offering__year__year_number",
                "offering__branch__code",
                "offering__section__code",
                "number",
            )
        )
        if semester
        else []
    )
    participation = _load_participation(batches, hod=hod)

    if role == roles.MENTOR:
        scope_label = "My Sections" if mentor_scope == "sections" else "My Batches"
    elif role == roles.REVIEWER:
        scope_label = "Projects assigned to you"
    elif role == roles.HOD:
        scope_label = f"HoD · {', '.join(b.code for b in hod.selected_branches)}"
    elif role in roles.LEADERS:
        picked = "" if hod.all_branches_selected else ", ".join(b.code for b in hod.selected_branches)
        scope_label = f"{roles.LABELS[role]} · {picked or 'All branches'}"
    elif role == roles.HEAD:
        scope_label = "Head of Projects · All institution projects"
    else:
        scope_label = "Admin · All institution projects"

    period_label = (
        f"{semester.academic_year.name} · {semester.label}"
        + (" (archived)" if semester.academic_year.status == AcademicYear.Status.ARCHIVED else "")
        + (" (closed)" if semester.is_closed and semester.academic_year.status != AcademicYear.Status.ARCHIVED else "")
        if semester
        else "No semester available"
    )

    advanced_keys = ("mentor", "batch", "q", "type", "domain", "trl", "status", "achievements")
    advanced_count = sum(1 for k in advanced_keys if k in filters)

    ctx = ReportContext(
        user=user,
        role=role,
        report=report,
        hod=hod,
        academic_years=academic_years,
        selected_ay=selected_ay,
        semesters=semesters,
        semester=semester,
        year_levels=year_levels,
        branches=branches,
        sections=sections,
        mentors=mentors,
        domains=domains,
        filters=filters,
        mentor_scope=mentor_scope,
        closed_semester_clamped=clamped,
        batches=batches,
        participation=participation,
        permitted_branch_ids=permitted_branch_ids,
        permitted_student_ids=permitted_student_ids,
        period_label=period_label,
        scope_label=scope_label,
        has_advanced_filters=advanced_count > 0,
        advanced_count=advanced_count,
        dropped=dropped,
    )
    ctx.filters_label = _filters_description(ctx)
    ctx.querystring = _build_querystring(ctx)
    return ctx


def _achievement_counts_by_project(project_ids) -> dict[int, list[int]]:
    """{project_id: [papers, patents, competitions, other]} for distinct verified project records."""
    counts = {pid: [0, 0, 0, 0] for pid in project_ids}
    if not project_ids:
        return counts
    for row in (
        Achievement.objects.filter(
            project_id__in=project_ids,
            status=Achievement.Status.VERIFIED,
            scope=Achievement.Scope.PROJECT,
        )
        .values("project_id", "kind")
        .annotate(n=Count("pk", distinct=True))
    ):
        idx = KIND_INDEX.get(row["kind"])
        if idx is not None:
            counts[row["project_id"]][idx] = row["n"]
    return counts


def _milestone_counts_by_project(semester, project_ids) -> tuple[int, dict[int, int]]:
    """(active_milestone_total, {project_id: approved_count}). Never relies on lazy progress rows."""
    if not semester or not project_ids:
        return 0, {}
    total = MilestoneDefinition.objects.filter(semester=semester, active=True).count()
    if not total:
        return 0, {}
    approved = dict(
        MilestoneProgress.objects.filter(
            project_id__in=project_ids,
            status=MilestoneProgress.Status.APPROVED,
            definition__semester=semester,
            definition__active=True,
        )
        .values("project_id")
        .annotate(n=Count("pk"))
        .values_list("project_id", "n")
    )
    return total, approved


def _batch_rank_map(semester, batches) -> tuple[dict[int, int], set[int]]:
    """Return semester-wide ranks by batch ID and the offerings with a release."""
    if semester is None or not batches:
        return {}, set()
    ranking = ranking_services.compute(semester, "final")
    permitted_ids = {b.pk for b in batches}
    rank_map = {row.batch.pk: row.rank for row in ranking.batches if row.batch.pk in permitted_ids}
    released_offerings = set(
        ResultRelease.objects.filter(review__semester=semester).values_list("offering_id", flat=True)
    )
    return rank_map, released_offerings


def _rank_display(batch, rank_map, released_offerings) -> tuple[object, str]:
    if batch.pk in rank_map:
        return rank_map[batch.pk], "ranked"
    if batch.project.status == Project.Status.INCOMPLETE:
        return "Not ranked · Incomplete", "muted"
    if batch.offering_id not in released_offerings:
        return "Awaiting release", "pending"
    return "Not ranked", "muted"


def _row_identifiers(batch, participation):
    o = batch.offering
    _, _, branch_label = participation[batch.pk]
    mentor = batch.mentor_assignment.faculty.user.full_name if batch.mentor_assignment_id else DASH
    title = batch.project.title.strip() or NOT_SET
    return [roman(o.year.year_number), branch_label, o.section.label, mentor, batch.number, title]


def _filename_stem(ctx: ReportContext) -> str:
    if ctx.semester:
        return f"project-{ctx.report.slug}-{ctx.semester.academic_year.name}-sem{ctx.semester.semester_no}"
    return f"project-{ctx.report.slug}"


def build_profile(ctx: ReportContext) -> ReportResult:
    project_ids = [b.project.pk for b in ctx.batches]
    ach_map = _achievement_counts_by_project(project_ids)
    ms_total, ms_approved = _milestone_counts_by_project(ctx.semester, project_ids)
    rank_map, released_offerings = _batch_rank_map(ctx.semester, ctx.batches)

    headers = [
        "Year",
        "Branch",
        "Section",
        "Mentor Name",
        "Batch No.",
        "Project Title",
        "Milestones",
        "Achievements",
        "TRL",
        "Batch Rank",
        "Status",
    ]
    rows = []
    meta = []
    for b in ctx.batches:
        p = b.project
        ids = _row_identifiers(b, ctx.participation)
        ms_label = f"{ms_approved.get(p.pk, 0)}/{ms_total}" if ms_total else DASH
        ach_total = sum(ach_map.get(p.pk, (0, 0, 0, 0)))
        rank_val, rank_kind = _rank_display(b, rank_map, released_offerings)
        rows.append([*ids, ms_label, ach_total, p.current_trl, rank_val, p.get_status_display()])
        meta.append(
            {
                "trl_default": p.trl_updated_at is None,
                "rank_kind": rank_kind,
                "status_code": p.status,
                "project": p.pk,
            }
        )
    return ReportResult(
        report=ctx.report,
        headers=headers,
        rows=rows,
        row_meta=meta,
        right_cols=(4, 6, 7, 8, 9),
        paginate=True,
        total_distinct_projects=len(ctx.batches),
        filename_stem=_filename_stem(ctx),
    )


def build_trl(ctx: ReportContext) -> ReportResult:
    grouped = {level: [] for level in TRL_LEVELS}
    rows = []
    print_groups = []
    headers = ["Year", "Branch", "Section", "Mentor Name", "Batch No.", "Project Title", "TRL", "TRL Note"]
    print_headers = ["Year", "Branch", "Section", "Mentor Name", "Batch No.", "Project Title", "TRL Note"]

    for b in ctx.batches:
        p = b.project
        ids = _row_identifiers(b, ctx.participation)
        is_default = p.trl_updated_at is None
        note = "Default (not updated)" if is_default else ""
        grouped[p.current_trl].append({"cells": ids, "is_default": is_default, "note": note, "project": p.pk})
        rows.append([*ids, p.current_trl, note])

    groups = []
    trl_summary = []
    for level in TRL_LEVELS:
        items = grouped[level]
        count = len(items)
        trl_summary.append((level, count))
        if items:
            label = f"TRL {level} — {count} project{'s' if count != 1 else ''}"
            groups.append((f"TRL {level}", count, level, items))
            print_groups.append((label, [[*item["cells"], item["note"]] for item in items]))

    return ReportResult(
        report=ctx.report,
        headers=headers,
        rows=rows,
        print_headers=print_headers,
        groups=groups,
        print_groups=print_groups,
        trl_summary=trl_summary,
        right_cols=(4, 6),
        paginate=False,
        total_distinct_projects=len(ctx.batches),
        filename_stem=_filename_stem(ctx),
    )


def build_achievements(ctx: ReportContext) -> ReportResult:
    project_ids = [b.project.pk for b in ctx.batches]
    ach_map = _achievement_counts_by_project(project_ids)
    headers = [
        "Year",
        "Branch",
        "Section",
        "Mentor Name",
        "Batch No.",
        "Project Title",
        "Papers",
        "Patents",
        "Competitions",
        "Other",
    ]
    rows = []
    totals = [0, 0, 0, 0]
    for b in ctx.batches:
        ids = _row_identifiers(b, ctx.participation)
        counts = ach_map.get(b.project.pk, [0, 0, 0, 0])
        for i in range(4):
            totals[i] += counts[i]
        rows.append([*ids, *counts])

    totals_row = [f"Total ({len(ctx.batches)} projects)", "", "", "", "", "", *totals] if ctx.batches else None
    return ReportResult(
        report=ctx.report,
        headers=headers,
        rows=rows,
        row_meta=[{"project": b.project.pk} for b in ctx.batches],
        totals_row=totals_row,
        right_cols=(4, 6, 7, 8, 9),
        paginate=True,
        total_distinct_projects=len(ctx.batches),
        filename_stem=_filename_stem(ctx),
    )


def _released_student_marks(ctx: ReportContext):
    """Released mark pairs for the filtered batches: (batch id, offering id, student id, scaled score, scale max).

    A pair is kept when the review and offering are released, the evaluation is submitted, and the student
    is on that evaluation's roster. A Head of Department only keeps students in the selected branches.
    """
    if ctx.semester is None or not ctx.batches:
        return []
    released = set(
        ResultRelease.objects.filter(review__semester=ctx.semester).values_list("review_id", "offering_id")
    )
    if not released:
        return []
    released_offerings = {o for _, o in released}
    target_batches = [b for b in ctx.batches if b.offering_id in released_offerings]
    if not target_batches:
        return []
    batch_ids = [b.pk for b in target_batches]
    batches_by_id = {
        b.pk: b
        for b in Batch.objects.filter(pk__in=batch_ids)
        .select_related("offering")
        .prefetch_related(Prefetch("members", queryset=BatchMember.objects.select_related("enrollment__student__user")))
    }
    evaluations = (
        Evaluation.objects.filter(
            batch_id__in=batch_ids,
            review_id__in={r for r, _ in released},
            status=Evaluation.Status.SUBMITTED,
        )
        .select_related("rubric", "review")
        .prefetch_related(
            "rubric__sections__criteria",
            "marks",
            "absences",
            "roster__enrollment__student__user",
            "review__seats__member__enrollment__student__user",
        )
    )
    permitted_students = ctx.permitted_student_ids
    records = []
    for ev in evaluations:
        batch = batches_by_id[ev.batch_id]
        ev.batch = batch
        if (ev.review_id, batch.offering_id) not in released:
            continue
        scale_max = ev.scale_max
        for score in student_scores(ev):
            student_id = score.member.enrollment.student_id
            if permitted_students is not None and student_id not in permitted_students:
                continue
            records.append((batch.pk, batch.offering_id, student_id, score.scaled, scale_max))
    return records


def _student_branch_map(ctx: ReportContext, batch_ids) -> dict[int, int]:
    """{student_id: branch_id} for students appearing in prime/target batches."""
    if not batch_ids:
        return {}
    qs = BatchMember.objects.filter(batch_id__in=batch_ids)
    if ctx.permitted_student_ids is not None:
        qs = qs.filter(enrollment__student_id__in=ctx.permitted_student_ids)
    return dict(qs.values_list("enrollment__student_id", "enrollment__student__branch_id"))


def _student_pcts(mark_records, key_fn=None) -> dict:
    """Compute per-student (sum scaled / sum max * 100), grouped by key_fn(record) -> hashable."""
    sums = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for rec in mark_records:
        _, _, student_id, scaled, scale_max = rec
        group_key = key_fn(rec) if key_fn else None
        pair = sums[(group_key, student_id)]
        pair[0] += scaled
        pair[1] += scale_max
    out = defaultdict(list)
    for (group_key, _), (scored, out_of) in sums.items():
        if out_of:
            out[group_key].append(scored * Decimal(100) / out_of)
    return out


def build_performance(ctx: ReportContext, group_by: str) -> ReportResult:
    group_header = {
        "branch": "Branch",
        "year": "Year of Study",
        "section": "Section",
        "mentor": "Mentor Name",
    }[group_by]

    headers = [
        group_header,
        "Total projects",
        "Completed",
        "Completion %",
        "Incomplete",
        "Milestone %",
        "Average TRL",
        "Average released marks",
        "Papers",
        "Patents",
        "Competitions",
        "Other",
        "Projects with achievements %",
    ]

    if not ctx.batches:
        return ReportResult(
            report=ctx.report,
            headers=headers,
            rows=[],
            header_groups=list(PERFORMANCE_GROUPS),
            right_cols=tuple(range(1, len(headers))),
            total_distinct_projects=0,
            filename_stem=_filename_stem(ctx),
        )

    project_ids = [b.project.pk for b in ctx.batches]
    ach_map = _achievement_counts_by_project(project_ids)
    ms_total, ms_approved = _milestone_counts_by_project(ctx.semester, project_ids)
    mark_records = _released_student_marks(ctx)

    groups_map = {}  # key -> (sort_key, display_label, list[Batch])
    batch_to_keys = defaultdict(list)
    overlap_batches = 0

    if group_by == "branch":
        for b in ctx.batches:
            _, brs, _ = ctx.participation[b.pk]
            target_branches = brs
            # A branch filter keeps only that branch's share of a Prime project.
            if not ctx.is_viewer and "branch" in ctx.filters:
                target_branches = tuple(br for br in brs if br.pk == ctx.filters["branch"])
            if len(target_branches) > 1:
                overlap_batches += 1
            for br in target_branches:
                if br.pk not in groups_map:
                    groups_map[br.pk] = (br.code, br.code, [])
                groups_map[br.pk][2].append(b)
                batch_to_keys[b.pk].append(br.pk)
    elif group_by == "year":
        for b in ctx.batches:
            y = b.offering.year
            if y.pk not in groups_map:
                groups_map[y.pk] = (y.year_number, y.display_name, [])
            groups_map[y.pk][2].append(b)
            batch_to_keys[b.pk].append(y.pk)
    elif group_by == "section":
        for b in ctx.batches:
            o = b.offering
            _, _, br_label = ctx.participation[b.pk]
            label = f"{roman(o.year.year_number)} · {br_label} · {o.section.label}"
            sort_key = (o.year.year_number, br_label, o.section.code, o.pk)
            if o.pk not in groups_map:
                groups_map[o.pk] = (sort_key, label, [])
            groups_map[o.pk][2].append(b)
            batch_to_keys[b.pk].append(o.pk)
    elif group_by == "mentor":
        for b in ctx.batches:
            if b.mentor_assignment_id:
                fac = b.mentor_assignment.faculty
                key = fac.pk
                label = f"{fac.user.full_name} ({fac.employee_id})"
                sort_key = (0, fac.user.full_name.lower(), fac.employee_id, fac.pk)
            else:
                key = None
                label = "Unassigned"
                sort_key = (1, "", "", 0)
            if key not in groups_map:
                groups_map[key] = (sort_key, label, [])
            groups_map[key][2].append(b)
            batch_to_keys[b.pk].append(key)

    batch_lookup = {b.pk: b for b in ctx.batches}
    if group_by == "branch":
        prime_batch_ids = [b.pk for b in ctx.batches if ctx.participation[b.pk][0]]
        student_branch = _student_branch_map(ctx, prime_batch_ids) if prime_batch_ids else {}
        missing_students = {rec[2] for rec in mark_records if rec[0] in prime_batch_ids and rec[2] not in student_branch}
        if missing_students:
            from apps.academics.models import Student

            student_branch.update(
                dict(Student.objects.filter(pk__in=missing_students).values_list("pk", "branch_id"))
            )

        def marks_key(rec):
            bid, _, sid, _, _ = rec
            if bid in prime_batch_ids:
                br_id = student_branch.get(sid)
                if br_id in groups_map:
                    return br_id
                return "__skip__"
            return batch_to_keys[bid][0] if batch_to_keys[bid] else "__skip__"

        pcts_by_group = _student_pcts([r for r in mark_records if marks_key(r) != "__skip__"], key_fn=marks_key)
    elif group_by == "section":
        pcts_by_group = _student_pcts(mark_records, key_fn=lambda rec: rec[1])
    elif group_by == "year":
        pcts_by_group = _student_pcts(mark_records, key_fn=lambda rec: batch_lookup[rec[0]].offering.year_id)
    else:  # mentor
        pcts_by_group = _student_pcts(
            mark_records,
            key_fn=lambda rec: batch_lookup[rec[0]].mentor_assignment.faculty_id
            if batch_lookup[rec[0]].mentor_assignment_id
            else None,
        )

    def summarize_group(label, group_batches, student_pct_list):
        distinct_batches = {b.pk: b for b in group_batches}
        total = len(distinct_batches)
        completed = sum(1 for b in distinct_batches.values() if b.project.status == Project.Status.COMPLETED)
        incomplete = sum(1 for b in distinct_batches.values() if b.project.status == Project.Status.INCOMPLETE)
        ms_done = sum(ms_approved.get(b.project.pk, 0) for b in distinct_batches.values())
        ms_den = total * ms_total
        trl_sum = sum(b.project.current_trl for b in distinct_batches.values())
        papers = patents = comps = other = with_ach = 0
        for b in distinct_batches.values():
            c = ach_map.get(b.project.pk, (0, 0, 0, 0))
            papers += c[0]
            patents += c[1]
            comps += c[2]
            other += c[3]
            if any(c):
                with_ach += 1
        return [
            label,
            total,
            completed,
            _fmt_pct(completed, total),
            incomplete,
            _fmt_pct(ms_done, ms_den),
            _fmt_avg(trl_sum, total),
            _fmt_avg_marks(student_pct_list),
            papers,
            patents,
            comps,
            other,
            _fmt_pct(with_ach, total),
        ]

    rows = [
        summarize_group(label, grp_batches, pcts_by_group.get(key, []))
        for key, (_, label, grp_batches) in sorted(groups_map.items(), key=lambda item: item[1][0])
    ]

    overall_pcts = _student_pcts(mark_records).get(None, [])
    totals_row = summarize_group("Overall (distinct)", ctx.batches, overall_pcts)

    overlap_note = ""
    if group_by == "branch" and overlap_batches:
        overlap_note = (
            f"Shared Prime projects ({overlap_batches}) count once in each participating branch "
            "and once in Overall (distinct)."
        )
    return ReportResult(
        report=ctx.report,
        headers=headers,
        rows=rows,
        totals_row=totals_row,
        header_groups=list(PERFORMANCE_GROUPS),
        overlap_note=overlap_note,
        right_cols=tuple(range(1, len(headers))),
        paginate=False,
        total_distinct_projects=len(ctx.batches),
        filename_stem=_filename_stem(ctx),
    )


def _normalized_technologies(raw: str) -> list[tuple[str, str]]:
    """Return unique (lower_key, trimmed_display) technologies for a single project."""
    if not raw or not raw.strip():
        return [("__not_set__", NOT_SET)]
    seen = {}
    for token in raw.split(","):
        cleaned = token.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen[key] = cleaned
    return list(seen.items()) if seen else [("__not_set__", NOT_SET)]


def _bucket(groups, labels, key, label, batch):
    labels.setdefault(key, label)
    groups[key].append(batch)


def build_analysis(ctx: ReportContext, group_by: str) -> ReportResult:
    group_header = {
        "domain": "Domain",
        "technology": "Technology",
        "project-type": "Project Type",
    }[group_by]
    headers = [group_header, "Projects", "Share", "Completed", "Average TRL", "Achievements"]

    if not ctx.batches:
        return ReportResult(
            report=ctx.report,
            headers=headers,
            rows=[],
            right_cols=(1, 2, 3, 4, 5),
            total_distinct_projects=0,
            filename_stem=_filename_stem(ctx),
        )

    project_ids = [b.project.pk for b in ctx.batches]
    ach_map = _achievement_counts_by_project(project_ids)
    total_distinct = len(ctx.batches)

    groups_batches = defaultdict(list)
    display_labels = {}
    multi_tech_projects = 0

    if group_by == "domain":
        for b in ctx.batches:
            if b.project.domain_id:
                _bucket(groups_batches, display_labels, b.project.domain.name.lower(), b.project.domain.name, b)
            else:
                _bucket(groups_batches, display_labels, "__not_set__", NOT_SET, b)
    elif group_by == "project-type":
        for b in ctx.batches:
            if b.project.project_type:
                _bucket(
                    groups_batches,
                    display_labels,
                    b.project.project_type,
                    b.project.get_project_type_display(),
                    b,
                )
            else:
                _bucket(groups_batches, display_labels, "__not_set__", NOT_SET, b)
    elif group_by == "technology":
        casing_votes = defaultdict(Counter)
        for b in ctx.batches:
            techs = _normalized_technologies(b.project.technologies)
            if len(techs) > 1:
                multi_tech_projects += 1
            for key, label in techs:
                casing_votes[key][label] += 1
                groups_batches[key].append(b)
        for key, counter in casing_votes.items():
            # Pick the most frequently used casing (ties broken alphabetically)
            display_labels[key] = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]

    def sort_key(item):
        key, grp = item
        return (1 if key == "__not_set__" else 0, -len(grp), display_labels[key].lower())

    rows = []
    for key, grp in sorted(groups_batches.items(), key=sort_key):
        count = len(grp)
        completed = sum(1 for b in grp if b.project.status == Project.Status.COMPLETED)
        trl_sum = sum(b.project.current_trl for b in grp)
        ach_total = sum(sum(ach_map.get(b.project.pk, (0, 0, 0, 0))) for b in grp)
        rows.append(
            [
                display_labels[key],
                count,
                _fmt_pct(count, total_distinct),
                completed,
                _fmt_avg(trl_sum, count),
                ach_total,
            ]
        )

    all_completed = sum(1 for b in ctx.batches if b.project.status == Project.Status.COMPLETED)
    all_trl = sum(b.project.current_trl for b in ctx.batches)
    all_ach = sum(sum(ach_map.get(b.project.pk, (0, 0, 0, 0))) for b in ctx.batches)
    totals_row = [
        "Overall (distinct)",
        total_distinct,
        _fmt_pct(total_distinct, total_distinct),
        all_completed,
        _fmt_avg(all_trl, total_distinct),
        all_ach,
    ]

    overlap_note = ""
    if group_by == "technology" and multi_tech_projects:
        overlap_note = (
            f"Projects using multiple technologies ({multi_tech_projects}) count once per technology. "
            "Group shares may add up to more than 100%. Overall counts each project once."
        )
    return ReportResult(
        report=ctx.report,
        headers=headers,
        rows=rows,
        totals_row=totals_row,
        overlap_note=overlap_note,
        right_cols=(1, 2, 3, 4, 5),
        paginate=False,
        total_distinct_projects=total_distinct,
        filename_stem=_filename_stem(ctx),
    )


def _empty_message(ctx: ReportContext) -> str:
    if ctx.semester is None:
        return "No semester is available for your current role."
    if ctx.filters_label != "None":
        return "No projects match the selected filters."
    return "No projects in this scope for the selected semester."


def build_report(ctx: ReportContext) -> ReportResult:
    slug = ctx.report.slug
    if slug == "profile":
        result = build_profile(ctx)
    elif slug == "trl":
        result = build_trl(ctx)
    elif slug == "achievements":
        result = build_achievements(ctx)
    elif slug in ("branch", "year", "section", "mentor"):
        result = build_performance(ctx, slug)
    elif slug in ("domain", "technology", "project-type"):
        result = build_analysis(ctx, slug)
    else:
        raise ActionNotAllowed("That report does not exist.")
    result.empty_message = _empty_message(ctx)
    return result
