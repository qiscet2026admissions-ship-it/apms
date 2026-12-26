from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.notifications.services import notify

from .models import HodAppointment, HodBranchAssignment, Role, User, UserRole


class HandoverConfirmationRequired(ActionNotAllowed):
    """Raised when one or more selected branches already belong to another HoD and transfer was not confirmed."""

    def __init__(self, transfers):
        self.transfers = transfers
        details = "; ".join(f"{t['branch'].code} (currently {t['previous']})" for t in transfers)
        super().__init__(f"Confirm branch transfer before saving: {details}.")


class ConcurrentAssignmentChange(ActionNotAllowed):
    """Raised when branch ownership changed between loading the form/confirmation and saving."""

    def __init__(self, reason="Branch assignments changed while you were reviewing them. Please check the updated current HoD list and confirm again."):
        super().__init__(reason)


def _set_default_password(actor, user, new_password):
    validate_password(new_password, user)
    user.set_password(new_password)
    user.must_change_password = True
    user.save(update_fields=["password", "must_change_password", "updated_at"])
    record(actor, "user.password_reset", user)


@transaction.atomic
def reset_password(actor, user, new_password):
    require(actor, "user.reset_password", user)
    _set_default_password(actor, user, new_password)


@transaction.atomic
def reset_student_password(actor, member, new_password):
    from apps.batches.services import lock_offering

    # Serialize the permission check and reset with student transfers and Batch reassignments.
    lock_offering(member.batch.offering)
    require(actor, "user.reset_student_password", member)
    _set_default_password(actor, member.enrollment.student.user, new_password)


def password_changed(user):
    """Called after a user sets their own password."""
    if user.must_change_password:
        user.must_change_password = False
        user.save(update_fields=["must_change_password", "updated_at"])


@transaction.atomic
def assign_head(actor, new_head):
    """Make `new_head` the only Head of Projects (BR-19, BR-20)."""
    require(actor, "user.assign_head", new_head)
    combined = new_head.role_codes() | {roles.HEAD}
    if reason := roles.dedicated_conflict(combined):
        raise ActionNotAllowed(reason)
    if roles.head_conflict(combined):
        raise ActionNotAllowed(
            f"{new_head.full_name} is a Mentor or Reviewer. Make a separate login the Head of Projects, "
            "or remove those roles first."
        )
    head_role = Role.objects.select_for_update().get(code=roles.HEAD)  # serialises concurrent changes
    previous = list(User.objects.filter(userrole__role=head_role).exclude(pk=new_head.pk))
    if not previous and new_head.has_role(roles.HEAD):
        return
    UserRole.objects.filter(role=head_role).exclude(user=new_head).delete()
    UserRole.objects.get_or_create(user=new_head, role=head_role)
    new_head.__dict__.pop("_role_codes", None)
    record(
        actor,
        "user.head_assign",
        new_head,
        old={"head": [u.login_id for u in previous]},
        new={"head": new_head.login_id},
    )
    notify([new_head], "account.head_assigned", "You are now Head of Projects")
    if previous:
        notify(previous, "account.head_replaced", f"{new_head.full_name} is now Head of Projects")


# ------------------------------------------------------- Head of Department


def branch_owner_map(branches=None):
    """Map branch.pk -> current HodAppointment.pk (or None if unassigned)."""
    from apps.academics.models import Branch

    qs = Branch.objects.filter(active=True) if branches is None else branches
    branch_ids = [b.pk if hasattr(b, "pk") else int(b) for b in qs]
    owners = dict.fromkeys(branch_ids, None)
    for branch_id, appointment_id in HodBranchAssignment.objects.filter(branch_id__in=branch_ids).values_list(
        "branch_id", "appointment_id"
    ):
        owners[branch_id] = appointment_id
    return owners


def encode_branch_snapshot(owners):
    """Deterministic snapshot string for detecting stale confirmations and concurrent handovers."""
    return ",".join(f"{int(bid)}:{int(aid) if aid is not None else 0}" for bid, aid in sorted(owners.items()))


def decode_branch_snapshot(raw):
    """Parse an encoded snapshot back into {branch_id: appointment_id or None}."""
    if not raw or not isinstance(raw, str):
        raise ConcurrentAssignmentChange()
    owners = {}
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        bid_str, sep, aid_str = part.partition(":")
        if not sep or not bid_str.isdigit() or not aid_str.isdigit():
            raise ConcurrentAssignmentChange()
        bid, aid = int(bid_str), int(aid_str)
        owners[bid] = aid or None
    return owners


def active_hod_appointment(user):
    """Return the signed-in user's active HodAppointment when enabled, active-faculty and assigned; else None."""
    if not can(user, "hod.view"):
        return None
    return HodAppointment.objects.select_related("faculty__user", "faculty__department").filter(user=user).first()


def require_hod_access(user):
    """Enforce active HoD login, active Faculty record and current branch assignment."""
    require(user, "hod.view")
    return HodAppointment.objects.select_related("faculty__user", "faculty__department").get(user=user)


def active_hod_branches(user):
    """Active Branch queryset currently assigned to an eligible HoD user; empty otherwise."""
    from apps.academics.models import Branch

    if not can(user, "hod.view"):
        return Branch.objects.none()
    return Branch.objects.filter(
        hod_assignments__appointment__user=user,
        hod_assignments__appointment__faculty__status="ACTIVE",
    ).order_by("code")


def hod_duties(faculty):
    """academics.faculty_duty_checks: active HoD branch ownership blocks faculty deactivation."""
    codes = list(
        HodBranchAssignment.objects.filter(appointment__faculty=faculty)
        .select_related("branch")
        .order_by("branch__code")
        .values_list("branch__code", flat=True)
    )
    if not codes:
        return []
    return [f"Head of Department ({', '.join(codes)}) — reassign or remove branches first"]


def _verify_and_collect_transfers(*, affected_ids, desired_branches, target_appointment_id, expected_owners, confirm_transfer):
    current_rows = {
        row.branch_id: row
        for row in HodBranchAssignment.objects.select_related("appointment__user", "appointment__faculty__user", "branch")
        .filter(branch_id__in=affected_ids)
    }
    if expected_owners is not None:
        for bid in affected_ids:
            actual = current_rows[bid].appointment_id if bid in current_rows else None
            if bid not in expected_owners or expected_owners[bid] != actual:
                raise ConcurrentAssignmentChange()

    transfers = []
    for branch in desired_branches:
        existing = current_rows.get(branch.pk)
        if existing is not None and existing.appointment_id != target_appointment_id:
            transfers.append({"branch": branch, "previous": existing.appointment, "assignment": existing})
    if transfers and not confirm_transfer:
        raise HandoverConfirmationRequired(transfers)
    return current_rows, transfers


def _record_displaced_handovers(actor, new_owner_name, displaced_before):
    """Audit and notify each outgoing HoD whose branches were transferred away."""
    for prev_appt, before_codes in displaced_before.items():
        after_codes = sorted(
            prev_appt.branch_assignments.select_related("branch").values_list("branch__code", flat=True)
        )
        moved = sorted(set(before_codes) - set(after_codes))
        record(
            actor,
            "hod.branches_change",
            prev_appt,
            old={"login_id": prev_appt.user.login_id, "faculty": prev_appt.faculty.employee_id, "branches": before_codes},
            new={"login_id": prev_appt.user.login_id, "faculty": prev_appt.faculty.employee_id, "branches": after_codes},
        )
        if moved:
            notify(
                [prev_appt.user],
                "account.hod_handover",
                f"HoD handover: {', '.join(moved)} transferred to {new_owner_name}",
            )


@transaction.atomic
def appoint_hod(
    actor,
    *,
    faculty,
    login_id,
    initial_password,
    branches,
    expected_owners=None,
    confirm_transfer=False,
):
    """Issue a dedicated HoD login for an active Faculty member and assign branches atomically."""
    from apps.academics.models import Branch, Faculty

    require(actor, "hod.manage")
    Role.objects.select_for_update().get(code=roles.HOD)  # serialises all concurrent HoD appointments and handovers
    faculty = Faculty.objects.select_for_update().select_related("user").get(pk=faculty.pk)
    if faculty.status != "ACTIVE" or not faculty.user.is_active:
        raise ActionNotAllowed("Only an active faculty member can be appointed Head of Department.")
    if HodAppointment.objects.filter(faculty=faculty).exists():
        raise ActionNotAllowed(f"{faculty.user.full_name} already has a dedicated Head of Department login.")

    login_id = (login_id or "").strip()
    if not login_id:
        raise ActionNotAllowed("Enter a dedicated Login ID for the Head of Department account.")
    if len(login_id) > 100:
        raise ActionNotAllowed("Login ID is at most 100 characters.")
    if User.objects.filter(login_id__iexact=login_id).exists():
        raise ActionNotAllowed(f"Login ID '{login_id}' is already in use.")

    branch_ids = list(dict.fromkeys(b.pk if hasattr(b, "pk") else int(b) for b in (branches or ())))
    if not branch_ids:
        raise ActionNotAllowed("Select at least one branch for a new Head of Department appointment.")
    locked_branches = list(Branch.objects.select_for_update().filter(pk__in=branch_ids).order_by("pk"))
    if len(locked_branches) != len(branch_ids) or any(not b.active for b in locked_branches):
        raise ActionNotAllowed("Select active branches only.")

    candidate = User(
        login_id=login_id,
        full_name=faculty.user.full_name,
        email=faculty.user.email,
        phone=faculty.user.phone,
    )
    try:
        validate_password(initial_password or "", candidate)
    except ValidationError as exc:
        raise ActionNotAllowed(" ".join(exc.messages)) from None

    _, transfers = _verify_and_collect_transfers(
        affected_ids=sorted(branch_ids),
        desired_branches=locked_branches,
        target_appointment_id=None,
        expected_owners=expected_owners,
        confirm_transfer=confirm_transfer,
    )

    displaced_before = {}
    previous_owners = {}
    for item in transfers:
        prev_appt = item["previous"]
        previous_owners[item["branch"].code] = prev_appt.user.login_id
        if prev_appt not in displaced_before:
            displaced_before[prev_appt] = sorted(
                prev_appt.branch_assignments.select_related("branch").values_list("branch__code", flat=True)
            )

    hod_user = User.objects.create_user(
        login_id=login_id,
        full_name=faculty.user.full_name,
        password=initial_password,
        email=faculty.user.email,
        phone=faculty.user.phone,
        is_active=True,
        must_change_password=True,
    )
    hod_user.grant_role(roles.HOD)
    appointment = HodAppointment.objects.create(user=hod_user, faculty=faculty, created_by=actor)

    if transfers:
        HodBranchAssignment.objects.filter(pk__in=[t["assignment"].pk for t in transfers]).delete()
    for branch in locked_branches:
        HodBranchAssignment.objects.create(appointment=appointment, branch=branch, assigned_by=actor)

    _record_displaced_handovers(actor, faculty.user.full_name, displaced_before)
    new_codes = sorted(b.code for b in locked_branches)
    old_payload = {"branches": []}
    if previous_owners:
        old_payload["previous_owners"] = dict(sorted(previous_owners.items()))
    record(
        actor,
        "hod.appoint",
        appointment,
        old=old_payload,
        new={"login_id": hod_user.login_id, "faculty": faculty.employee_id, "branches": new_codes},
    )
    notify([hod_user], "account.hod_assigned", f"You are now Head of Department for {', '.join(new_codes)}")
    return appointment


@transaction.atomic
def update_hod_branches(
    actor,
    appointment,
    *,
    branches,
    expected_owners=None,
    confirm_transfer=False,
):
    """Update an existing HoD's branch assignments atomically, handling handovers and branch removal."""
    from apps.academics.models import Branch

    require(actor, "hod.manage", appointment)
    Role.objects.select_for_update().get(code=roles.HOD)  # serialises all concurrent HoD appointments and handovers
    appointment = (
        HodAppointment.objects.select_for_update()
        .select_related("user", "faculty__user")
        .get(pk=appointment.pk)
    )

    desired_ids = list(dict.fromkeys(b.pk if hasattr(b, "pk") else int(b) for b in (branches or ())))
    if desired_ids and (appointment.faculty.status != "ACTIVE" or not appointment.user.is_active):
        raise ActionNotAllowed(
            "Only an active faculty member with an enabled HoD account can hold branch assignments."
        )

    current_assignments = {
        a.branch_id: a for a in appointment.branch_assignments.select_related("branch")
    }
    affected_ids = sorted(set(current_assignments) | set(desired_ids))
    locked_branches = {
        b.pk: b for b in Branch.objects.select_for_update().filter(pk__in=affected_ids).order_by("pk")
    }
    if any(bid not in locked_branches for bid in desired_ids):
        raise ActionNotAllowed("Select valid branches only.")
    desired_branches = [locked_branches[bid] for bid in desired_ids]
    if any(not b.active and b.pk not in current_assignments for b in desired_branches):
        raise ActionNotAllowed("Select active branches only.")

    _, transfers = _verify_and_collect_transfers(
        affected_ids=affected_ids,
        desired_branches=desired_branches,
        target_appointment_id=appointment.pk,
        expected_owners=expected_owners,
        confirm_transfer=confirm_transfer,
    )

    if set(current_assignments) == set(desired_ids):
        return appointment

    old_codes = sorted(a.branch.code for a in current_assignments.values())
    displaced_before = {}
    previous_owners = {}
    for item in transfers:
        prev_appt = item["previous"]
        previous_owners[item["branch"].code] = prev_appt.user.login_id
        if prev_appt not in displaced_before:
            displaced_before[prev_appt] = sorted(
                prev_appt.branch_assignments.select_related("branch").values_list("branch__code", flat=True)
            )

    removed_ids = set(current_assignments) - set(desired_ids)
    if removed_ids:
        HodBranchAssignment.objects.filter(appointment=appointment, branch_id__in=removed_ids).delete()
    if transfers:
        HodBranchAssignment.objects.filter(pk__in=[t["assignment"].pk for t in transfers]).delete()
    for bid in desired_ids:
        if bid not in current_assignments:
            HodBranchAssignment.objects.create(
                appointment=appointment,
                branch=locked_branches[bid],
                assigned_by=actor,
            )
    appointment.save(update_fields=["updated_at"])

    _record_displaced_handovers(actor, appointment.faculty.user.full_name, displaced_before)
    new_codes = sorted(b.code for b in desired_branches)
    old_payload = {
        "login_id": appointment.user.login_id,
        "faculty": appointment.faculty.employee_id,
        "branches": old_codes,
    }
    if previous_owners:
        old_payload["previous_owners"] = dict(sorted(previous_owners.items()))
    record(
        actor,
        "hod.branches_change",
        appointment,
        old=old_payload,
        new={
            "login_id": appointment.user.login_id,
            "faculty": appointment.faculty.employee_id,
            "branches": new_codes,
        },
    )
    if new_codes:
        notify(
            [appointment.user],
            "account.hod_branches_updated",
            f"Your Head of Department branches are now {', '.join(new_codes)}",
        )
    else:
        notify(
            [appointment.user],
            "account.hod_branches_cleared",
            "You no longer have assigned Head of Department branches",
        )
    return appointment
