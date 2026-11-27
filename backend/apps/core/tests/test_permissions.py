import pytest
from django.contrib.auth.models import AnonymousUser

from apps.core import permissions, roles
from apps.core.permissions import ActionNotAllowed, can, decide, deny, require, state_in


class Thing:
    def __init__(self, owner_id, status="OPEN"):
        self.owner_id = owner_id
        self.status = status


def owns(user, obj):
    return None if obj.owner_id == user.pk else deny("Not your thing.")


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    monkeypatch.setattr(permissions, "_REGISTRY", {})
    permissions.register(
        "thing.edit", [roles.MENTOR], scope=[owns], state=[state_in("OPEN", message="Thing is closed.")]
    )


def test_unregistered_action_is_denied(make_user):
    assert decide(make_user(roles=[roles.MENTOR]), "thing.delete").reason == "This action is not available."


def test_signed_out_and_inactive_users_are_denied(make_user):
    assert not can(AnonymousUser(), "thing.edit")
    inactive = make_user(roles=[roles.MENTOR], is_active=False)
    assert decide(inactive, "thing.edit", Thing(inactive.pk)).reason == "Your account is not active."


def test_checks_run_in_order_role_scope_state(make_user):
    mentor = make_user(roles=[roles.MENTOR])
    student = make_user(roles=[roles.STUDENT])
    assert decide(student, "thing.edit", Thing(student.pk)).reason == "Your role does not allow this action."
    assert decide(mentor, "thing.edit", Thing(owner_id=-1)).reason == "Not your thing."
    assert decide(mentor, "thing.edit", Thing(mentor.pk, "CLOSED")).reason == "Thing is closed."
    assert decide(mentor, "thing.edit", Thing(mentor.pk)).allowed


def test_admin_skips_role_and_scope_but_not_state(make_user):
    admin = make_user(roles=[roles.ADMIN])
    assert can(admin, "thing.edit", Thing(owner_id=-1))
    assert decide(admin, "thing.edit", Thing(owner_id=-1, status="CLOSED")).reason == "Thing is closed."


def test_register_rejects_duplicates_and_unknown_roles():
    with pytest.raises(ValueError):
        permissions.register("thing.edit", [roles.MENTOR])
    with pytest.raises(ValueError):
        permissions.register("thing.other", ["WIZARD"])


def test_require_raises_with_reason(make_user):
    with pytest.raises(ActionNotAllowed, match="Your role does not allow this action."):
        require(make_user(roles=[roles.STUDENT]), "thing.edit", Thing(0))
