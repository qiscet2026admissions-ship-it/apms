from apps.core import permissions, roles
from apps.core.permissions import deny

from .models import BatchChangeRequest, SectionOffering

# Head staffing. A Mentor cannot open this screen; the view requires the permission.
permissions.register("coordinator.assign", [roles.ADMIN, roles.HEAD])

# fn(offering) -> True once Review 1 has begun for the Section (registered by reviews).
# Checked live, so Batches lock at the session start even before apms_tick records it (BR-70).
review_one_started = []


def _locked(offering):
    return offering.formation_status == SectionOffering.Status.LOCKED or any(
        started(offering) for started in review_one_started
    )


def mentor_assignment_for(user, offering):
    return offering.mentor_assignments.filter(active=True, faculty__user=user).first()


def _is_section_mentor(user, offering):
    return None if mentor_assignment_for(user, offering) else deny("You are not a Mentor of this Section.")


def _head_or_section_mentor(user, offering):
    return None if user.has_role(roles.HEAD) else _is_section_mentor(user, offering)


def _can_view_section(user, offering):
    """The Head watches every Section's formation; Mentors see only their own Sections."""
    if not user.has_role(roles.HEAD) and offering.semester.is_closed:
        return deny("Open My Batches to view your historical projects.")
    return _head_or_section_mentor(user, offering)


def _owns_batch(user, batch):
    if batch.mentor_assignment.active and batch.mentor_assignment.faculty.user_id == user.pk:
        return None
    return deny("You can change only your own Batches.")


def _owns_batch_or_head(user, batch):
    return None if user.has_role(roles.HEAD) else _owns_batch(user, batch)


def semester_closed(offering):
    """Why Batches cannot be formed in this Section's semester now, or None while it is running."""
    semester = offering.semester
    if semester.status == "CONFIGURATION":
        return f"Batch formation opens when {semester.label} starts."
    if semester.status != "ACTIVE" or semester.is_closed:
        return f"{semester.label} is {semester.get_status_display().lower()}; its Batches can no longer change."
    return None


def _formation_open(user, obj):
    offering = getattr(obj, "offering", obj)
    reason = semester_closed(offering)
    if reason:
        return deny(reason)
    if _locked(offering):
        return deny("Batches are locked for this semester because Review 1 has begun.")
    if offering.formation_status == SectionOffering.Status.OPEN:
        return None
    return deny("Batch formation is finalised. Reopen it before making changes.")


def _semester_open(user, batch):
    reason = semester_closed(batch.offering)
    return deny(reason) if reason else None


def _project_open(user, batch):
    project = getattr(batch, "project", None)
    return deny("This Batch's project is closed and locked.") if project and project.is_closed else None


def _section_projects_open(user, offering):
    from apps.projects.models import Project

    if offering.batches.filter(project__status__in=Project.CLOSED_STATUSES).exists():
        return deny("A project in this Section is closed and locked.")
    return None


def _semester_running(user, obj):
    """Leader changes and student moves run through the active semester, after finalisation and Review 1."""
    offering = getattr(obj, "offering", obj)
    reason = semester_closed(offering)
    return deny(reason) if reason else None


def _batch_mentor(user, batch):
    """Admin skips scope checks, so the mentor check has to live in state."""
    assignment = batch.mentor_assignment
    if assignment.active and assignment.faculty.user_id == user.pk and user.has_role(roles.MENTOR):
        return None
    return deny("You can change only your own Batches.")


def _can_reopen_formation(user, offering):
    reason = semester_closed(offering)
    return deny(reason) if reason else _not_locked(user, offering)


def _assignable_semester(user, semester):
    if semester.academic_year.status != "ACTIVE":
        return deny("Mentors are assigned in the active academic year.")
    if semester.status not in ("CONFIGURATION", "ACTIVE"):
        return deny(f"{semester.label} can no longer be changed.")
    return None


def _not_locked(user, offering):
    if _locked(offering):
        return deny("Batches are locked for this semester because Review 1 has begun.")
    return None


def _can_decide_change(user, change):
    if change.status != BatchChangeRequest.Status.PENDING or change.batch_id is None:
        return deny("This request has already been decided or has expired.")
    if change.kind == BatchChangeRequest.Kind.TRANSFER:
        # BR-71: the other Mentor decides; the Head and Admin may decide in their place.
        asked = user.has_role(roles.MENTOR) and change.transfer_decider == user
        if not (asked or user.has_role(roles.HEAD) or user.has_role(roles.ADMIN)):
            return deny("Only the other Mentor, the Head or Admin can decide this transfer.")
        if (
            not change.incoming.active
            or change.destination is None
            or change.destination.mentor_assignment_id != change.incoming_id
        ):
            return deny("The receiving Batch changed. Ask for the transfer again.")
        return _semester_running(user, change.offering)
    if not (user.has_role(roles.HEAD) or user.has_role(roles.ADMIN)):
        return deny("The Head of Projects decides Batch reassignments.")
    reason = semester_closed(change.offering)
    if reason:
        return deny(reason)
    return _assignable_semester(user, change.offering.semester)


def _formation_over(user, batch):
    if _formation_open(user, batch) is None:
        return deny("Batches are still being formed. Use Edit Batch.")
    return None


def _change_pending(user, change):
    if change.status != BatchChangeRequest.Status.PENDING:
        return deny("This request has already been decided or has expired.")
    return _semester_running(user, change.offering)


def _asked_for_change(user, change):
    """A state check, so Admin does not withdraw a request in the Mentor's name."""
    return None if change.asked_by == user else deny("Only the Mentor who asked can withdraw it.")


def _oversees_or_asked(user, change):
    return None if user.has_role(roles.HEAD) else _asked_for_change(user, change)


def waits_for(user, change):
    """The person a request is addressed to; the Head and Admin can also decide a Mentor's transfer."""
    if change.kind == BatchChangeRequest.Kind.TRANSFER:
        return change.transfer_decider == user
    return user.has_role(roles.HEAD)


def _someone_else_decides(user, change):
    return deny("This request is waiting for your own decision.") if waits_for(user, change) else None


# Permission Matrix §10–11.
permissions.register("mentor.assign", [roles.ADMIN, roles.HEAD], state=[_assignable_semester])
permissions.register("batch.workspace", [roles.ADMIN, roles.HEAD, roles.MENTOR])
permissions.register("batch.view_section", [roles.ADMIN, roles.HEAD, roles.MENTOR], scope=[_can_view_section])
permissions.register("batch.remind", [roles.ADMIN, roles.HEAD])
permissions.register("batch.create", [roles.ADMIN, roles.MENTOR], scope=[_is_section_mentor], state=[_formation_open])
permissions.register(
    "batch.edit_own", [roles.ADMIN, roles.MENTOR], scope=[_owns_batch], state=[_formation_open, _project_open]
)
permissions.register(
    "batch.set_leader",
    [roles.ADMIN, roles.MENTOR],
    scope=[_owns_batch],
    state=[_semester_running, _batch_mentor],
)
permissions.register(
    "batch.move_member",
    [roles.ADMIN, roles.MENTOR],
    scope=[_owns_batch],
    state=[_semester_running, _project_open, _batch_mentor],
)
permissions.register(
    "batch.set_venue",
    [roles.ADMIN, roles.HEAD, roles.MENTOR],
    scope=[_owns_batch_or_head],
    state=[_semester_open, _project_open],
)
permissions.register(
    "batch.set_section_venue",
    [roles.ADMIN, roles.HEAD, roles.MENTOR],
    scope=[_head_or_section_mentor],
    state=[_semester_running, _section_projects_open],
)
permissions.register("batch.confirm", [roles.MENTOR], scope=[_is_section_mentor], state=[_formation_open])
permissions.register(
    "batch.reopen", [roles.ADMIN, roles.MENTOR], scope=[_is_section_mentor], state=[_can_reopen_formation]
)
permissions.register("batch.request_reassignment", [roles.MENTOR], scope=[_owns_batch], state=[_semester_open])
permissions.register("batch.correct", [roles.ADMIN], state=[_semester_running])
# The Head and Admin approve these changes, so their own apply at once, before or after finalisation.
permissions.register("batch.change_member", [roles.ADMIN, roles.HEAD], state=[_semester_running, _project_open])
permissions.register(
    "batch.request_member_change",
    [roles.MENTOR],
    scope=[_owns_batch],
    state=[_semester_running, _project_open, _batch_mentor, _formation_over],
)
permissions.register("batch.decide_change", [roles.MENTOR, roles.HEAD], state=[_can_decide_change])
permissions.register("batch.withdraw_change", [roles.MENTOR], state=[_change_pending, _asked_for_change])
permissions.register(
    "batch.remind_change",
    [roles.ADMIN, roles.HEAD, roles.MENTOR],
    scope=[_oversees_or_asked],
    state=[_change_pending, _someone_else_decides],
)
permissions.register("batch.allocate", [roles.ADMIN], state=[_formation_open])
permissions.register("batch.configure_reminders", [roles.ADMIN])
