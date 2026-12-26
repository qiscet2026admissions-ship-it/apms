"""The Principal's and the Chairman's logins: one holder each, given only by Admin (BR-343)."""

from django.db import transaction

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import require

from .models import Role, User, UserRole


def holder(role):
    """The person who holds the role now, or None."""
    return User.objects.filter(userrole__role__code=role).first()


def lock(role):
    """The role's row, locked until the transaction ends, so that two Admins at once come one after the other."""
    if role not in roles.LEADERS:
        raise ValueError(f"{role} is not given here")
    return Role.objects.select_for_update().get(code=role)


def _switch_off(user, role):
    UserRole.objects.filter(user=user, role=role).delete()
    user.is_active = False  # the next request of an open session is signed out
    user.save(update_fields=["is_active", "updated_at"])


@transaction.atomic
def give(actor, role, *, full_name, login_id, phone, password):
    """Give the role a new login. The present holder's login is switched off in the same step."""
    require(actor, "leader.manage")
    row = lock(role)
    before = holder(role)
    if before is not None:
        _switch_off(before, row)
    user = User.objects.create_user(login_id, full_name, password, phone=phone, must_change_password=True)
    user.grant_role(role)
    if role == roles.CHAIRMAN:
        _hand_over_shortlists(user)
    record(
        actor,
        "leader.give",
        user,
        old={"holder": before.login_id if before else None},
        new={"role": role, "holder": user.login_id},
    )
    return user


def _hand_over_shortlists(chairman):
    """What the Head shared with earlier Chairmen is shown to the new one: it is chosen for the office."""
    from apps.saved.models import ShortlistPerson

    earlier = AuditLog.objects.filter(action_code="leader.give", new_value__role=roles.CHAIRMAN)
    ShortlistPerson.objects.filter(user__in=earlier.values("entity_id")).update(user=chairman)


@transaction.atomic
def end(actor, role):
    """Switch the holder's login off before the next person is known. Returns who held the role, or None."""
    require(actor, "leader.manage")
    row = lock(role)
    before = holder(role)
    if before is not None:
        _switch_off(before, row)
        record(actor, "leader.end", before, old={"role": role, "holder": before.login_id})
    return before
