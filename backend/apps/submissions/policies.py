from apps.core import permissions, roles
from apps.core.permissions import deny
from apps.projects.policies import is_member, is_own_mentor


def _member(user, submission):
    return None if is_member(user, submission.project) else deny("Only members of this Batch can do this.")


def _own_mentor(user, submission):
    return None if is_own_mentor(user, submission.project) else deny("Only the Batch's Mentor can do this.")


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


permissions.register("final.upload", [roles.ADMIN, roles.STUDENT], scope=[_member], state=[_open, _students_turn])
permissions.register("final.review", [roles.ADMIN, roles.MENTOR], scope=[_own_mentor], state=[_mentors_turn])
