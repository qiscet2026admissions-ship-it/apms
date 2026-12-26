"""Refused sign-ins, kept in the Audit log so that Admin can help people who never report them.

One entry per person and day until they get in. What was typed is never kept, and a Login ID that
matches no active account leaves no trace.
"""

import datetime

from django.db.models import F, OuterRef, Subquery
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.audit.services import record

from . import sign_in_limit
from .models import User

CODE = "user.sign_in_refused"
DAYS = 7


def note(sender, credentials, **kwargs):
    """Receiver of user_login_failed."""
    typed = (credentials.get("username") or "").strip()
    user = User.objects.filter(login_id__iexact=typed, is_active=True).first()
    if user is None:
        return
    if typed == user.login_id:
        sign_in_limit.count_wrong(user)
    since = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    if user.last_login:
        since = max(since, user.last_login)
    if AuditLog.objects.filter(action_code=CODE, entity_id=user.pk, created_at__gte=since).exists():
        return
    reason = "wrong password" if typed == user.login_id else "capitals in the Login ID do not match"
    record(None, CODE, user, new={"reason": reason})


def locked_out(now=None):
    """Active accounts refused in the last 7 days and not signed in since: `refused_at`, `refusal`; latest first."""
    refused = AuditLog.objects.filter(
        action_code=CODE, created_at__gte=(now or timezone.now()) - datetime.timedelta(days=DAYS)
    )
    latest = refused.filter(entity_id=OuterRef("pk")).order_by("-created_at", "-pk")
    return (
        User.objects.filter(is_active=True, pk__in=refused.values("entity_id"))
        .annotate(
            refused_at=Subquery(latest.values("created_at")[:1]), refusal=Subquery(latest.values("new_value")[:1])
        )
        .exclude(last_login__gte=F("refused_at"))
        .order_by("-refused_at", "pk")
    )
