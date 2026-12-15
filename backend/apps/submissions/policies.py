from django.utils import timezone

from apps.core import permissions, roles
from apps.core.permissions import deny
from apps.projects.policies import is_member, is_own_mentor, project_open


def _member(user, submission):
    return None if is_member(user, submission.project) else deny("Only members of this Batch can do this.")


def _own_mentor(user, submission):
    if user.has_role(roles.MENTOR) and is_own_mentor(user, submission.project):
        return None
    return deny("Only the Batch's assigned Mentor can do this.")


def _active_semester(user, submission):
    semester = submission.project.semester
    if semester.status != "ACTIVE" or semester.academic_year.status != "ACTIVE":
        return deny(f"{semester.label} is not active.")
    return None


def _deadline_set(user, submission):
    if submission.project.semester.final_submission_deadline is None:
        return deny("Set a final submission deadline in Semester Setup.")
    return None


def _open(user, submission):
    from .services import opens_after

    review = opens_after(submission.project)
    if review is not None:
        return deny(f"Final submission opens when {review} results are released.")  # BR-249
    return None


def _students_turn(user, submission):
    if submission.editable_by_students:
        return None
    if submission.status == "APPROVED":
        return deny("The final submission is approved and locked.")
    return deny("The final submission is with the Mentor.")


def _mentors_turn(user, submission):
    return None if submission.awaiting_mentor else deny("There is no submitted final submission to review.")


def _past_deadline(user, submission):
    if timezone.now() <= submission.project.semester.final_submission_deadline:
        return deny("A project can be marked Incomplete after the final submission deadline.")
    return None


def _closed_project(user, submission):
    return None if submission.project.is_closed else deny("Only a closed project can be reopened.")


permissions.register(
    "final.upload",
    [roles.STUDENT],
    scope=[_member],
    state=[_active_semester, project_open, _deadline_set, _open, _students_turn],
)
permissions.register(
    "final.review",
    [roles.MENTOR],
    state=[_own_mentor, _active_semester, project_open, _mentors_turn],
)
permissions.register(
    "final.mark_incomplete",
    [roles.MENTOR],
    state=[_own_mentor, _active_semester, project_open, _deadline_set, _past_deadline, _students_turn],
)
permissions.register("final.reopen", [roles.ADMIN, roles.HEAD], state=[_active_semester, _closed_project])
