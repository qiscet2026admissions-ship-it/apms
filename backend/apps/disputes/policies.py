from apps.core import permissions, roles
from apps.core.permissions import deny
from apps.projects.policies import historical_access, is_own_mentor


def side_of(user, challenge):
    """'MENTOR' or 'REVIEWER' if the user takes part in this challenge, else None."""
    if is_own_mentor(user, challenge.project):
        return "MENTOR"
    assignment = challenge.review.reviewer_assignments.filter(batch=challenge.project.batch).first()
    if assignment and assignment.reviewer.user_id == user.pk:
        return "REVIEWER"
    return None


def _involved_or_head(user, challenge):
    if challenge.project.semester.is_closed:
        return historical_access(user, challenge)
    if user.has_role(roles.HEAD) or side_of(user, challenge):
        return None
    return deny("Only the Mentor, the Reviewer and the Head of Projects can see the proposals.")  # BR-205


def _participant(user, challenge):
    return None if side_of(user, challenge) else deny("Only this Batch's Mentor and Reviewer can propose values.")


def _open(user, challenge):
    if challenge.project.semester.is_closed or challenge.project.is_closed:
        return deny("This project is closed and read-only.")
    return None if challenge.is_open else deny("This challenge is resolved; the agreed values are fixed.")


# Permission Matrix §23. The Head sets deadlines and reminds but never chooses the pair (BR-209).
permissions.register("dispute.view", [roles.ADMIN, roles.HEAD, roles.MENTOR, roles.REVIEWER], scope=[_involved_or_head])
permissions.register(
    "dispute.propose", [roles.ADMIN, roles.MENTOR, roles.REVIEWER], scope=[_participant], state=[_open]
)
permissions.register("dispute.manage_deadline", [roles.ADMIN, roles.HEAD], state=[_open])
