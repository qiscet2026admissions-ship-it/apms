"""Admin corrections to a person: identifier, admission branch, final status, HoD login."""

from django.db import IntegrityError, transaction
from django.db.models import Value
from django.db.models.functions import Lower, Replace

from apps.accounts.models import HodAppointment, User
from apps.accounts.services import update_hod_branches
from apps.audit.services import record
from apps.batches.models import BatchMember
from apps.core.corrections import clean_reason
from apps.core.permissions import ActionNotAllowed, require
from apps.notifications.services import notify

from .models import Branch, Faculty, Student
from .services import _sync_sign_in

S = Student.Status
F = Faculty.Status
REVERSIBLE_STUDENT = {S.PASSED_OUT, S.DISCONTINUED}
REVERSIBLE_FACULTY = {F.RETIRED, F.LEFT_INSTITUTION}


def _compact(value):
    return "".join((value or "").split()).casefold()


def _norm(field):
    return Lower(Replace(field, Value(" "), Value("")))


def _reject_identifier(compact, *, user_id, student_id=None, faculty_id=None):
    if not compact or len(compact) > 100:
        raise ActionNotAllowed("Enter an ID of at most 100 characters.")
    kinds = []
    if User.objects.exclude(pk=user_id).annotate(norm=_norm("login_id")).filter(norm=compact).exists():
        kinds.append("a sign-in ID")
    students = Student.objects.annotate(norm=_norm("roll_number")).filter(norm=compact)
    if student_id is not None:
        students = students.exclude(pk=student_id)
    if students.exists():
        kinds.append("a Roll Number")
    faculty = Faculty.objects.annotate(norm=_norm("employee_id")).filter(norm=compact)
    if faculty_id is not None:
        faculty = faculty.exclude(pk=faculty_id)
    if faculty.exists():
        kinds.append("an Employee ID")
    if kinds:
        raise ActionNotAllowed("That ID already matches " + " and ".join(kinds) + ".")


def _changed(message):
    raise ActionNotAllowed(message)


def preview_roll(student, raw, raw_reason):
    reason = clean_reason(raw_reason)
    new_roll = (raw or "").strip()
    if _compact(new_roll) == _compact(student.roll_number) and new_roll == student.roll_number:
        raise ActionNotAllowed(f"{student.roll_number} is already the Roll Number.")
    _reject_identifier(_compact(new_roll), user_id=student.user_id, student_id=student.pk)
    if len(new_roll) > 100:
        raise ActionNotAllowed("Enter an ID of at most 100 characters.")
    payload = {
        "kind": "roll",
        "student": student.pk,
        "old": student.roll_number,
        "login": student.user.login_id,
        "new": new_roll,
        "reason": reason,
    }
    from apps.core.corrections import token_for

    return {
        "token": token_for(payload),
        "reason": reason,
        "roll_number": new_roll,
        "old": student.roll_number,
        "rows": [
            {"label": "Roll Number", "current": student.roll_number, "proposed": new_roll},
            {"label": "Sign-in ID", "current": student.user.login_id, "proposed": new_roll},
            {"label": "Reason", "current": "—", "proposed": reason},
        ],
        "effects": ["The password, roles, photo and academic records stay on this account."],
        "hidden": [("roll_number", new_roll)],
    }


@transaction.atomic
def correct_roll(actor, student, new_roll, reason, old):
    require(actor, "student.correct", student)
    reason = clean_reason(reason)
    student = Student.objects.select_for_update().select_related("user").get(pk=student.pk)
    if student.roll_number != old:
        _changed("This record changed. Review the updated correction.")
    new_roll = new_roll.strip()
    _reject_identifier(_compact(new_roll), user_id=student.user_id, student_id=student.pk)
    previous, previous_login = student.roll_number, student.user.login_id
    User.objects.select_for_update().get(pk=student.user_id)
    student.roll_number = new_roll
    student.user.login_id = new_roll
    try:
        student.save(update_fields=["roll_number"])
        student.user.save(update_fields=["login_id", "updated_at"])
    except IntegrityError:
        raise ActionNotAllowed("That ID already matches a sign-in ID.") from None
    record(
        actor,
        "student.correct_roll",
        student,
        old={"roll_number": previous, "login_id": previous_login},
        new={"roll_number": new_roll, "login_id": new_roll, "reason": reason},
    )
    notify([student.user], "account.identifier", f"Your sign-in ID is now {new_roll}.")
    return student


def preview_employee_id(faculty, raw, raw_reason):
    reason = clean_reason(raw_reason)
    new_id = (raw or "").strip()
    if new_id == faculty.employee_id:
        raise ActionNotAllowed(f"{faculty.employee_id} is already the Employee ID.")
    _reject_identifier(_compact(new_id), user_id=faculty.user_id, faculty_id=faculty.pk)
    if len(new_id) > 100:
        raise ActionNotAllowed("Enter an ID of at most 100 characters.")
    appointment = HodAppointment.objects.filter(faculty=faculty).select_related("user").first()
    effects = ["The password, roles and academic records stay on this account."]
    if appointment is not None:
        effects.append(f"The Head of Department login stays {appointment.user.login_id}.")
    payload = {
        "kind": "employee",
        "faculty": faculty.pk,
        "old": faculty.employee_id,
        "login": faculty.user.login_id,
        "hod": appointment.user.login_id if appointment else "",
        "new": new_id,
        "reason": reason,
    }
    from apps.core.corrections import token_for

    return {
        "token": token_for(payload),
        "reason": reason,
        "employee_id": new_id,
        "old": faculty.employee_id,
        "rows": [
            {"label": "Employee ID", "current": faculty.employee_id, "proposed": new_id},
            {"label": "Sign-in ID", "current": faculty.user.login_id, "proposed": new_id},
            {"label": "Reason", "current": "—", "proposed": reason},
        ],
        "effects": effects,
        "hidden": [("employee_id", new_id)],
    }


@transaction.atomic
def correct_employee_id(actor, faculty, new_id, reason, old):
    require(actor, "faculty.correct", faculty)
    reason = clean_reason(reason)
    faculty = Faculty.objects.select_for_update().select_related("user").get(pk=faculty.pk)
    if faculty.employee_id != old:
        _changed("This record changed. Review the updated correction.")
    new_id = new_id.strip()
    _reject_identifier(_compact(new_id), user_id=faculty.user_id, faculty_id=faculty.pk)
    appointment = HodAppointment.objects.filter(faculty=faculty).select_related("user").first()
    previous, previous_login = faculty.employee_id, faculty.user.login_id
    User.objects.select_for_update().get(pk=faculty.user_id)
    faculty.employee_id = new_id
    faculty.user.login_id = new_id
    try:
        faculty.save(update_fields=["employee_id"])
        faculty.user.save(update_fields=["login_id", "updated_at"])
    except IntegrityError:
        raise ActionNotAllowed("That ID already matches a sign-in ID.") from None
    record(
        actor,
        "faculty.correct_id",
        faculty,
        old={"employee_id": previous, "login_id": previous_login},
        new={
            "employee_id": new_id,
            "login_id": new_id,
            "hod_login": appointment.user.login_id if appointment else "",
            "reason": reason,
        },
    )
    notify([faculty.user], "account.identifier", f"Your sign-in ID is now {new_id}.")
    return faculty


def _membership(student):
    rows = list(
        BatchMember.objects.filter(enrollment__student=student).select_related(
            "batch__offering__semester",
            "batch__offering__year",
            "batch__offering__branch",
            "batch__offering__section",
            "batch__project",
            "enrollment",
        )
    )
    if len(rows) > 1:
        raise ActionNotAllowed("This student is in more than one Batch. Resolve that before correcting the Branch.")
    return rows[0] if rows else None


def branch_needs_move(student, branch, member=None):
    member = _membership(student) if member is None else member
    if member is None:
        return False
    offering = member.batch.offering
    if offering.branch_id is None:
        return False
    return offering.branch_id != branch.pk


def preview_branch(student, branch, destination, replacement_id, raw_reason):
    from apps.batches.admin_corrections import preview_move

    reason = clean_reason(raw_reason)
    if branch.pk == student.branch_id:
        raise ActionNotAllowed(f"{student.branch.code} is already the Branch.")
    if not branch.active:
        raise ActionNotAllowed(f"Branch {branch.code} is not active.")
    member = _membership(student)
    rows = [
        {"label": "Branch", "current": student.branch.code, "proposed": branch.code},
        {"label": "Reason", "current": "—", "proposed": reason},
    ]
    effects = ["Earlier academic records stay as they were."]
    hidden = [("branch", str(branch.pk))]
    payload = {
        "kind": "branch",
        "student": student.pk,
        "old_branch": student.branch_id,
        "new_branch": branch.pk,
        "member": member.pk if member else None,
        "batch": member.batch_id if member else None,
        "reason": reason,
    }
    needs_move = member is not None and branch_needs_move(student, branch, member)
    if needs_move:
        if destination is None:
            raise ActionNotAllowed(
                f"Choose a Batch in {branch.code}. The current Batch is {member.batch.offering} · "
                f"Batch {member.batch.number}."
            )
        move = preview_move(member.batch, destination, member.enrollment_id, replacement_id, reason, branch=branch)
        rows[1:1] = [row for row in move["rows"] if row["label"] != "Reason"]
        effects = move["effects"]
        hidden.extend(pair for pair in move["hidden"] if pair[0] != "reason")
        payload["destination"] = destination.pk
        payload["move"] = move["token_payload"]
    from apps.core.corrections import token_for

    built = {
        "token": token_for(payload),
        "reason": reason,
        "branch_id": branch.pk,
        "old_branch": student.branch_id,
        "rows": rows,
        "effects": effects,
        "hidden": hidden,
        "member_id": member.pk if member else None,
        "destination_id": destination.pk if destination is not None and needs_move else None,
    }
    return built


@transaction.atomic
def correct_branch(actor, student, branch, destination, replacement_id, reason, old_branch_id):
    from apps.batches.admin_corrections import admin_move_student

    require(actor, "student.correct", student)
    reason = clean_reason(reason)
    student = Student.objects.select_for_update().select_related("user", "branch").get(pk=student.pk)
    if student.branch_id != old_branch_id:
        _changed("This record changed. Review the updated correction.")
    if not branch.active:
        raise ActionNotAllowed(f"Branch {branch.code} is not active.")
    member = _membership(student)
    needs_move = member is not None and branch_needs_move(student, branch, member)
    if needs_move:
        if destination is None:
            raise ActionNotAllowed(f"Choose a Batch in {branch.code}.")
        admin_move_student(
            actor,
            member.batch,
            destination,
            member.enrollment_id,
            replacement_id,
            reason,
            branch=branch,
        )
        return student
    previous = student.branch.code
    student.branch = branch
    student.save(update_fields=["branch"])
    record(
        actor,
        "student.correct_branch",
        student,
        old={"branch": previous},
        new={"branch": branch.code, "reason": reason},
    )
    notify([student.user], "account.branch", f"Your Branch is now {branch.code}.")
    return student


def preview_student_status(student, raw_reason):
    reason = clean_reason(raw_reason)
    if student.status not in REVERSIBLE_STUDENT:
        raise ActionNotAllowed("Only a mistaken Passed Out or Discontinued status can be reversed here.")
    from apps.core.corrections import token_for

    payload = {
        "kind": "student-status",
        "student": student.pk,
        "status": student.status,
        "placement": student.placement,
        "reason": reason,
    }
    effects = ["Sign-in is enabled. Former Batch duties are not restored."]
    return {
        "token": token_for(payload),
        "reason": reason,
        "old_status": student.status,
        "rows": [
            {"label": "Student", "current": str(student), "proposed": str(student)},
            {"label": "Status", "current": student.get_status_display(), "proposed": "Active"},
            {"label": "Placement", "current": student.placement, "proposed": student.placement},
            {"label": "Reason", "current": "—", "proposed": reason},
        ],
        "effects": effects,
        "hidden": [],
    }


@transaction.atomic
def reverse_student_status(actor, student, reason, old_status):
    require(actor, "student.correct", student)
    reason = clean_reason(reason)
    student = Student.objects.select_for_update().select_related("user").get(pk=student.pk)
    if student.status != old_status or student.status not in REVERSIBLE_STUDENT:
        _changed("This record changed. Review the updated correction.")
    previous = student.status
    student.status = S.ACTIVE
    student.save(update_fields=["status"])
    _sync_sign_in(student.user, True)
    record(
        actor,
        "student.reverse_status",
        student,
        old={"status": previous},
        new={"status": student.status, "reason": reason},
    )
    notify([student.user], "account.status", "Your account is Active again.")
    return student


def preview_faculty_status(faculty, raw_reason):
    reason = clean_reason(raw_reason)
    if faculty.status not in REVERSIBLE_FACULTY:
        raise ActionNotAllowed("Only a mistaken Retired or Left Institution status can be reversed here.")
    appointment = HodAppointment.objects.filter(faculty=faculty).select_related("user").first()
    effects = ["Sign-in is enabled. Former Mentor and Reviewer duties are not restored."]
    if appointment is not None and not appointment.user.is_active:
        effects.append(f"The Head of Department login {appointment.user.login_id} stays disabled.")
    roles = sorted(faculty.user.role_codes())
    from apps.core.corrections import token_for

    payload = {
        "kind": "faculty-status",
        "faculty": faculty.pk,
        "status": faculty.status,
        "roles": roles,
        "hod_active": appointment.user.is_active if appointment else None,
        "reason": reason,
    }
    return {
        "token": token_for(payload),
        "reason": reason,
        "old_status": faculty.status,
        "rows": [
            {"label": "Faculty", "current": str(faculty), "proposed": str(faculty)},
            {"label": "Status", "current": faculty.get_status_display(), "proposed": "Active"},
            {"label": "Roles", "current": ", ".join(roles) or "None", "proposed": ", ".join(roles) or "None"},
            {"label": "Reason", "current": "—", "proposed": reason},
        ],
        "effects": effects,
        "hidden": [],
    }


@transaction.atomic
def reverse_faculty_status(actor, faculty, reason, old_status):
    require(actor, "faculty.correct", faculty)
    reason = clean_reason(reason)
    faculty = Faculty.objects.select_for_update().select_related("user").get(pk=faculty.pk)
    if faculty.status != old_status or faculty.status not in REVERSIBLE_FACULTY:
        _changed("This record changed. Review the updated correction.")
    previous = faculty.status
    faculty.status = F.ACTIVE
    faculty.save(update_fields=["status"])
    _sync_sign_in(faculty.user, True)
    record(
        actor,
        "faculty.reverse_status",
        faculty,
        old={"status": previous},
        new={"status": faculty.status, "reason": reason},
    )
    notify([faculty.user], "account.status", "Your account is Active again.")
    return faculty


def preview_hod(faculty, branch_ids, raw_reason):
    from apps.accounts.services import HandoverConfirmationRequired, _verify_and_collect_transfers, branch_owner_map

    reason = clean_reason(raw_reason)
    if faculty.status != F.ACTIVE or not faculty.user.is_active:
        raise ActionNotAllowed("Restore this faculty member to Active before enabling the Head of Department login.")
    try:
        appointment = faculty.hod_appointment
    except HodAppointment.DoesNotExist:
        appointment = None
    if appointment is None:
        raise ActionNotAllowed("This faculty member has no Head of Department login to restore.")
    branches = list(Branch.objects.filter(pk__in=branch_ids, active=True).order_by("code"))
    if len(branches) != len(set(branch_ids)):
        raise ActionNotAllowed("Select active branches only.")
    current = list(appointment.branch_assignments.select_related("branch").order_by("branch__code"))
    affected = sorted({a.branch_id for a in current} | {b.pk for b in branches})
    owners = branch_owner_map(affected)
    transfers = []
    try:
        _verify_and_collect_transfers(
            affected_ids=affected,
            desired_branches=branches,
            target_appointment_id=appointment.pk,
            expected_owners=owners,
            confirm_transfer=False,
        )
    except HandoverConfirmationRequired as exc:
        transfers = exc.transfers
    effects = [f"The Head of Department sign-in {appointment.user.login_id} is enabled."]
    for item in transfers:
        effects.append(f"{item['branch'].code} moves from {item['previous'].user.login_id}.")
    if not branches:
        effects.append("No branches are assigned.")
    current_codes = ", ".join(a.branch.code for a in current) or "None"
    proposed_codes = ", ".join(b.code for b in branches) or "None"
    from apps.core.corrections import token_for

    payload = {
        "kind": "hod",
        "faculty": faculty.pk,
        "appointment": appointment.pk,
        "login": appointment.user.login_id,
        "active": appointment.user.is_active,
        "branches": [b.pk for b in branches],
        "owners": {str(k): v for k, v in owners.items()},
        "reason": reason,
    }
    return {
        "token": token_for(payload),
        "reason": reason,
        "branch_ids": [b.pk for b in branches],
        "owners": owners,
        "rows": [
            {"label": "Faculty", "current": faculty.user.full_name, "proposed": faculty.user.full_name},
            {
                "label": "Head of Department login",
                "current": appointment.user.login_id,
                "proposed": appointment.user.login_id,
            },
            {
                "label": "Login",
                "current": "Enabled" if appointment.user.is_active else "Disabled",
                "proposed": "Enabled",
            },
            {"label": "Branches", "current": current_codes, "proposed": proposed_codes},
            {"label": "Reason", "current": "—", "proposed": reason},
        ],
        "effects": effects,
        "hidden": [("branches", str(b.pk)) for b in branches],
    }


@transaction.atomic
def restore_hod_login(actor, faculty, branches, owners, reason):
    require(actor, "hod.restore", faculty)
    reason = clean_reason(reason)
    faculty = Faculty.objects.select_for_update().select_related("user").get(pk=faculty.pk)
    if faculty.status != F.ACTIVE or not faculty.user.is_active:
        raise ActionNotAllowed("Restore this faculty member to Active before enabling the Head of Department login.")
    appointment = HodAppointment.objects.select_for_update().select_related("user").filter(faculty=faculty).first()
    if appointment is None:
        raise ActionNotAllowed("This faculty member has no Head of Department login to restore.")
    was_active = appointment.user.is_active
    if not was_active:
        appointment.user.is_active = True
        appointment.user.save(update_fields=["is_active", "updated_at"])
    before = sorted(appointment.branch_assignments.values_list("branch__code", flat=True))
    update_hod_branches(actor, appointment, branches=branches, expected_owners=owners, confirm_transfer=True)
    after = sorted(appointment.branch_assignments.values_list("branch__code", flat=True))
    record(
        actor,
        "hod.restore",
        appointment,
        old={"login_id": appointment.user.login_id, "active": was_active, "branches": before},
        new={"login_id": appointment.user.login_id, "active": True, "branches": after, "reason": reason},
    )
    notify(
        [appointment.user],
        "account.hod_restored",
        f"Your Head of Department sign-in {appointment.user.login_id} is enabled.",
    )
    return appointment
