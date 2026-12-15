from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from apps.academics.models import Branch, Faculty, Section, Student, YearDefinition
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.projects.models import Project
from apps.projects.policies import is_own_mentor
from apps.reports.excel import respond, safe_filename
from apps.years.models import AcademicYear

from . import cohort, reports, services
from .forms import AchievementForm
from .models import Achievement

PAGE_SIZE = 50
COHORT_FILTERS = {  # GET key → lookup on the row's Batch
    "year_level": "offering__year_id",
    "semester": "offering__semester__semester_no",
    "section": "offering__section_id",
    "mentor": "mentor_assignment__faculty_id",
}


def _mentors(academic_year):
    """Faculty who mentor a Batch: in the chosen academic year, else in any."""
    qs = Faculty.objects.filter(mentor_assignments__batches__isnull=False)
    if academic_year.isdigit():
        qs = qs.filter(mentor_assignments__offering__semester__academic_year_id=int(academic_year))
    return qs.distinct().select_related("user", "department").order_by("user__full_name")


def _rows(qs):
    return qs.select_related(*(f"project__batch__{f}" for f in cohort.BATCH_FIELDS)).prefetch_related(
        "students__user", "students__branch", "students__current_year", "students__current_section"
    )


LIST_ROLES = (roles.STUDENT, roles.MENTOR, roles.ADMIN, roles.HEAD)


@login_required
def list_page(request):
    user = request.user
    role = roles.current_role(request)
    context = {"role": role, "filters": {}}
    if role == roles.STUDENT:
        mine = Achievement.objects.filter(students__user=user) | Achievement.objects.filter(submitted_by=user)
        context["items"] = _rows(services.visible_project_records(user, mine.distinct()))
        context["can_record"] = can(user, "achievement.submit")
        if context["items"].exists():  # an empty portfolio prints nothing
            context["portfolio_link"] = reverse("achievements:report", args=["portfolio"])
    elif role in LIST_ROLES:
        if role != roles.HEAD:  # the Head reads every achievement but verifies none
            context["queue"] = _rows(services.queue_for(user))
        if role != roles.MENTOR and can(user, "achievement.report"):
            context["reports_link"] = reverse("reports:index") + "#achievements"
        if role == roles.MENTOR:
            verified = services.mentor_scope(user).filter(status=Achievement.Status.VERIFIED)
            context["items"] = _rows(verified)
            context["batches_report_link"] = reverse("achievements:report", args=["mentor-wise"])
        else:
            keys = ("year", "year_level", "branch", "semester", "section", "mentor", "kind", "status")
            filters = {k: request.GET.get(k, "") for k in keys}
            qs = Achievement.objects.all()
            if filters["year"].isdigit():
                qs = qs.filter(academic_year_id=int(filters["year"]))
            if filters["branch"].isdigit():
                qs = qs.filter(students__branch_id=int(filters["branch"]))
            # Year, Semester, Section and Mentor match the row's Batch, as the table shows them.
            on_batch = {
                lookup: int(filters[key])
                for key, lookup in COHORT_FILTERS.items()
                if filters[key].isascii() and filters[key].isdigit() and len(filters[key]) <= 9
            }
            if on_batch:
                qs = qs.filter(cohort.where(**on_batch))
            if filters["kind"] in Achievement.Kind.values:
                qs = qs.filter(kind=filters["kind"])
            if filters["status"] in Achievement.Status.values:
                qs = qs.filter(status=filters["status"])
            page = Paginator(_rows(qs.distinct()), PAGE_SIZE).get_page(request.GET.get("page"))
            query = request.GET.copy()
            query.pop("page", None)
            context.update(
                items=page,
                page=page,
                query=query.urlencode(),
                filters=filters,
                years=AcademicYear.objects.order_by("-start_year"),
                year_levels=YearDefinition.objects.order_by("year_number"),
                branches=Branch.objects.order_by("code"),
                semesters=[(1, "Semester I"), (2, "Semester II")],
                sections=Section.objects.in_display_order(),
                mentors=_mentors(filters["year"]),
                kinds=Achievement.Kind.choices,
                statuses=Achievement.Status.choices,
            )
    else:
        raise ActionNotAllowed("You cannot open this page.")
    # Year, Branch, Semester, Section and Mentor for each row, in a fixed number of queries.
    if "queue" in context:
        context["queue"] = cohort.attach(context["queue"])
    if "page" in context:
        context["page"].object_list = cohort.attach(context["page"].object_list)
    elif "items" in context:
        context["items"] = cohort.attach(context["items"])
    return render(request, "achievements/list.html", context)


def _save(request, form, achievement=None):
    data = dict(form.cleaned_data)
    students = data.pop("students")
    proof = data.pop("proof")
    if achievement is None:
        return services.submit(request.user, data, students, proof, project=form.project)
    return services.update(request.user, achievement, data, students, proof)


def _student_of(user):
    """The signed-in Student; 404 for users without a student profile."""
    student = Student.objects.filter(user=user).first()
    if student is None:
        raise Http404
    return student


def _form_page(request, achievement, project):
    student = _student_of(request.user)
    form = AchievementForm(
        request.POST or None, request.FILES or None, instance=achievement, student=student, project=project
    )
    if request.method == "POST" and form.is_valid():
        try:
            saved = _save(request, form, achievement)
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        else:
            messages.success(request, "Achievement saved." if achievement else "Achievement recorded.")
            return redirect("achievements:detail", saved.pk)
    projects = Project.objects.filter(
        batch__members__enrollment__student=student,
        batch__offering__semester__academic_year__status=AcademicYear.Status.ACTIVE,
        batch__offering__semester__status="ACTIVE",
    ).select_related("batch")
    return render(
        request,
        "achievements/form.html",
        {"form": form, "achievement": achievement, "project": project, "projects": projects},
    )


@login_required
def new(request):
    require(request.user, "achievement.submit")
    student = _student_of(request.user)
    project = None
    pk = request.GET.get("project", "")
    if pk.isdigit():
        project = get_object_or_404(Project, pk=int(pk), batch__members__enrollment__student=student)
        require(request.user, "project.view", project)
    return _form_page(request, None, project)


@login_required
def edit(request, pk):
    achievement = get_object_or_404(Achievement, pk=pk)
    require(request.user, "achievement.edit_own", achievement)
    return _form_page(request, achievement, achievement.project)


def _safe_next(request):
    target = request.POST.get("next") or request.GET.get("next") or ""
    ok = url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return target if ok else ""


@login_required
def detail(request, pk):
    achievement = get_object_or_404(Achievement.objects.prefetch_related("students__user"), pk=pk)
    user = request.user
    require(user, "achievement.view", achievement)
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "verify":
                services.verify(user, achievement)
                messages.success(request, "Achievement verified.")
            elif action == "reject":
                services.reject(user, achievement, request.POST.get("reason"))
                messages.success(request, "Achievement rejected.")
            elif action == "reopen":
                services.reopen(user, achievement)
                messages.success(request, "Achievement reopened.")
            elif action == "withdraw":
                services.withdraw(user, achievement)
                messages.success(request, "Achievement withdrawn.")
                return redirect("achievements:list")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect(_safe_next(request) or reverse("achievements:detail", args=[pk]))
    can_edit = can(user, "achievement.edit_own", achievement)
    return render(
        request,
        "achievements/detail.html",
        {
            "a": achievement,
            "next": _safe_next(request),
            "can_verify": can(user, "achievement.verify", achievement),
            "can_reopen": can(user, "achievement.reopen", achievement),
            "can_edit": can_edit,
            # The edit form is the Student's own (edit() 404s without a student profile), so Edit shows only then.
            "can_open_form": can_edit and Student.objects.filter(user=user).exists(),
            # The list is closed to some roles (a Reviewer), so they go back to the project's tab instead.
            "may_open_list": roles.current_role(request) in LIST_ROLES,
        },
    )


def project_achievements_tab(request, project):
    """Project page tab: verified achievements, plus the viewer's own pending ones."""
    user = request.user
    qs = _rows(Achievement.objects.filter(project=project)).order_by("-achieved_on", "-pk")
    verified = list(qs.filter(status=Achievement.Status.VERIFIED))
    own = Q(students__user=user) | Q(submitted_by=user)
    mine = list(qs.exclude(status=Achievement.Status.VERIFIED).filter(own).distinct())
    is_member = project.batch.members.filter(enrollment__student__user=user).exists()
    is_mentor = is_own_mentor(user, project)
    return {
        "verified": verified,
        "mine": mine,
        "may_record": is_member and not project.semester.is_closed and can(user, "achievement.submit"),
        "batch_report_link": (
            f"{reverse('achievements:report', args=['batch'])}?project={project.pk}"
            if is_mentor or can(user, "achievement.report")
            else ""
        ),
    }


def _mentors_student(user, student):
    return Student.objects.filter(
        pk=student.pk,
        enrollments__membership__batch__mentor_assignment__faculty__user=user,
        enrollments__membership__batch__mentor_assignment__active=True,
    ).exists()


def _may_open_portfolio(user, student):
    if student.user_id == user.pk or can(user, "achievement.report"):
        return True
    if user.has_role(roles.MENTOR):
        return services.mentor_scope(user).filter(students=student).exists() or _mentors_student(user, student)
    return False


def _report_queryset(request, slug):
    """The achievements a report covers, after the per-report access rule. Raises ActionNotAllowed or Http404."""
    user = request.user
    if slug in ("mentor-wise", "batch"):
        qs = reports.filtered(request, force_status=True)
        if can(user, "achievement.report"):
            return qs
        if user.has_role(roles.MENTOR):
            return qs.filter(pk__in=services.mentor_scope(user).values("pk"))
        raise ActionNotAllowed("You cannot open this report.")
    if slug == "portfolio":
        student = reports.portfolio_student(request)
        if student is None:
            if can(user, "achievement.report"):
                raise Http404
            raise ActionNotAllowed("You cannot open this report.")
        if not _may_open_portfolio(user, student):
            raise ActionNotAllowed("You cannot open this report.")
        return services.visible_project_records(user, reports.filtered(request, force_status=True))
    require(user, "achievement.report")
    if slug == "verification":
        return reports.filtered(request, default_status=(Achievement.Status.SUBMITTED, Achievement.Status.REJECTED))
    return reports.filtered(request, force_status=True)


@login_required
def report(request, slug):
    builder = reports.BUILDERS.get(slug)
    if builder is None:
        raise Http404
    queryset = _report_queryset(request, slug)
    title, headers, rows = builder(request, queryset)
    year = reports.year_name(request)
    filename = safe_filename(f"achievements-{slug}" + (f"-{year}" if year else ""))
    extra = {}
    if slug != "verification":  # the printout says what the index says: only verified achievements count
        waiting = Achievement.objects.filter(status=Achievement.Status.SUBMITTED).count()
        extra["print_note"] = "Verified achievements only." + (
            f" {waiting} awaiting verification are not counted." if waiting else ""
        )
    if slug == "summary":  # 15 columns do not fit a page: print it one row per measure
        extra["transposed"] = reports.summary_by_measure(rows)
    return respond(request, title, headers, rows, filename, **extra)
