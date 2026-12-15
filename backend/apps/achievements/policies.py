from apps.core import permissions, roles
from apps.core.permissions import can, deny
from apps.projects.policies import historical_access, is_own_mentor


def _verifier_active(achievement):
    from .services import verifier_active

    return verifier_active(achievement)


def _is_submitter(user, achievement):
    return None if achievement.submitted_by_id == user.pk else deny("You can change only your own submissions.")


def _verifier_scope(user, achievement):
    """A Mentor decides their own queue; unassigned and orphaned entries go to the Admin (who passes scope checks)."""
    verifier = achievement.verifier
    if verifier is not None and verifier.user_id == user.pk and _verifier_active(achievement):
        return None
    return deny("This achievement is not in your verification queue.")


def _can_see(user, achievement):
    project = achievement.project
    if project is not None and project.semester.is_closed:
        return historical_access(user, project)
    if user.has_role(roles.HEAD):
        return None
    if achievement.submitted_by_id == user.pk:
        return None
    verifier = achievement.verifier
    if verifier is not None and verifier.user_id == user.pk:
        return None
    if achievement.students.filter(user=user).exists():
        return None
    if project is not None:
        if is_own_mentor(user, project):
            return None
        if achievement.status == achievement.Status.VERIFIED and can(user, "project.view", project):
            return None
    if user.has_role(roles.MENTOR):
        from .services import mentor_scope

        if mentor_scope(user).filter(pk=achievement.pk).exists():
            return None
    return deny("You cannot open this achievement.")


def _not_verified(user, achievement):
    if achievement.status == achievement.Status.VERIFIED:
        return deny("A verified achievement cannot be changed.")
    return None


def _year_open(user, achievement):
    if achievement.academic_year.status == "ARCHIVED":
        return deny("This academic year is archived.")
    return None


def _semester_open(user, achievement):
    project = achievement.project
    if project is not None and project.semester.is_closed:
        return deny("This project's records are closed and read-only.")
    return None


def _is_submitted(user, achievement):
    if achievement.status != achievement.Status.SUBMITTED:
        return deny("Only a submitted achievement can be decided.")
    return None


def _is_verified(user, achievement):
    if achievement.status != achievement.Status.VERIFIED:
        return deny("Only a verified achievement can be reopened.")
    return None


permissions.register("achievement.submit", [roles.STUDENT])
permissions.register(
    "achievement.edit_own", [roles.STUDENT], scope=[_is_submitter], state=[_not_verified, _year_open, _semester_open]
)
permissions.register(
    "achievement.verify", [roles.MENTOR], scope=[_verifier_scope], state=[_is_submitted, _semester_open]
)
permissions.register("achievement.reopen", [roles.HEAD, roles.ADMIN], state=[_is_verified, _semester_open])
permissions.register("achievement.view", list(roles.ALL_ROLES), scope=[_can_see])
permissions.register("achievement.report", [roles.HEAD, roles.ADMIN])
