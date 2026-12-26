"""Five wrong passwords in a row stop the Principal's or the Chairman's login for 15 minutes (BR-344).

The tries are entries of the Audit log, so a restart does not forget them. They do not run out with time: a sign-in,
or a password reset by Admin, starts the count again.
"""

import datetime
import math

from django.utils import timezone

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.core import roles

from .models import User

TRIES = 5
WAIT = datetime.timedelta(minutes=15)
WRONG = "user.wrong_password"
STOPPED = "user.sign_in_stopped"
RESET = "user.password_reset"


def applies_to(login_id):
    return User.objects.filter(login_id=login_id, userrole__role__code__in=roles.LEADERS).exists()


def lock(login_id):
    """The user, locked until the transaction ends, so that tries at the same moment are counted one by one."""
    return User.objects.select_for_update().get(login_id=login_id)


def _last(user):
    """The latest stop or password reset."""
    return AuditLog.objects.filter(action_code__in=(STOPPED, RESET), entity_id=user.pk).order_by("-pk").first()


def stopped_until(user):
    last = _last(user)
    if last is None or last.action_code == RESET or timezone.now() >= last.created_at + WAIT:
        return None
    return last.created_at + WAIT


def minutes_left(user):
    until = stopped_until(user)
    return math.ceil((until - timezone.now()) / datetime.timedelta(minutes=1)) if until else 0


def count_wrong(user):
    """One more wrong password for this exact Login ID. The fifth since the count started stops the login."""
    if not user.role_codes() & set(roles.LEADERS) or stopped_until(user):
        return
    record(None, WRONG, user)
    last = _last(user)
    tries = AuditLog.objects.filter(action_code=WRONG, entity_id=user.pk, pk__gt=last.pk if last else 0)
    if user.last_login:
        tries = tries.filter(created_at__gt=user.last_login)
    if tries.count() >= TRIES:
        record(None, STOPPED, user)
