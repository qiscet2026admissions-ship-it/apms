from apps.audit.models import AuditLog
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
    if hasattr(obj, "log_id"):
        return obj.log.project
    return getattr(obj, "project", None) if not hasattr(obj, "batch_id") else obj


def is_assigned_mentor(user, project):
    a = project.batch.mentor_assignment
    return a.faculty.user_id == user.pk


def is_own_mentor(user, project):
    return project.batch.mentor_assignment.active and is_assigned_mentor(user, project)


def historical_access(user, obj):
    project = _project(obj)
    if not project.semester.is_closed or user.role_codes() & {roles.ADMIN, roles.HEAD}:
        return None
    if user.has_role(roles.MENTOR) and is_assigned_mentor(user, project):
        return None
    return deny("Closed semester records are available to the Batch's Mentor, Head and Admin.")


def is_section_mentor(user, project):
    return project.batch.offering.mentor_assignments.filter(active=True, faculty__user=user).exists()


def is_member(user, project):
    return BatchMember.objects.filter(batch=project.batch, enrollment__student__user=user).exists()


def _may_view(user, obj):
    project = _project(obj)
    if project.semester.is_closed:
        return historical_access(user, project)
    if user.has_role(roles.HEAD) or is_section_mentor(user, project) or is_member(user, project):
        return None
    if any(viewer(user, project) for viewer in project_viewers):
        return None
    return deny("You cannot open this project.")


def _may_view_progress(user, obj):
    """Head, the Batch's own Mentor, its students and assigned Reviewers (Permission Matrix §15)."""
    project = _project(obj)
    if project.semester.is_closed:
        return historical_access(user, project)
    if user.has_role(roles.HEAD) or is_own_mentor(user, project) or is_member(user, project):
        return None
    if any(viewer(user, project) for viewer in project_viewers):
        return None
    return deny("You cannot see this Batch's progress log.")


def _may_view_discussion(user, obj):
    """Head (read only), the Batch's own Mentor and its students (Permission Matrix §16)."""
    project = _project(obj)
    if project.semester.is_closed:
        return historical_access(user, project)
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


def _entry_mentor(user, obj):
    if hasattr(obj, "mentor_id") and obj.mentor.user_id != user.pk:
        return deny("Add corrections to a previous Mentor’s advice in the next Project Hour.")
    return None


def _entry_visible(user, obj):
    entry = getattr(obj, "log", obj)
    if getattr(entry, "withdrawn_at", None) is not None:
        return deny("This Project Hour has been withdrawn.")
    return None


def _year_open(user, obj):
    year = _project(obj).semester.academic_year
    # Unarchiving restores access to the records, including when their original archive timestamp is reset.
    if (
        year.status == "ARCHIVED"
        or AuditLog.objects.filter(
            entity_type=year._meta.label_lower, entity_id=year.pk, action_code="academic_year.archive"
        ).exists()
    ):
        return deny("This academic year is archived and read-only.")
    return None


def _semester_open(user, obj):
    """Project records are read-only once their semester is completed (BR-06, decision D-07)."""
    project = _project(obj)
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


def project_open(user, obj):
    project = _project(obj)
    return deny(f"This project is {project.get_status_display().lower()} and locked.") if project.is_closed else None


def _extension_project_open(user, obj):
    return project_open(user, obj) if _project(obj) else None


def _semester_running(user, obj):
    project = _project(obj)
    semester = project.semester if project else obj.semester
    if semester.status != "ACTIVE" or semester.academic_year.status != "ACTIVE":
        return deny(f"{semester.label} is not active.")
    return None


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
    "project.define", [roles.ADMIN, roles.MENTOR], scope=[_own_mentor], state=[project_open, _semester_open]
)
permissions.register(
    "project.edit_profile",
    [roles.ADMIN, roles.MENTOR, roles.STUDENT],
    scope=[_participant],
    state=[project_open, _semester_open],
)
permissions.register("project.propose", [roles.STUDENT], scope=[_member], state=[project_open, _semester_open])
permissions.register(
    "project.review_proposal", [roles.ADMIN, roles.MENTOR], scope=[_own_mentor], state=[project_open, _semester_open]
)
permissions.register(
    "milestone.approve",
    [roles.ADMIN, roles.MENTOR],
    scope=[_own_mentor],
    state=[project_open, _semester_running, _milestones_not_blocked],
)
permissions.register("milestone.note", [roles.STUDENT], scope=[_member], state=[project_open, _semester_open])
permissions.register("milestone.extend", [roles.ADMIN, roles.HEAD], state=[_semester_running, _extension_project_open])
permissions.register(
    "trl.update",
    [roles.ADMIN, roles.MENTOR],
    scope=[_own_mentor],
    state=[project_open, _semester_running, _trl_not_blocked],
)

# Progress log and discussion (Permission Matrix §15–16, BR-106..BR-120).
permissions.register("progress.view", ALL, scope=[_may_view_progress])
permissions.register(
    "progress.create", [roles.ADMIN, roles.MENTOR], scope=[_own_mentor], state=[project_open, _semester_open]
)
permissions.register(
    "progress.edit",
    [roles.ADMIN, roles.MENTOR],
    scope=[_own_mentor, _entry_mentor],
    state=[_semester_open, project_open, _entry_visible],
)
permissions.register(
    "progress.correct_attendance", [roles.ADMIN], state=[_year_open, _semester_open, project_open, _entry_visible]
)
permissions.register(
    "progress.withdraw", [roles.ADMIN], state=[_year_open, _semester_open, project_open, _entry_visible]
)
permissions.register(
    "progress.comment",
    [roles.MENTOR, roles.STUDENT],
    scope=[_participant],
    state=[_semester_open, project_open, _entry_visible],
)
permissions.register(
    "progress.comment_edit",
    [roles.MENTOR, roles.STUDENT],
    scope=[_comment_author],
    state=[_semester_open, project_open, _entry_visible],
)
permissions.register("discussion.view", ALL, scope=[_may_view_discussion])
permissions.register(
    "discussion.post", [roles.MENTOR, roles.STUDENT], scope=[_participant], state=[project_open, _semester_open]
)
