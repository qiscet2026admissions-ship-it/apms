from apps.core import permissions, roles
from apps.core.permissions import deny

from .models import SectionOffering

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
    """The Head watches every Section's formation; Mentors see only their own Sections."""
    return None if user.has_role(roles.HEAD) else _is_section_mentor(user, offering)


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
    if semester.status != "ACTIVE":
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


# Permission Matrix §10–11.
permissions.register("mentor.assign", [roles.ADMIN, roles.HEAD], state=[_assignable_semester])
permissions.register("batch.view_section", [roles.ADMIN, roles.HEAD, roles.MENTOR], scope=[_head_or_section_mentor])
permissions.register("batch.remind", [roles.ADMIN, roles.HEAD])
permissions.register("batch.create", [roles.ADMIN, roles.MENTOR], scope=[_is_section_mentor], state=[_formation_open])
permissions.register("batch.edit_own", [roles.ADMIN, roles.MENTOR], scope=[_owns_batch], state=[_formation_open])
permissions.register(
    "batch.set_venue", [roles.ADMIN, roles.HEAD, roles.MENTOR], scope=[_owns_batch_or_head], state=[_semester_open]
)
permissions.register("batch.confirm", [roles.MENTOR], scope=[_is_section_mentor], state=[_formation_open])
permissions.register("batch.reopen", [roles.ADMIN, roles.MENTOR], scope=[_is_section_mentor], state=[_not_locked])
