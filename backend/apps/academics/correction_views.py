"""Admin correction pages for a student or faculty member."""

from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.accounts.models import HodAppointment
from apps.core.corrections import serve
from apps.core.navigation import safe_next
from apps.core.permissions import require

from . import account_corrections as corrections
from .models import Branch, Faculty, Student


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _link(request, name, pk):
    """One of the person's correction pages, carrying the page this visit came from."""
    target = safe_next(request)
    return reverse(name, args=[pk]) + (f"?{urlencode({'next': target})}" if target else "")


@login_required
def student_index(request, pk):
    student = get_object_or_404(Student.objects.select_related("user", "branch"), pk=pk)
    require(request.user, "student.correct", student)
    actions = [
        {
            "label": "Roll Number",
            "detail": f"{student.roll_number}. Sign-in uses this ID.",
            "href": _link(request, "academics:student_roll", student.pk),
        },
        {
            "label": "Admission branch",
            "detail": student.branch.code,
            "href": _link(request, "academics:student_branch", student.pk),
        },
    ]
    if student.status in corrections.REVERSIBLE_STUDENT:
        actions.append(
            {
                "label": "Final status",
                "detail": f"{student.get_status_display()}. Sign-in is disabled.",
                "href": _link(request, "academics:student_reverse", student.pk),
            }
        )
    return render(
        request,
        "corrections/index.html",
        {
            "title": "Correct student",
            "who": student.user.full_name,
            "back": safe_next(request) or reverse("academics:student_list"),
            "back_label": "Back" if safe_next(request) else "Students",
            "actions": actions,
        },
    )


@login_required
def student_roll(request, pk):
    student = get_object_or_404(Student.objects.select_related("user"), pk=pk)
    require(request.user, "student.correct", student)

    def fields():
        return [
            {
                "name": "roll_number",
                "label": "Roll Number",
                "kind": "text",
                "value": request.POST.get("roll_number", student.roll_number),
            }
        ]

    def build(post):
        return corrections.preview_roll(student, post.get("roll_number"), post.get("reason"))

    def commit(built):
        corrections.correct_roll(request.user, student, built["roll_number"], built["reason"], built["old"])

    return serve(
        request,
        title="Correct Roll Number",
        pretitle=student.user.full_name,
        back=_link(request, "academics:student_correct", student.pk),
        done=safe_next(request),
        fields=fields,
        build=build,
        commit=commit,
        success=lambda built: f"Roll Number is {built['roll_number']}. That is the sign-in ID.",
    )


@login_required
def student_branch(request, pk):
    student = get_object_or_404(
        Student.objects.select_related("user", "branch", "current_year", "current_section"), pk=pk
    )
    require(request.user, "student.correct", student)
    member = corrections._membership(student)

    def fields():
        chosen = _int(request.POST.get("branch"))
        branch_options = [
            {"value": str(branch.pk), "label": branch.code}
            for branch in Branch.objects.filter(active=True).exclude(pk=student.branch_id)
        ]
        rows = [
            {
                "name": "branch",
                "label": "Branch",
                "kind": "select",
                "required": True,
                "value": str(chosen or ""),
                "options": branch_options,
            }
        ]
        branch = Branch.objects.filter(pk=chosen).first()
        if branch is None or member is None or not corrections.branch_needs_move(student, branch, member):
            return rows
        from apps.batches.admin_corrections import move_destinations

        rows.append(
            {
                "name": "destination",
                "label": "Batch",
                "kind": "select",
                "required": True,
                "value": request.POST.get("destination", ""),
                "options": [
                    {
                        "value": str(batch.pk),
                        "label": f"{batch} · {batch.mentor_assignment.faculty.user.full_name}",
                    }
                    for batch in move_destinations(member.batch, student, branch)
                ],
            }
        )
        if member.batch.leader_id == student.pk:
            rows.append(
                {
                    "name": "replacement",
                    "label": "Leader who stays",
                    "kind": "select",
                    "required": True,
                    "value": request.POST.get("replacement", ""),
                    "options": [
                        {
                            "value": str(row.enrollment_id),
                            "label": row.enrollment.student.user.full_name,
                        }
                        for row in member.batch.members.exclude(pk=member.pk).select_related(
                            "enrollment__student__user"
                        )
                    ],
                }
            )
        return rows

    def build(post):
        from apps.core.permissions import ActionNotAllowed

        branch = Branch.objects.filter(pk=_int(post.get("branch"))).first()
        if branch is None:
            raise ActionNotAllowed("Choose a Branch.")
        destination = None
        if member is not None and corrections.branch_needs_move(student, branch, member):
            from apps.batches.models import Batch

            destination = Batch.objects.filter(pk=_int(post.get("destination"))).first()
            if destination is None:
                raise ActionNotAllowed(f"Choose a Batch in {branch.code}.")
        return corrections.preview_branch(
            student, branch, destination, _int(post.get("replacement")), post.get("reason")
        )

    def commit(built):
        from apps.batches.models import Batch

        branch = Branch.objects.get(pk=built["branch_id"])
        destination = Batch.objects.filter(pk=built["destination_id"]).first() if built["destination_id"] else None
        replacement = None
        for key, value in built["hidden"]:
            if key == "replacement":
                replacement = int(value)
        corrections.correct_branch(
            request.user, student, branch, destination, replacement, built["reason"], built["old_branch"]
        )

    return serve(
        request,
        title="Correct admission branch",
        pretitle=student.user.full_name,
        back=_link(request, "academics:student_correct", student.pk),
        done=safe_next(request),
        fields=fields,
        build=build,
        commit=commit,
        success=lambda built: f"Branch is now {Branch.objects.get(pk=built['branch_id']).code}.",
    )


@login_required
def student_reverse(request, pk):
    student = get_object_or_404(
        Student.objects.select_related("user", "current_year", "current_section", "branch"), pk=pk
    )
    require(request.user, "student.correct", student)

    def build(post):
        return corrections.preview_student_status(student, post.get("reason"))

    def commit(built):
        corrections.reverse_student_status(request.user, student, built["reason"], built["old_status"])

    return serve(
        request,
        title="Reverse final status",
        pretitle=student.user.full_name,
        back=_link(request, "academics:student_correct", student.pk),
        done=safe_next(request),
        fields=lambda: [],
        build=build,
        commit=commit,
        success=lambda built: f"{student.roll_number} is Active and can sign in.",
    )


@login_required
def faculty_index(request, pk):
    faculty = get_object_or_404(Faculty.objects.select_related("user"), pk=pk)
    require(request.user, "faculty.correct", faculty)
    actions = [
        {
            "label": "Employee ID",
            "detail": f"{faculty.employee_id}. Sign-in uses this ID.",
            "href": _link(request, "academics:faculty_id", faculty.pk),
        }
    ]
    if faculty.status in corrections.REVERSIBLE_FACULTY:
        actions.append(
            {
                "label": "Final status",
                "detail": f"{faculty.get_status_display()}. Sign-in is disabled.",
                "href": _link(request, "academics:faculty_reverse", faculty.pk),
            }
        )
    appointment = HodAppointment.objects.filter(faculty=faculty).select_related("user").first()
    if (
        appointment is not None
        and faculty.status == Faculty.Status.ACTIVE
        and faculty.user.is_active
        and not appointment.user.is_active
    ):
        codes = ", ".join(appointment.branch_assignments.values_list("branch__code", flat=True)) or "no branches"
        actions.append(
            {
                "label": "Head of Department login",
                "detail": f"{appointment.user.login_id} is disabled. Branches: {codes}.",
                "href": _link(request, "academics:faculty_hod", faculty.pk),
            }
        )
    return render(
        request,
        "corrections/index.html",
        {
            "title": "Correct faculty",
            "who": faculty.user.full_name,
            "back": safe_next(request) or reverse("academics:faculty_list"),
            "back_label": "Back" if safe_next(request) else "Faculty",
            "actions": actions,
        },
    )


@login_required
def faculty_id(request, pk):
    faculty = get_object_or_404(Faculty.objects.select_related("user"), pk=pk)
    require(request.user, "faculty.correct", faculty)

    def fields():
        return [
            {
                "name": "employee_id",
                "label": "Employee ID",
                "kind": "text",
                "value": request.POST.get("employee_id", faculty.employee_id),
            }
        ]

    def build(post):
        return corrections.preview_employee_id(faculty, post.get("employee_id"), post.get("reason"))

    def commit(built):
        corrections.correct_employee_id(request.user, faculty, built["employee_id"], built["reason"], built["old"])

    return serve(
        request,
        title="Correct Employee ID",
        pretitle=faculty.user.full_name,
        back=_link(request, "academics:faculty_correct", faculty.pk),
        done=safe_next(request),
        fields=fields,
        build=build,
        commit=commit,
        success=lambda built: f"Employee ID is {built['employee_id']}. That is the sign-in ID.",
    )


@login_required
def faculty_reverse(request, pk):
    faculty = get_object_or_404(Faculty.objects.select_related("user"), pk=pk)
    require(request.user, "faculty.correct", faculty)

    def build(post):
        return corrections.preview_faculty_status(faculty, post.get("reason"))

    def commit(built):
        corrections.reverse_faculty_status(request.user, faculty, built["reason"], built["old_status"])

    return serve(
        request,
        title="Reverse final status",
        pretitle=faculty.user.full_name,
        back=_link(request, "academics:faculty_correct", faculty.pk),
        done=safe_next(request),
        fields=lambda: [],
        build=build,
        commit=commit,
        success=lambda built: f"{faculty.employee_id} is Active and can sign in.",
    )


@login_required
def faculty_hod(request, pk):
    faculty = get_object_or_404(Faculty.objects.select_related("user"), pk=pk)
    require(request.user, "hod.restore", faculty)
    appointment = HodAppointment.objects.filter(faculty=faculty).select_related("user").first()
    current = set()
    if appointment is not None:
        current = set(appointment.branch_assignments.values_list("branch_id", flat=True))

    def fields():
        posted = {int(value) for value in request.POST.getlist("branches") if value.isdigit()}
        chosen = posted or current
        return [
            {
                "name": "branches",
                "label": "Branches",
                "kind": "checks",
                "options": [
                    {"value": str(branch.pk), "label": branch.code, "checked": branch.pk in chosen}
                    for branch in Branch.objects.filter(active=True).order_by("code")
                ],
            }
        ]

    def build(post):
        branch_ids = [_int(value) for value in post.getlist("branches") if _int(value)]
        return corrections.preview_hod(faculty, branch_ids, post.get("reason"))

    def commit(built):
        corrections.restore_hod_login(
            request.user,
            faculty,
            Branch.objects.filter(pk__in=built["branch_ids"]),
            built["owners"],
            built["reason"],
        )

    return serve(
        request,
        title="Restore Head of Department login",
        pretitle=faculty.user.full_name,
        back=_link(request, "academics:faculty_correct", faculty.pk),
        done=safe_next(request),
        fields=fields,
        build=build,
        commit=commit,
        success=lambda built: "The Head of Department login is enabled.",
    )
