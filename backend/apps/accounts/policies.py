from apps.core import permissions, roles
from apps.core.permissions import deny


def _active_faculty(user, target):
    """The Head of Projects must be an Active faculty member (BR-19, BR-42)."""
    faculty = getattr(target, "faculty", None) if hasattr(target, "faculty") else None
    if faculty is None:
        return deny("Only a faculty member can be made Head of Projects.")
    if faculty.status != "ACTIVE" or not target.is_active:
        return deny("Only an active faculty member can be made Head of Projects.")
    return None


permissions.register("user.list", [roles.ADMIN, roles.HEAD])
permissions.register("user.reset_password", [roles.ADMIN])
permissions.register("user.assign_head", [roles.ADMIN], state=[_active_faculty])  # BR-19, BR-20
