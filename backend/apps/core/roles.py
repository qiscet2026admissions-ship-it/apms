"""Role codes (Logical Schema §4) and the role the current request acts as."""

ADMIN = "ADMIN"
HEAD = "HEAD_PROJECTS"
MENTOR = "MENTOR"
REVIEWER = "REVIEWER"
STUDENT = "STUDENT"

ALL_ROLES = (ADMIN, HEAD, MENTOR, REVIEWER, STUDENT)

LABELS = {
    ADMIN: "Admin",
    HEAD: "Head of Projects",
    MENTOR: "Mentor",
    REVIEWER: "Reviewer",
    STUDENT: "Student",
}

# Each role's look (CSS class suffix, Tabler icon), so the current role is clear on every page.
LOOKS = {
    ADMIN: ("admin", "shield-lock"),
    HEAD: ("head", "briefcase"),
    MENTOR: ("mentor", "school"),
    REVIEWER: ("reviewer", "clipboard-check"),
    STUDENT: ("student", "backpack"),
}

# Updates never opens by itself for these roles: their dashboard leads with the same task list.
MANUAL_UPDATES = frozenset({HEAD, MENTOR})

# The Head's login never mentors or reviews; a Head who also does that work uses a separate faculty login.
NOT_WITH_HEAD = frozenset({MENTOR, REVIEWER})
HEAD_CONFLICT = "The Head of Projects login cannot be a Mentor or Reviewer. Use a separate faculty login for that work."


def head_conflict(codes):
    """True when a set of role codes puts Mentor or Reviewer on the Head's login."""
    return HEAD in codes and bool(NOT_WITH_HEAD & set(codes))


# When a user holds several roles, the menu starts with the first one listed here.
PRIORITY = (ADMIN, HEAD, MENTOR, REVIEWER, STUDENT)


def held_roles(user):
    """Role codes the user holds, in PRIORITY order."""
    held = user.role_codes()
    return [code for code in PRIORITY if code in held]


def current_role(request):
    """Role whose menu and dashboard the signed-in user is using, or None.

    Users with several roles pick one with the role switcher; the choice is kept
    in the session. Permission checks always consider every role the user holds.
    """
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return None
    held = held_roles(user)
    chosen = request.session.get("active_role")
    if chosen in held:
        return chosen
    return held[0] if held else None
