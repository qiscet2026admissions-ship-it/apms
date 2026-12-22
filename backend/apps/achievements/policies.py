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
        # An outside event stays off the verified list, so the project page is what makes it readable.
        on_project = achievement.outside or achievement.status == achievement.Status.VERIFIED
        if on_project and can(user, "project.view", project):
            return None
    if user.has_role(roles.MENTOR):
        from .services import mentor_scope

        if mentor_scope(user).filter(pk=achievement.pk).exists():
            return None
    if getattr(achievement, "outside", False) and user.has_role(roles.HOD):
        from apps.accounts.services import active_hod_branches

        if achievement.students.filter(branch__in=active_hod_branches(user)).exists():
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


def _outside_semester(user, achievement):
    from apps.dashboard.services import active_semester

    if achievement.academic_year.status == "ARCHIVED":
        return deny("This academic year is archived.")
    if achievement.project_id is not None:
        if achievement.project.semester.is_closed:
            return deny("This project's records are closed and read-only.")
        return None
    semester = active_semester()
    if semester is None or semester.is_closed:
        return deny("This project's records are closed and read-only.")
    return None


def _filer(user, achievement):
    if achievement.submitted_by_id == user.pk:
        return None
    return deny("You can change only your own submissions.")


def _mentor_decides(user, achievement):
    from .services import verifier_active

    if not achievement.outside or achievement.status != achievement.Status.AWAITING_MENTOR:
        return deny("This outside event is not waiting for the Mentor.")
    orphan = not verifier_active(achievement)
    if user.has_role(roles.ADMIN) and orphan:
        return None
    verifier = achievement.verifier
    if user.has_role(roles.MENTOR) and verifier is not None and verifier.user_id == user.pk and not orphan:
        return None
    if orphan:
        return deny("The Admin decides this outside event.")
    return deny("This outside event is not in your queue.")


def _hod_decides(user, achievement):
    from apps.accounts.services import active_hod_branches

    if not achievement.outside or achievement.status != achievement.Status.AWAITING_HOD:
        return deny("This outside event is not waiting for the Head of Department.")
    if not user.has_role(roles.HOD):
        return deny("The Head of Department decides this step.")
    waiting = achievement.outside_decisions.filter(decided_at__isnull=True, branch__in=active_hod_branches(user))
    if waiting.exists():
        return None
    return deny("This outside event is not waiting for your branch.")


def _may_send_back(user, achievement):
    if _mentor_decides(user, achievement) is None or _hod_decides(user, achievement) is None:
        return None
    return deny("This outside event is not waiting for you.")


def _returned(user, achievement):
    if not achievement.outside or achievement.status != achievement.Status.RETURNED:
        return deny("This outside event can be changed only after it is sent back.")
    return _filer(user, achievement)


def _withdrawable(user, achievement):
    allowed = (
        achievement.Status.AWAITING_MENTOR,
        achievement.Status.AWAITING_HOD,
        achievement.Status.RETURNED,
    )
    if not achievement.outside or achievement.status not in allowed:
        return deny("This outside event cannot be withdrawn.")
    return _filer(user, achievement)


def _result_open(user, achievement):
    from django.utils import timezone

    from .outside import result_when

    if not achievement.outside or achievement.status != achievement.Status.ATTENDING:
        return deny("The result can be saved once the outside event is approved.")
    if achievement.submitted_by_id != user.pk:
        return deny("You can change only your own submissions.")
    if achievement.achieved_on > timezone.localdate():
        return deny(f"The result can be saved on or after {result_when(achievement)}.")
    return None


permissions.register("achievement.submit", [roles.STUDENT])
permissions.register(
    "achievement.edit_own", [roles.STUDENT], scope=[_is_submitter], state=[_not_verified, _year_open, _semester_open]
)
permissions.register(
    "achievement.verify", [roles.MENTOR], scope=[_verifier_scope], state=[_is_submitted, _semester_open]
)
permissions.register("achievement.reopen", [roles.HEAD, roles.ADMIN], state=[_is_verified, _semester_open])
permissions.register("achievement.view", roles.ALL_ROLES, scope=[_can_see])
permissions.register("achievement.report", [roles.HEAD, roles.ADMIN])
permissions.register(
    "outside.decide_mentor", [roles.MENTOR, roles.ADMIN], state=[_mentor_decides, _outside_semester]
)
permissions.register("outside.decide_hod", [roles.HOD], state=[_hod_decides, _outside_semester])
permissions.register(
    "outside.send_back", [roles.MENTOR, roles.HOD, roles.ADMIN], state=[_may_send_back, _outside_semester]
)
permissions.register("outside.revise", [roles.STUDENT], state=[_returned, _outside_semester])
permissions.register("outside.withdraw", [roles.STUDENT], state=[_withdrawable, _outside_semester])
permissions.register("outside.save_result", [roles.STUDENT], state=[_result_open, _outside_semester])
