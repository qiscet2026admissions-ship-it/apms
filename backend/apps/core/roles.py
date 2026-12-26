"""Role codes (Logical Schema §4) and the role the current request acts as."""

ADMIN = "ADMIN"
HEAD = "HEAD_PROJECTS"
HOD = "HOD"
MENTOR = "MENTOR"
REVIEWER = "REVIEWER"
STUDENT = "STUDENT"
PRINCIPAL = "PRINCIPAL"
CHAIRMAN = "CHAIRMAN"

ALL_ROLES = (ADMIN, HEAD, HOD, MENTOR, REVIEWER, STUDENT, PRINCIPAL, CHAIRMAN)
# The roles that take part in projects. The rest only look on: a rule for them names them.
NON_HOD_ROLES = (ADMIN, HEAD, MENTOR, REVIEWER, STUDENT)
LEADERS = (PRINCIPAL, CHAIRMAN)  # one holder each (accounts.leaders)
EXCEPT_LEADERS = tuple(code for code in ALL_ROLES if code not in LEADERS)
EXCEPT_CHAIRMAN = tuple(code for code in ALL_ROLES if code != CHAIRMAN)  # who has a few pages of their own
VIEWERS = frozenset({HOD, *LEADERS})  # see the projects of their branches, or of every branch, and change nothing

LABELS = {
    ADMIN: "Admin",
    HEAD: "Head of Projects",
    HOD: "Head of Department",
    MENTOR: "Mentor",
    REVIEWER: "Reviewer",
    STUDENT: "Student",
    PRINCIPAL: "Principal",
    CHAIRMAN: "Chairman",
}

# Each role's look (CSS class suffix, Tabler icon), so the current role is clear on every page.
LOOKS = {
    ADMIN: ("admin", "shield-lock"),
    HEAD: ("head", "briefcase"),
    HOD: ("hod", "building-arch"),
    MENTOR: ("mentor", "school"),
    REVIEWER: ("reviewer", "clipboard-check"),
    STUDENT: ("student", "backpack"),
    PRINCIPAL: ("principal", "building"),
    CHAIRMAN: ("chairman", "building-bank"),
}

# Updates never opens by itself for these roles: their dashboard leads with the same task list.
MANUAL_UPDATES = frozenset({ADMIN, HEAD, HOD, MENTOR})

# The Head's login never mentors, reviews or acts as HoD; a Head who also does that work uses a separate faculty login.
NOT_WITH_HEAD = frozenset({HOD, MENTOR, REVIEWER})
HEAD_CONFLICT = "The Head of Projects login cannot be a Mentor or Reviewer. Use a separate faculty login for that work."
HOD_CONFLICT = "A Head of Department login cannot hold any other role. Use a separate login for other duties."
# Logins that hold one role and nothing else.
DEDICATED = {
    HOD: HOD_CONFLICT,
    PRINCIPAL: "The Principal's login cannot hold any other role. Use a separate login for other duties.",
    CHAIRMAN: "The Chairman's login cannot hold any other role. Use a separate login for other duties.",
}


def head_conflict(codes):
    """True when a set of role codes puts Mentor, Reviewer or HoD on the Head's login."""
    return HEAD in codes and bool(NOT_WITH_HEAD & set(codes))


def dedicated_conflict(codes):
    """Reason a set of role codes puts another role on a login meant for one, or None."""
    codes = set(codes)
    return next((reason for code, reason in DEDICATED.items() if code in codes and len(codes) > 1), None)


def role_conflict(codes):
    """Reason a set of role codes breaks dedicated-login rules, or None."""
    return dedicated_conflict(codes) or (HEAD_CONFLICT if head_conflict(codes) else None)


# When a user holds several roles, the menu starts with the first one listed here.
PRIORITY = (ADMIN, HEAD, HOD, MENTOR, REVIEWER, STUDENT, PRINCIPAL, CHAIRMAN)


def is_viewer(user):
    return bool(user.role_codes() & VIEWERS)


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
