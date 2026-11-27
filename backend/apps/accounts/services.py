from django.contrib.auth.password_validation import validate_password
from django.db import transaction

from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require
from apps.notifications.services import notify

from .models import Role, User, UserRole


def reset_password(actor, user, new_password):
    """Admin sets a new default password; the user must change it at next sign-in (BR-27..BR-29)."""
    require(actor, "user.reset_password", user)
    validate_password(new_password, user)
    user.set_password(new_password)
    user.must_change_password = True
    user.save(update_fields=["password", "must_change_password", "updated_at"])
    record(actor, "user.password_reset", user)


def password_changed(user):
    """Called after a user sets their own password."""
    if user.must_change_password:
        user.must_change_password = False
        user.save(update_fields=["must_change_password", "updated_at"])


@transaction.atomic
def assign_head(actor, new_head):
    """Make `new_head` the only Head of Projects (BR-19, BR-20)."""
    require(actor, "user.assign_head", new_head)
    if roles.head_conflict(new_head.role_codes() | {roles.HEAD}):
        raise ActionNotAllowed(
            f"{new_head.full_name} is a Mentor or Reviewer. Make a separate login the Head of Projects, "
            "or remove those roles first."
        )
    head_role = Role.objects.select_for_update().get(code=roles.HEAD)  # serialises concurrent changes
    previous = list(User.objects.filter(userrole__role=head_role).exclude(pk=new_head.pk))
    if not previous and new_head.has_role(roles.HEAD):
        return
    UserRole.objects.filter(role=head_role).exclude(user=new_head).delete()
    UserRole.objects.get_or_create(user=new_head, role=head_role)
    new_head.__dict__.pop("_role_codes", None)
    record(
        actor,
        "user.head_assign",
        new_head,
        old={"head": [u.login_id for u in previous]},
        new={"head": new_head.login_id},
    )
    notify([new_head], "account.head_assigned", "You are now Head of Projects")
    if previous:
        notify(previous, "account.head_replaced", f"{new_head.full_name} is now Head of Projects")
