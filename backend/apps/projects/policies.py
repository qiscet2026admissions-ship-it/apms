from apps.batches.models import BatchMember
from apps.core import permissions, roles
from apps.core.permissions import deny

# Other modules extend these:
#   project_viewers: fn(user, project) -> bool, e.g. a Reviewer assigned to the Batch
#   trl_blockers: fn(project) -> reason or None, e.g. an unresolved Milestone/TRL challenge
project_viewers = []
trl_blockers = []
milestone_blockers = []


def _project(obj):
    return getattr(obj, "project", None) if not hasattr(obj, "batch_id") else obj


def is_own_mentor(user, project):
    a = project.batch.mentor_assignment
    return a.active and a.faculty.user_id == user.pk


def is_section_mentor(user, project):
    return project.batch.offering.mentor_assignments.filter(active=True, faculty__user=user).exists()


def is_member(user, project):
    return BatchMember.objects.filter(batch=project.batch, enrollment__student__user=user).exists()


def _may_view(user, obj):
    project = _project(obj)
    if user.has_role(roles.HEAD) or is_section_mentor(user, project) or is_member(user, project):
        return None
    if any(viewer(user, project) for viewer in project_viewers):
        return None
    return deny("You cannot open this project.")


def _may_view_progress(user, obj):
    """Head, the Batch's own Mentor, its students and assigned Reviewers (Permission Matrix §15)."""
    project = _project(obj)
    if user.has_role(roles.HEAD) or is_own_mentor(user, project) or is_member(user, project):
        return None
    if any(viewer(user, project) for viewer in project_viewers):
        return None
    return deny("You cannot see this Batch's progress log.")


def _may_view_discussion(user, obj):
    """Head (read only), the Batch's own Mentor and its students (Permission Matrix §16)."""
    project = _project(obj)
    if user.has_role(roles.HEAD) or is_own_mentor(user, project) or is_member(user, project):
        return None
    return deny("Only the Batch and its Mentor can see this discussion.")


def _participant(user, obj):
    project = _project(obj)
    if is_own_mentor(user, project) or is_member(user, project):
        return None
    return deny("Only the Batch and its Mentor can do this.")


def _comment_author(user, comment):
    return None if comment.author_id == user.pk else deny("You can change only your own comments.")


def _semester_open(user, obj):
    """Project records are read-only once their semester is completed (BR-06, decision D-07)."""
    project = _project(obj) if not hasattr(obj, "log_id") else obj.log.project
    semester = project.semester
    if semester.academic_year.status == "ARCHIVED":
        return deny("This academic year is archived and read-only.")
    if semester.status not in ("CONFIGURATION", "ACTIVE"):
        return deny(f"{semester.label} is completed; its project records are read-only.")
    return None


def _own_mentor(user, obj):
    return None if is_own_mentor(user, _project(obj)) else deny("Only the Batch's Mentor can do this.")


def _member(user, obj):
    return None if is_member(user, _project(obj)) else deny("Only members of this Batch can do this.")


def _not_completed(user, obj):
    project = _project(obj) if not hasattr(obj, "log_id") else obj.log.project
    return deny("This project is completed and locked.") if project.is_completed else None


def _semester_running(user, obj):
    project = _project(obj)
    semester = project.semester if project else obj.semester
    return None if semester.status == "ACTIVE" else deny(f"{semester.label} is not active.")


def _milestones_not_blocked(user, project):
    for blocker in milestone_blockers:
        reason = blocker(project)
        if reason:
            return deny(reason)
    return None


def _trl_not_blocked(user, project):
    for blocker in trl_blockers:
        reason = blocker(project)
        if reason:
            return deny(reason)
    return None


ALL = roles.ALL_ROLES
permissions.register("project.view", ALL, scope=[_may_view])
permissions.register(
    "project.define", [roles.ADMIN, roles.MENTOR], scope=[_own_mentor], state=[_not_completed, _semester_open]
)
permissions.register(
    "project.edit_profile",
    [roles.ADMIN, roles.MENTOR, roles.STUDENT],
    scope=[_participant],
    state=[_not_completed, _semester_open],
)
permissions.register("project.propose", [roles.STUDENT], scope=[_member], state=[_not_completed, _semester_open])
permissions.register(
    "project.review_proposal", [roles.ADMIN, roles.MENTOR], scope=[_own_mentor], state=[_not_completed, _semester_open]
)
permissions.register(
    "milestone.approve",
    [roles.ADMIN, roles.MENTOR],
    scope=[_own_mentor],
    state=[_not_completed, _semester_running, _milestones_not_blocked],
)
permissions.register("milestone.note", [roles.STUDENT], scope=[_member], state=[_not_completed, _semester_open])
permissions.register("milestone.extend", [roles.ADMIN, roles.HEAD], state=[_semester_running])
permissions.register(
    "trl.update",
    [roles.ADMIN, roles.MENTOR],
    scope=[_own_mentor],
    state=[_not_completed, _semester_running, _trl_not_blocked],
)

# Progress log and discussion (Permission Matrix §15–16, BR-106..BR-120).
permissions.register("progress.view", ALL, scope=[_may_view_progress])
permissions.register(
    "progress.create", [roles.ADMIN, roles.MENTOR], scope=[_own_mentor], state=[_not_completed, _semester_open]
)
permissions.register("progress.edit", [roles.ADMIN, roles.MENTOR], scope=[_own_mentor], state=[_semester_open])
permissions.register("progress.comment", [roles.MENTOR, roles.STUDENT], scope=[_participant], state=[_semester_open])
permissions.register(
    "progress.comment_edit", [roles.MENTOR, roles.STUDENT], scope=[_comment_author], state=[_semester_open]
)
permissions.register("discussion.view", ALL, scope=[_may_view_discussion])
permissions.register(
    "discussion.post", [roles.MENTOR, roles.STUDENT], scope=[_participant], state=[_not_completed, _semester_open]
)
