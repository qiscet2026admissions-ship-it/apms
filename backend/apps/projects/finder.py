"""Find projects: context selector and search, within each role's scope (UC-22, BR-276..BR-282).

Academic Year → Semester → Year → Branch → Section → Batch. Head and Admin reach every
academic year, archived ones included (BR-274, BR-278); Mentors and Reviewers work in the
active year; students only ever see their own Batch (BR-279).
"""

from dataclasses import dataclass, field

from django.db.models import Q

from apps.academics.models import Branch, Section, YearDefinition, section_choices
from apps.core import roles
from apps.years.access import closed_semesters, visible_semesters
from apps.years.models import AcademicYear, SemesterProject

from .models import Project


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def sees_everything(user):
    return user.has_role(roles.HEAD) or user.has_role(roles.ADMIN)


def scoped(user, qs=None):
    """Projects the user may find (BR-279..BR-282)."""
    qs = Project.objects.all() if qs is None else qs
    if sees_everything(user):
        return qs
    historical = closed_semesters("batch__offering__semester__")
    mentor = Q(
        batch__offering__mentor_assignments__faculty__user=user, batch__offering__mentor_assignments__active=True
    )
    reviewer = Q(batch__reviewer_assignments__reviewer__user=user)
    student = Q(batch__members__enrollment__student__user=user)
    active = Q(batch__offering__semester__academic_year__status=AcademicYear.Status.ACTIVE)
    visible = active & ~historical & (mentor | reviewer | student)
    if user.has_role(roles.MENTOR):
        visible |= historical & Q(batch__mentor_assignment__faculty__user=user)
    return qs.filter(visible).distinct()


def search(qs, text):
    """Roll Number, student name, Batch number, Mentor, Reviewer, title, technologies, keywords or domain (UC-22)."""
    text = text.strip()
    if not text:
        return qs
    if text.isdigit() and len(text) <= 3:  # a short number is a Batch number, not part of a Roll Number
        return qs.filter(batch__number=int(text))
    match = (
        Q(title__icontains=text)
        | Q(technologies__icontains=text)
        | Q(keywords__icontains=text)
        | Q(domain__name__icontains=text)
        | Q(batch__members__enrollment__student__roll_number__icontains=text)
        | Q(batch__members__enrollment__student__user__full_name__icontains=text)
        | Q(batch__mentor_assignment__faculty__user__full_name__icontains=text)
        | Q(batch__mentor_assignment__faculty__employee_id__iexact=text)
        | Q(batch__reviewer_assignments__reviewer__user__full_name__icontains=text)
    )
    words = text.lower().removeprefix("batch").strip()
    if _int(words) is not None:
        match |= Q(batch__number=_int(words))
    return qs.filter(match).distinct()


@dataclass
class Context:
    years: list = field(default_factory=list)
    year: object = None
    semesters: list = field(default_factory=list)
    semester: object = None
    year_levels: list = field(default_factory=list)
    branches: list = field(default_factory=list)
    sections: list = field(default_factory=list)
    filters: dict = field(default_factory=dict)


def context(user, params):
    """Selector options and choices from the query string (ay, sem, year, branch, section, q)."""
    statuses = [AcademicYear.Status.ACTIVE]
    if sees_everything(user):
        statuses.append(AcademicYear.Status.ARCHIVED)
    visible = Q(status__in=statuses)
    if user.has_role(roles.MENTOR):
        visible |= Q(
            status=AcademicYear.Status.ARCHIVED, semesters__offerings__batches__mentor_assignment__faculty__user=user
        )
    years = list(AcademicYear.objects.filter(visible).distinct().order_by("-start_year"))
    ctx = Context(years=years)
    ctx.year = next((y for y in years if y.pk == _int(params.get("ay"))), None) or next(
        (y for y in years if y.status == AcademicYear.Status.ACTIVE), years[0] if years else None
    )
    if ctx.year is None:
        return ctx
    ctx.semesters = list(visible_semesters(user, ctx.year.semesters.order_by("semester_no")))
    if not ctx.semesters:
        return ctx
    ctx.semester = next((s for s in ctx.semesters if s.pk == _int(params.get("sem"))), None) or next(
        (s for s in ctx.semesters if s.status == SemesterProject.Status.ACTIVE),
        next((s for s in reversed(ctx.semesters) if s.offerings.exists()), ctx.semesters[0]),
    )
    # Options come from the Batches this user can see, so a Mentor is not offered Branches they have no Batch in.
    visible = scoped(user, Project.objects.filter(batch__offering__semester=ctx.semester))
    offerings = ctx.semester.offerings.filter(pk__in=visible.values("batch__offering"))
    ctx.year_levels = list(YearDefinition.objects.filter(sectionoffering__in=offerings).distinct())
    ctx.branches = list(Branch.objects.filter(sectionoffering__in=offerings).distinct())
    ctx.sections = section_choices(Section.objects.filter(sectionoffering__in=offerings).distinct())

    def offered(value, choices):  # a filter left over from another semester shows "All", so it must not apply
        return value if value in {c.pk for c in choices} else None

    ctx.filters = {
        "year": offered(_int(params.get("year")), ctx.year_levels),
        "branch": offered(_int(params.get("branch")), ctx.branches),
        "section": offered(_int(params.get("section")), ctx.sections),
        "q": (params.get("q") or "").strip(),
    }
    untouched = not any(k in params for k in ("year", "branch", "section", "q"))
    if untouched and sees_everything(user) and ctx.year_levels:  # open on one Year, not every project
        ctx.filters["year"] = min(ctx.year_levels, key=lambda y: y.year_number).pk
    return ctx


def find(user, ctx):
    """Projects for the chosen context, search applied, in Section and Batch order."""
    if ctx.semester is None:
        return Project.objects.none()
    qs = scoped(user, Project.objects.filter(batch__offering__semester=ctx.semester))
    f = ctx.filters
    if f["year"]:
        qs = qs.filter(batch__offering__year_id=f["year"])
    if f["branch"]:
        qs = qs.filter(batch__offering__branch_id=f["branch"])
    if f["section"]:
        qs = qs.filter(batch__offering__section_id=f["section"])
    qs = search(qs, f["q"])
    return qs.select_related(
        "batch__offering__year",
        "batch__offering__branch",
        "batch__offering__section",
        "batch__offering__semester__academic_year",
        "batch__mentor_assignment__faculty__user",
    ).order_by(
        "batch__offering__year__year_number",
        "batch__offering__branch__code",
        "batch__offering__section__code",
        "batch__number",
    )
