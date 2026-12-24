"""Student and faculty records, status changes, bulk import and promotion (UC-20, BR-34..BR-52)."""

import csv
import io
import re
from dataclasses import dataclass, field

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Q

from apps.accounts.models import User
from apps.audit.services import record
from apps.core import lockdown, roles
from apps.core.permissions import ActionNotAllowed, require

from .models import SEMESTERS_PER_YEAR, Branch, Department, Faculty, Section, Student, YearDefinition

S = Student.Status
F = Faculty.Status

# Student account state model (State Transition Model §17).
STUDENT_TRANSITIONS = {
    S.ACTIVE: {S.DETAINED, S.INACTIVE, S.DISCONTINUED, S.PASSED_OUT},
    S.DETAINED: {S.ACTIVE},
    S.INACTIVE: {S.ACTIVE},
}
# Statuses whose students can still sign in.
STUDENT_SIGN_IN = {S.ACTIVE, S.DETAINED}

# Faculty account state model (§18).
FACULTY_TRANSITIONS = {
    F.ACTIVE: {F.INACTIVE, F.RETIRED, F.LEFT_INSTITUTION},
    F.INACTIVE: {F.ACTIVE},
}

# Modules that give faculty duties (Mentor/Reviewer assignments) register a
# function here returning a list of open duties; a faculty member can only
# leave Active when every list is empty (BR-43, BR-44).
faculty_duty_checks = []

# What a record can lack: the words in the list's filter and the records it keeps. The dashboard counts the same.
FACULTY_LACKS = {
    "phone": ("No phone number", Q(user__phone="")),
    "email": ("No email address", Q(user__email="")),
}
STUDENT_LACKS = FACULTY_LACKS | {
    "photo": ("No photo", Q(photo__isnull=True)),
    "section": ("No Year or Section", Q(current_year__isnull=True) | Q(current_section__isnull=True)),
}


def final_semester():
    last_year = YearDefinition.objects.aggregate(n=Max("year_number"))["n"] or 0
    return last_year * SEMESTERS_PER_YEAR


def year_for_semester(semester_no):
    return YearDefinition.objects.get(year_number=(semester_no - 1) // SEMESTERS_PER_YEAR + 1)


def validate_placement(year, semester_no, section):
    if year is None or semester_no is None or section is None:
        raise ValidationError("Year, Semester and Section are all required.")
    if semester_no not in year.semesters:
        raise ValidationError(f"{year} has Semester I or II only.")
    if not section.active:
        raise ValidationError(f"Section {section.code} is not active.")


def _new_user(login_id, full_name, password, email="", phone=""):
    if User.objects.filter(login_id=login_id).exists():
        raise ValidationError(f"Login ID {login_id} already exists.")
    return User.objects.create_user(login_id, full_name, password, email=email, phone=phone, must_change_password=True)


# ---------------------------------------------------------------- students


def optional_project_year(user):
    return YearDefinition.objects.filter(student__user=user, project_required=False).first()


@transaction.atomic
def create_student(actor, *, roll_number, full_name, branch, year, semester_no, section, password, email="", phone=""):
    require(actor, "student.manage")
    if not branch.active:
        raise ValidationError(f"Branch {branch.code} is not active.")
    validate_placement(year, semester_no, section)
    user = _new_user(roll_number, full_name, password, email, phone)
    user.grant_role(roles.STUDENT)
    student = Student.objects.create(
        user=user,
        roll_number=roll_number,
        branch=branch,
        current_year=year,
        current_semester_no=semester_no,
        current_section=section,
    )
    record(actor, "student.create", student, new={"roll_number": roll_number, "branch": branch.code})
    return student


@transaction.atomic
def update_student(actor, student, *, full_name, email, phone, year, semester_no, section):
    """Admin may change details and placement; Branch never changes (BR-14, BR-15)."""
    require(actor, "student.manage", student)
    if student.status not in STUDENT_TRANSITIONS:
        raise ActionNotAllowed(f"{student.get_status_display()} records cannot be changed.")
    validate_placement(year, semester_no, section)
    old = {
        "year": student.current_year_id,
        "semester": student.current_semester_no,
        "section": student.current_section_id,
    }
    student.current_year, student.current_semester_no, student.current_section = year, semester_no, section
    student.save()
    user = student.user
    user.full_name, user.email, user.phone = full_name, email, phone
    user.save(update_fields=["full_name", "email", "phone", "updated_at"])
    new = {"year": year.pk, "semester": semester_no, "section": section.pk}
    if old != new:
        record(actor, "student.placement_change", student, old=old, new=new)
    return student


@transaction.atomic
def change_student_status(actor, student, new_status, *, year=None, semester_no=None, section=None):
    require(actor, "student.manage", student)
    old_status = student.status
    if new_status not in STUDENT_TRANSITIONS.get(old_status, set()):
        raise ActionNotAllowed(f"A {student.get_status_display()} student cannot become {S(new_status).label}.")
    if old_status == S.INACTIVE and new_status == S.ACTIVE:
        # Reactivation keeps Roll Number and Branch; placement is given afresh (BR-40).
        validate_placement(year, semester_no, section)
        student.current_year, student.current_semester_no, student.current_section = year, semester_no, section
    student.status = new_status
    student.save()
    _sync_sign_in(student.user, new_status in STUDENT_SIGN_IN)
    record(actor, "student.status_change", student, old={"status": old_status}, new={"status": new_status})
    return student


# ----------------------------------------------------------------- faculty


def _set_faculty_roles(user, mentor, reviewer):
    from apps.accounts.models import UserRole

    for code, wanted in ((roles.MENTOR, mentor), (roles.REVIEWER, reviewer)):
        if wanted:
            user.grant_role(code)
        else:
            UserRole.objects.filter(user=user, role__code=code).delete()
    user.__dict__.pop("_role_codes", None)


@transaction.atomic
def create_faculty(
    actor, *, employee_id, full_name, department, password, mentor=True, reviewer=True, email="", phone=""
):
    require(actor, "faculty.manage")
    if not department.active:
        raise ValidationError(f"Department {department.code} is not active.")
    user = _new_user(employee_id, full_name, password, email, phone)
    _set_faculty_roles(user, mentor, reviewer)
    faculty = Faculty.objects.create(user=user, employee_id=employee_id, department=department)
    record(actor, "faculty.create", faculty, new={"employee_id": employee_id, "department": department.code})
    return faculty


@transaction.atomic
def update_faculty(actor, faculty, *, full_name, email, phone, department, mentor, reviewer):
    require(actor, "faculty.manage", faculty)
    old_roles = sorted(faculty.user.role_codes() & {roles.MENTOR, roles.REVIEWER})
    faculty.department = department
    faculty.save()
    user = faculty.user
    user.full_name, user.email, user.phone = full_name, email, phone
    user.save(update_fields=["full_name", "email", "phone", "updated_at"])
    _set_faculty_roles(user, mentor, reviewer)
    new_roles = sorted(user.role_codes() & {roles.MENTOR, roles.REVIEWER})
    if old_roles != new_roles:
        record(actor, "user.roles_change", user, old={"roles": old_roles}, new={"roles": new_roles})
    return faculty


def open_duties(faculty):
    duties = []
    if faculty.user.has_role(roles.HEAD):
        duties.append("Head of Projects — assign another Head first")
    for check in faculty_duty_checks:
        duties.extend(check(faculty))
    return duties


@transaction.atomic
def change_faculty_status(actor, faculty, new_status):
    require(actor, "faculty.manage", faculty)
    old_status = faculty.status
    if new_status not in FACULTY_TRANSITIONS.get(old_status, set()):
        raise ActionNotAllowed(f"{faculty.get_status_display()} faculty cannot become {F(new_status).label}.")
    if old_status == F.ACTIVE:
        duties = open_duties(faculty)
        if duties:
            raise ActionNotAllowed("Reassign these duties first: " + "; ".join(duties) + ".")
    faculty.status = new_status
    faculty.save()
    _sync_sign_in(faculty.user, new_status == F.ACTIVE)
    hod_appt = getattr(faculty, "hod_appointment", None)
    if hod_appt is not None and new_status != F.ACTIVE:
        _sync_sign_in(hod_appt.user, False)
    record(actor, "faculty.status_change", faculty, old={"status": old_status}, new={"status": new_status})
    return faculty


def _sync_sign_in(user, allowed):
    if user.is_active != allowed:
        if not allowed and lockdown.is_designated(user):
            raise ActionNotAllowed("This person is the designated Admin for emergency lockdown. Hand that over first.")
        user.is_active = allowed
        user.save(update_fields=["is_active", "updated_at"])


# ------------------------------------------------------------- bulk import


@dataclass
class ImportResult:
    created: int = 0
    errors: list = field(default_factory=list)  # (row number, message)


def read_rows(uploaded_file):
    """Rows from a CSV or Excel (.xlsx) file as dicts keyed by lower-case header."""
    name = uploaded_file.name.lower()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook

        sheet = load_workbook(uploaded_file, read_only=True, data_only=True).active
        rows = [["" if v is None else str(v).strip() for v in row] for row in sheet.iter_rows(values_only=True)]
    elif name.endswith(".csv"):
        text = uploaded_file.read().decode("utf-8-sig")
        rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text))]
    else:
        raise ValidationError("Upload a .csv or .xlsx file.")
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    header = [h.strip().lower().replace(" ", "_") for h in rows[0]]
    return [dict(zip(header, r, strict=False)) for r in rows[1:]]


STUDENT_COLUMNS = ["roll_number", "full_name", "branch", "year", "semester", "section", "email", "phone"]
FACULTY_COLUMNS = ["employee_id", "full_name", "department", "roles", "email", "phone"]


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@transaction.atomic
def import_students(actor, rows, password):
    """Create every student or none: any row error rejects the whole file."""
    require(actor, "users.import")
    validate_password(password)
    branches = {b.code.upper(): b for b in Branch.objects.filter(active=True)}
    years = {y.year_number: y for y in YearDefinition.objects.all()}
    sections = {s.code: s for s in Section.objects.filter(active=True)}
    taken = set(User.objects.values_list("login_id", flat=True))
    result, ready = ImportResult(), []
    for n, row in enumerate(rows, start=2):
        roll, name = row.get("roll_number", ""), row.get("full_name", "")
        branch = branches.get(row.get("branch", "").upper())
        year = years.get(_int(row.get("year")))
        semester = _int(row.get("semester"))
        section = sections.get(row.get("section", "").upper())
        problems = []
        if not roll or not name:
            problems.append("roll_number and full_name are required")
        elif roll in taken:
            problems.append(f"{roll} already exists")
        if branch is None:
            problems.append(f"unknown or inactive branch '{row.get('branch', '')}'")
        if year is None:
            problems.append(f"unknown year '{row.get('year', '')}'")
        elif semester not in range(1, SEMESTERS_PER_YEAR + 1):
            problems.append("semester must be 1 or 2 (the semester within the year)")
        if section is None:
            problems.append(f"unknown or inactive section '{row.get('section', '')}'")
        if problems:
            result.errors.append((n, "; ".join(problems)))
            continue
        taken.add(roll)
        semester = year.course_semester(semester)
        ready.append((roll, name, branch, year, semester, section, row.get("email", ""), row.get("phone", "")))
    if result.errors:
        return result
    for roll, name, branch, year, semester, section, email, phone in ready:
        user = User.objects.create_user(roll, name, password, email=email, phone=phone, must_change_password=True)
        user.grant_role(roles.STUDENT)
        Student.objects.create(
            user=user,
            roll_number=roll,
            branch=branch,
            current_year=year,
            current_semester_no=semester,
            current_section=section,
        )
    result.created = len(ready)
    record(actor, "student.import", ("student_import", None), new={"count": result.created})
    return result


@transaction.atomic
def import_faculty(actor, rows, password):
    require(actor, "users.import")
    validate_password(password)
    departments = {d.code.upper(): d for d in Department.objects.filter(active=True)}
    taken = set(User.objects.values_list("login_id", flat=True))
    result, ready = ImportResult(), []
    for n, row in enumerate(rows, start=2):
        emp, name = row.get("employee_id", ""), row.get("full_name", "")
        department = departments.get(row.get("department", "").upper())
        role_text = row.get("roles", "").upper().strip()
        role_tokens = [token for token in re.split(r"[,;/\s]+", role_text) if token]
        invalid_roles = sorted(set(role_tokens) - {roles.MENTOR, roles.REVIEWER})
        mentor = roles.MENTOR in role_tokens or not role_tokens
        reviewer = roles.REVIEWER in role_tokens or not role_tokens
        problems = []
        if not emp or not name:
            problems.append("employee_id and full_name are required")
        elif emp in taken:
            problems.append(f"{emp} already exists")
        if department is None:
            problems.append(f"unknown or inactive department '{row.get('department', '')}'")
        if invalid_roles:
            problems.append(
                f"unsupported faculty import role(s) '{', '.join(invalid_roles)}' (only Mentor and Reviewer are allowed)"
            )
        if problems:
            result.errors.append((n, "; ".join(problems)))
            continue
        taken.add(emp)
        ready.append((emp, name, department, mentor, reviewer, row.get("email", ""), row.get("phone", "")))
    if result.errors:
        return result
    for emp, name, department, mentor, reviewer, email, phone in ready:
        user = User.objects.create_user(emp, name, password, email=email, phone=phone, must_change_password=True)
        _set_faculty_roles(user, mentor, reviewer)
        Faculty.objects.create(user=user, employee_id=emp, department=department)
    result.created = len(ready)
    record(actor, "faculty.import", ("faculty_import", None), new={"count": result.created})
    return result


# --------------------------------------------------------------- promotion


def promotion_candidates(branch, year=None, semester_no=None, section=None):
    """Active and Detained students in scope; Detained are shown but never promoted (BR-49).

    semester_no is the semester within the year (1 or 2).
    """
    qs = Student.objects.filter(branch=branch, status__in=[S.ACTIVE, S.DETAINED]).select_related(
        "user", "current_year", "current_section"
    )
    if year is not None:
        qs = qs.filter(current_year=year)
    if semester_no is not None:
        if year is not None:
            qs = qs.filter(current_semester_no=year.course_semester(semester_no))
        else:
            in_term = [y.course_semester(semester_no) for y in YearDefinition.objects.all()]
            qs = qs.filter(current_semester_no__in=in_term)
    if section is not None:
        qs = qs.filter(current_section=section)
    return qs.order_by("roll_number")


@dataclass
class PromotionResult:
    promoted: list = field(default_factory=list)
    passed_out: list = field(default_factory=list)


@transaction.atomic
def promote(actor, students, target_section=None):
    """Move each Active student to the next Semester (and Year when it changes).

    Students in the final semester become Passed Out (BR-52). Branch never changes (BR-51).
    """
    require(actor, "student.promote")
    last = final_semester()
    result = PromotionResult()
    for student in students:
        student = Student.objects.select_for_update().get(pk=student.pk)
        if student.status != S.ACTIVE:
            raise ActionNotAllowed(f"{student.roll_number} is {student.get_status_display()} and cannot be promoted.")
        if student.current_semester_no is None:
            raise ActionNotAllowed(f"{student.roll_number} has no current semester.")
        if student.current_semester_no >= last:
            student.status = S.PASSED_OUT
            student.save()
            _sync_sign_in(student.user, False)
            result.passed_out.append(student.roll_number)
            continue
        student.current_semester_no += 1
        student.current_year = year_for_semester(student.current_semester_no)
        if target_section is not None:
            student.current_section = target_section
        student.save()
        result.promoted.append(student.roll_number)
    record(
        actor,
        "student.promote",
        ("student_promotion", None),
        new={
            "promoted": result.promoted,
            "passed_out": result.passed_out,
            "section": target_section.code if target_section else None,
        },
    )
    return result
