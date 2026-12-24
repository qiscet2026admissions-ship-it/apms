"""Pages that failed with an error, kept in the Audit log so that Admin learns of them without a report."""

import datetime
import logging
import sys
import traceback
from pathlib import Path

from django.conf import settings
from django.db import Error, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.audit.services import record

CODE = "page.failed"
DAYS = 3
AGAIN_AFTER = datetime.timedelta(hours=1)

logger = logging.getLogger(__name__)


def _where(error):
    """The last line of APMS's own code that the error passed through."""
    apps = Path(settings.BASE_DIR) / "apps"
    own = [
        (frame.f_code.co_filename, line)
        for frame, line in traceback.walk_tb(error.__traceback__)
        if Path(frame.f_code.co_filename).is_relative_to(apps)
    ]
    return f"{Path(own[-1][0]).relative_to(settings.BASE_DIR).as_posix()}:{own[-1][1]}" if own else ""


def note(sender, request, **kwargs):
    """Receiver of got_request_exception. The error's message is left out: it can hold someone's details."""
    error = sys.exc_info()[1]
    failure = {"page": request.path, "error": type(error).__name__, "where": _where(error)}
    try:
        with transaction.atomic():
            seen = AuditLog.objects.filter(
                action_code=CODE, created_at__gte=timezone.now() - AGAIN_AFTER, new_value=failure
            )
            if not seen.exists():
                record(getattr(request, "user", None), CODE, ("page", None), new=failure)
    except Error:  # the page may have failed because of the database; the visitor still gets the error page
        logger.exception("The failure of %s could not be recorded", request.path)


def first_day(now=None):
    return timezone.localdate(now) - datetime.timedelta(days=DAYS - 1)


def recent(now=None):
    start = timezone.make_aware(datetime.datetime.combine(first_day(now), datetime.time.min))
    return AuditLog.objects.filter(action_code=CODE, created_at__gte=start)
