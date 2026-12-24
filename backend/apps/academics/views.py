import csv
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import ProtectedError, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.audit.services import record
from apps.batches.services import left_out
from apps.core import roles
from apps.core.navigation import safe_next
from apps.core.permissions import ActionNotAllowed, can, require
from apps.dashboard.services import active_semester
from apps.reviews.forms_schedule import VenueModelForm
from apps.reviews.models import Venue

from . import services
from .forms import (
    BranchForm,
    DepartmentForm,
    FacultyCreateForm,
    FacultyEditForm,
    FacultyStatusForm,
    ImportForm,
    ProjectDomainForm,
    PromotionFilterForm,
    SectionForm,
    StudentCreateForm,
    StudentEditForm,
    StudentStatusForm,
    YearForm,
)
from .models import (
    Branch,
    Department,
    Faculty,
    ProjectDomain,
    Section,
    Student,
    YearDefinition,
    section_order_case,
)

# ------------------------------------------------------------ master data

MASTER = {
    "department": (Department, DepartmentForm, "Department"),
    "branch": (Branch, BranchForm, "Branch"),
    "year": (YearDefinition, YearForm, "Year"),
    "section": (Section, SectionForm, "Section"),
    "venue": (Venue, VenueModelForm, "Venue"),
    "domain": (ProjectDomain, ProjectDomainForm, "Project domain"),
}
DELETABLE = {"venue", "domain"}  # the others are referenced everywhere; they are deactivated, never deleted


def _master(kind):
    if kind not in MASTER:
        raise Http404
    return MASTER[kind]


@login_required
def master_data(request):
    if request.user.has_role(roles.HOD):
        raise ActionNotAllowed("Your role does not allow this action.")
    departments = list(Department.objects.all())
    branches = list(Branch.objects.select_related("department"))
    # Branches show as their own card only while they differ from the Departments.
    same = [(d.code, d.name, d.active) for d in departments] == [(b.code, b.name, b.active) for b in branches] and all(
        b.department.code == b.code for b in branches
    )
    return render(
        request,
        "academics/master_data.html",
        {
            "departments": departments,
            "branches": branches,
            "branches_same": same,
            "years": YearDefinition.objects.all(),
            "sections": Section.objects.in_display_order(),
            "venues": Venue.objects.all(),
            "domains": ProjectDomain.objects.all(),
            "may_manage": can(request.user, "masterdata.manage"),
        },
    )


@login_required
def master_form(request, kind, pk=None):
    model, form_class, label = _master(kind)
    require(request.user, "masterdata.manage")
    instance = get_object_or_404(model, pk=pk) if pk else None
    form = form_class(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        if kind == "venue" and obj.project_room_id:
            from apps.stock.services import align_room_with_venue

            align_room_with_venue(obj)
        new = {k: str(v) for k, v in form.cleaned_data.items()}
        record(request.user, f"{kind}.{'edit' if pk else 'create'}", obj, new=new)
        messages.success(request, f"{label} saved.")
        return redirect("academics:master_data")
    return render(request, "academics/master_form.html", {"form": form, "label": label, "instance": instance})


@login_required
@require_POST
def master_toggle(request, kind, pk):
    model, _, label = _master(kind)
    require(request.user, "masterdata.manage")
    if not hasattr(model, "active"):
        raise Http404
    obj = get_object_or_404(model, pk=pk)
    obj.active = not obj.active
    obj.save(update_fields=["active"])
    if kind == "venue" and obj.project_room_id:
        from apps.stock.services import align_room_with_venue

        align_room_with_venue(obj)
    record(request.user, f"{kind}.{'activate' if obj.active else 'deactivate'}", obj)
    messages.success(request, f"{label} {obj} {'activated' if obj.active else 'deactivated'}.")
    return redirect("academics:master_data")


@login_required
@require_POST
def master_delete(request, kind, pk):
    """Delete a record nothing refers to yet; one in use stays and can be deactivated instead."""
    model, _, label = _master(kind)
    require(request.user, "masterdata.manage")
    if kind not in DELETABLE:
        raise Http404
    obj = get_object_or_404(model, pk=pk)
    if kind == "venue" and obj.project_room_id:
        messages.error(request, f"{obj.name} is a project room. Retire it from Project rooms instead of deleting it.")
        return redirect("academics:master_data")
    entity, name = (obj._meta.label_lower, obj.pk), str(obj)
    try:
        obj.delete()
    except ProtectedError:
        messages.error(request, f"{label} {name} is in use. Deactivate it instead.")
        return redirect("academics:master_data")
    record(request.user, f"{kind}.delete", entity, old={"name": name})
    messages.success(request, f"{label} {name} deleted.")
    return redirect("academics:master_data")


# --------------------------------------------------------------- students


def _without_page(params):
    params = params.copy()
    params.pop("page", None)
    return params.urlencode()


def _words(lacks):
    return [(key, words) for key, (words, _records) in lacks.items()]


def _placement_initial(student):
    return {
        "year": student.current_year,
        "semester_no": student.term,
        "section": student.current_section,
    }


@login_required
def student_list(request):
    require(request.user, "student.manage")
    f = request.GET.copy()
    missing = f.get("missing")
    qs = Student.objects.all()
    if missing == "batch":
        semester = active_semester()
        qs = left_out(semester) if semester else qs.none()
    elif missing in services.STUDENT_LACKS:
        qs = qs.filter(services.STUDENT_LACKS[missing][1])
    qs = qs.select_related("user", "branch", "current_year", "current_section")
    if not any(k in f for k in ("year", "q", "branch", "section")):
        first = YearDefinition.objects.order_by("year_number").first()
        if first:
            f["year"] = str(first.pk)  # open on one Year, not 2,400 students
    if f.get("q"):
        qs = qs.filter(Q(roll_number__icontains=f["q"]) | Q(user__full_name__icontains=f["q"]))
    if f.get("branch"):
        qs = qs.filter(branch_id=f["branch"])
    if f.get("year"):
        qs = qs.filter(current_year_id=f["year"])
    if f.get("section"):
        qs = qs.filter(current_section_id=f["section"])
    if f.get("status"):
        qs = qs.filter(status=f["status"])
    if f.get("signin") == "never":
        qs = qs.filter(user__last_login__isnull=True)
    qs = qs.order_by(
        "current_year__year_number", "branch__code", section_order_case("current_section__code"), "roll_number"
    )
    page = Paginator(qs, 50).get_page(f.get("page"))
    return render(
        request,
        "academics/student_list.html",
        {
            "page": page,
            "show_sem": len({s.term for s in page}) > 1,  # Year sits in the group header; Sem only when it varies
            "filters": f,
            "branches": Branch.objects.all(),
            "years": YearDefinition.objects.all(),
            "sections": Section.objects.in_display_order(),
            "statuses": Student.Status.choices,
            "lacks": [*_words(services.STUDENT_LACKS), ("batch", "No Batch, Section finalised")],
            "querystring": _without_page(f),
        },
    )


@login_required
def student_create(request):
    require(request.user, "student.manage")
    form = StudentCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            student = services.create_student(
                request.user,
                roll_number=d["roll_number"],
                full_name=d["full_name"],
                branch=d["branch"],
                year=d["year"],
                semester_no=d["semester_no"],
                section=d["section"],
                password=d["password"],
                email=d["email"],
                phone=d["phone"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, f"Student {student.roll_number} added.")
            return redirect("academics:student_list")
    return render(request, "academics/person_form.html", {"form": form, "title": "Add Student"})


@login_required
def student_edit(request, pk):
    student = get_object_or_404(Student.objects.select_related("user"), pk=pk)
    require(request.user, "student.manage", student)
    initial = {
        "full_name": student.user.full_name,
        "email": student.user.email,
        "phone": student.user.phone,
        **_placement_initial(student),
    }
    form = StudentEditForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            services.update_student(
                request.user,
                student,
                full_name=d["full_name"],
                email=d["email"],
                phone=d["phone"],
                year=d["year"],
                semester_no=d["semester_no"],
                section=d["section"],
            )
        except (ValidationError, ActionNotAllowed) as exc:
            form.add_error(None, getattr(exc, "reason", None) or exc)
        else:
            messages.success(request, f"Student {student.roll_number} saved.")
            return redirect(safe_next(request) or "academics:student_list")
    return render(
        request,
        "academics/person_form.html",
        {
            "form": form,
            "title": f"Edit {student.roll_number}",
            "fixed": [("Roll Number", student.roll_number), ("Branch", student.branch.code)],
        },
    )


@login_required
def student_status(request, pk):
    student = get_object_or_404(Student.objects.select_related("user"), pk=pk)
    require(request.user, "student.manage", student)
    form = StudentStatusForm(student, request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            services.change_student_status(
                request.user,
                student,
                d["status"],
                year=d.get("year"),
                semester_no=d.get("semester_no"),
                section=d.get("section"),
            )
        except (ValidationError, ActionNotAllowed) as exc:
            form.add_error(None, getattr(exc, "reason", None) or exc)
        else:
            messages.success(request, f"{student.roll_number} is now {student.get_status_display()}.")
            return redirect(safe_next(request) or "academics:student_list")
    return render(request, "academics/status_form.html", {"form": form, "person": student, "kind": "student"})


# ---------------------------------------------------------------- faculty


def _role_tags(user):
    """Roles other than the usual Mentor and Reviewer pair ("Head of Projects", "Mentor only"); [] when usual."""
    codes = {r.code: r.name for r in user.roles.all()}
    usual = {roles.MENTOR, roles.REVIEWER}
    tags = [name for code, name in codes.items() if code not in usual]
    held = usual & codes.keys()
    if held == {roles.MENTOR}:
        tags.append("Mentor only")
    elif held == {roles.REVIEWER}:
        tags.append("Reviewer only")
    elif not held and not tags:
        tags.append("No role")
    return tags


@login_required
def faculty_list(request):
    require(request.user, "faculty.manage")
    qs = Faculty.objects.select_related("user", "department").prefetch_related("user__roles")
    f = request.GET
    if f.get("q"):
        qs = qs.filter(Q(employee_id__icontains=f["q"]) | Q(user__full_name__icontains=f["q"]))
    if f.get("department"):
        qs = qs.filter(department_id=f["department"])
    if f.get("status"):
        qs = qs.filter(status=f["status"])
    if f.get("signin") == "never":
        qs = qs.filter(user__last_login__isnull=True)
    if f.get("missing") in services.FACULTY_LACKS:
        qs = qs.filter(services.FACULTY_LACKS[f["missing"]][1])
    page = Paginator(qs, 50).get_page(f.get("page"))
    for faculty in page:
        faculty.role_tags = _role_tags(faculty.user)
    return render(
        request,
        "academics/faculty_list.html",
        {
            "page": page,
            "show_roles": any(faculty.role_tags for faculty in page),
            "filters": f,
            "departments": Department.objects.all(),
            "statuses": Faculty.Status.choices,
            "lacks": _words(services.FACULTY_LACKS),
            "querystring": _without_page(f),
        },
    )


@login_required
def faculty_create(request):
    require(request.user, "faculty.manage")
    form = FacultyCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            faculty = services.create_faculty(
                request.user,
                employee_id=d["employee_id"],
                full_name=d["full_name"],
                department=d["department"],
                password=d["password"],
                mentor=d["mentor"],
                reviewer=d["reviewer"],
                email=d["email"],
                phone=d["phone"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, f"Faculty {faculty.employee_id} added.")
            return redirect("academics:faculty_list")
    return render(request, "academics/person_form.html", {"form": form, "title": "Add Faculty"})


@login_required
def faculty_edit(request, pk):
    faculty = get_object_or_404(Faculty.objects.select_related("user"), pk=pk)
    require(request.user, "faculty.manage", faculty)
    u = faculty.user
    initial = {
        "full_name": u.full_name,
        "email": u.email,
        "phone": u.phone,
        "department": faculty.department,
        "mentor": u.has_role("MENTOR"),
        "reviewer": u.has_role("REVIEWER"),
    }
    form = FacultyEditForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            services.update_faculty(request.user, faculty, **form.cleaned_data)
        except ActionNotAllowed as exc:
            form.add_error(None, exc.reason)
        else:
            messages.success(request, f"Faculty {faculty.employee_id} saved.")
            return redirect(safe_next(request) or "academics:faculty_list")
    return render(
        request,
        "academics/person_form.html",
        {"form": form, "title": f"Edit {faculty.employee_id}", "fixed": [("Employee ID", faculty.employee_id)]},
    )


def _shared_suffix(duties):
    """The "(2026-27)" year every duty ends with, so it can be stated once; else None."""
    years = {m.group(1) if (m := re.search(r" \(([^()]+)\)$", d)) else None for d in duties}
    return years.pop() if len(years) == 1 else None


@login_required
def faculty_status(request, pk):
    faculty = get_object_or_404(Faculty.objects.select_related("user"), pk=pk)
    require(request.user, "faculty.manage", faculty)
    form = FacultyStatusForm(faculty, request.POST or None)
    duties = services.open_duties(faculty) if faculty.status == Faculty.Status.ACTIVE else []
    duty_year = _shared_suffix(duties)
    if duty_year:
        duties = [d.removesuffix(f" ({duty_year})") for d in duties]
    if request.method == "POST" and form.is_valid():
        try:
            services.change_faculty_status(request.user, faculty, form.cleaned_data["status"])
        except ActionNotAllowed as exc:
            form.add_error(None, exc.reason)
        else:
            messages.success(request, f"{faculty.employee_id} is now {faculty.get_status_display()}.")
            return redirect(safe_next(request) or "academics:faculty_list")
    return render(
        request,
        "academics/status_form.html",
        {"form": form, "person": faculty, "kind": "faculty", "duties": duties, "duty_year": duty_year},
    )


# ----------------------------------------------------------------- import


@login_required
def import_users(request):
    require(request.user, "users.import")
    form = ImportForm(request.POST or None, request.FILES or None)
    result = None
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            rows = services.read_rows(d["file"])
            importer = services.import_students if d["kind"] == "students" else services.import_faculty
            result = importer(request.user, rows, d["password"])
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            if not result.errors:
                messages.success(request, f"{result.created} {d['kind']} imported.")
                return redirect("academics:student_list" if d["kind"] == "students" else "academics:faculty_list")
    return render(request, "academics/import.html", {"form": form, "result": result})


@login_required
def import_template(request, kind):
    require(request.user, "users.import")
    columns = {"students": services.STUDENT_COLUMNS, "faculty": services.FACULTY_COLUMNS}.get(kind)
    if columns is None:
        raise Http404
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{kind}-import.csv"'
    csv.writer(response).writerow(columns)
    return response


# -------------------------------------------------------------- promotion


@login_required
def promotion(request):
    require(request.user, "student.promote")
    if request.method == "POST":
        selected = Student.objects.filter(pk__in=request.POST.getlist("students"))
        section_id = request.POST.get("target_section")
        target = get_object_or_404(Section, pk=section_id, active=True) if section_id else None
        if not selected:
            messages.error(request, "Select at least one student.")
        else:
            try:
                result = services.promote(request.user, list(selected), target)
            except ActionNotAllowed as exc:
                messages.error(request, exc.reason)
            else:
                text = f"{len(result.promoted)} promoted"
                if result.passed_out:
                    text += f", {len(result.passed_out)} marked Passed Out"
                messages.success(request, text + ".")
        return redirect(f"{request.path}?{request.POST.get('query', '')}")

    form = PromotionFilterForm(request.GET or None)
    candidates = None
    if form.is_valid():
        d = form.cleaned_data
        candidates = services.promotion_candidates(d["branch"], d["year"], d["semester_no"], d["section"])
    return render(
        request,
        "academics/promotion.html",
        {
            "form": form,
            "candidates": candidates,
            "sections": Section.objects.filter(active=True).in_display_order(),
            "final_semester": services.final_semester(),
            "query": request.GET.urlencode(),
        },
    )


@login_required
def student_photos(request):
    """Admin: upload official student photos as one ZIP named by Roll No, or remove one by Roll No (spec §1–2).

    The upload redirects to a page that shows its report, so a refresh never imports the ZIP again.
    """
    from . import photos

    require(request.user, "student.manage")
    if request.method == "POST":
        try:
            if request.POST.get("action") == "remove":
                roll = (request.POST.get("roll") or "").strip()
                student = Student.objects.filter(roll_number__iexact=roll).first()
                if student is None or student.photo_id is None:
                    raise ActionNotAllowed(f"No photo for Roll No {roll or '—'}.")
                photos.remove_photo(request.user, student)
                messages.success(request, f"Photo removed for {student.roll_number}.")
            else:
                if not request.FILES.get("zip"):
                    raise ActionNotAllowed("Choose a ZIP file of photos.")
                report = photos.import_zip(request.user, request.FILES["zip"])
                request.session["photo_report"] = {
                    "added": report.added,
                    "replaced": report.replaced,
                    "skipped": report.skipped,
                }
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect("academics:photos")
    report = request.session.pop("photo_report", None)
    with_photo = Student.objects.filter(photo__isnull=False).count()
    return render(
        request,
        "academics/photos.html",
        {"report": report, "with_photo": with_photo, "total": Student.objects.count()},
    )


@login_required
@require_POST
def remove_student_photo(request, pk):
    """The Admin, or the student's Mentor, removes a photo; back to where it was removed from."""
    from django.utils.http import url_has_allowed_host_and_scheme

    from . import photos

    student = get_object_or_404(Student, pk=pk)
    try:
        photos.remove_photo(request.user, student)
        messages.success(request, f"Photo removed for {student.user.full_name}.")
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        target = "/"
    return redirect(target)
