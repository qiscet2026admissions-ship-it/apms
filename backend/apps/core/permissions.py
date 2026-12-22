"""Central permission check (Role/Permission Matrix §38, §41, §44).

Every protected action is registered once with:

- roles  — who may attempt it;
- scope  — record-level checks, e.g. "is this Mentor assigned to the Batch?";
- state  — lifecycle and workflow checks, e.g. "is the evaluation still editable?".

`decide()` runs: signed in → active → role → scope → state. Unregistered
actions are denied. Admin is the Super User (BR-18): it skips role and scope
checks but is still subject to state checks, so normal screens follow the
same business rules; explicit overrides are separate, audited actions.

Checks return None to pass or a Decision from `deny(...)` to stop.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from . import roles


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""

    def __bool__(self):
        return self.allowed


ALLOW = Decision(True)


def deny(reason):
    return Decision(False, reason)


Check = Callable[[object, object], Decision | None]


class ActionNotAllowed(Exception):
    """Raised by `require()`; rendered as the 'not allowed' page."""

    def __init__(self, reason, *, recovery_url="", recovery_label=""):
        super().__init__(reason)
        self.reason = reason
        self.recovery_url = recovery_url
        self.recovery_label = recovery_label


@dataclass(frozen=True)
class Policy:
    action: str
    roles: frozenset
    scope: tuple = ()
    state: tuple = ()


_REGISTRY: dict[str, Policy] = {}


def register(action: str, roles_allowed: Iterable[str], *, scope: Iterable[Check] = (), state: Iterable[Check] = ()):
    unknown = set(roles_allowed) - set(roles.ALL_ROLES)
    if unknown:
        raise ValueError(f"Unknown role codes for {action}: {sorted(unknown)}")
    if action in _REGISTRY:
        raise ValueError(f"Action already registered: {action}")
    _REGISTRY[action] = Policy(action, frozenset(roles_allowed), tuple(scope), tuple(state))


def is_registered(action):
    return action in _REGISTRY


def decide(user, action, obj=None) -> Decision:
    if user is None or not user.is_authenticated:
        return deny("Please sign in to continue.")
    if not user.is_active:
        return deny("Your account is not active.")
    policy = _REGISTRY.get(action)
    if policy is None:
        return deny("This action is not available.")

    is_admin = user.has_role(roles.ADMIN)
    if not is_admin:
        if not (user.role_codes() & policy.roles):
            return deny("Your role does not allow this action.")
        for check in policy.scope:
            result = check(user, obj)
            if result is not None and not result.allowed:
                return result
    for check in policy.state:
        result = check(user, obj)
        if result is not None and not result.allowed:
            return result
    return ALLOW


def can(user, action, obj=None) -> bool:
    return decide(user, action, obj).allowed


def require(user, action, obj=None):
    decision = decide(user, action, obj)
    if not decision.allowed:
        raise ActionNotAllowed(decision.reason)


def state_in(*allowed, attr="status", message="This cannot be done in the current state."):
    """State check factory: pass when getattr(obj, attr) is one of `allowed`."""

    def check(user, obj):
        return None if getattr(obj, attr, None) in allowed else deny(message)

    return check
