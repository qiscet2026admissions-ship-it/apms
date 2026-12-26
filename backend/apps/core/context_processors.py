from django.conf import settings

from . import roles
from .navigation import behind_more, menu_areas, menu_for
from .permissions import can


def layout(request):
    """Values every page layout needs: system name, role, menu and academic context."""
    role = roles.current_role(request)
    user = getattr(request, "user", None)
    held = roles.held_roles(user) if user is not None and user.is_authenticated else []
    menu = menu_areas(menu_for(role, request.path, user)) if role else []
    return {
        "system_name": settings.APMS_SYSTEM_NAME,
        "college_name": settings.APMS_COLLEGE_NAME,
        "college_short": settings.APMS_COLLEGE_SHORT,
        "college_place": settings.APMS_COLLEGE_PLACE,
        "feedback_enabled": settings.APMS_FEEDBACK_ENABLED,
        "current_role": role,
        "current_role_label": roles.LABELS.get(role, ""),
        "role_theme": roles.LOOKS.get(role, ("", ""))[0],
        "role_icon": roles.LOOKS.get(role, ("", ""))[1],
        "switchable_roles": [(code, roles.LABELS[code]) for code in held] if len(held) > 1 else [],
        "updates_available": bool(role and not user.must_change_password and can(user, "updates.view")),
        # Updates opens only on request for roles whose dashboard starts with the same task list.
        "updates_auto": bool(
            role and role not in roles.MANUAL_UPDATES and role not in request.session.get("startup_updates_seen", [])
        ),
        "menu": menu,
        "menu_more": behind_more(menu),
    }
