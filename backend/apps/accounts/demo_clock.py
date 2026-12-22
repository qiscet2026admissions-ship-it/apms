"""A stand-in clock for building demo data, so a semester's history carries the dates it would really have.

Inside ``at(moment)`` every ``timezone.now()`` returns ``moment``: the services' own checks (on time, session
started, waited three days) and every model default or ``auto_now`` stamp see the same instant. Development only.
"""

import contextlib
import datetime

from django.apps import apps
from django.utils import timezone

_REAL_NOW = timezone.now


SEMESTER_START = -72  # days before the real today; milestones fall every two weeks after it
MILESTONE_GAP = 14


def anchor():
    """The real date today, even inside ``at()``: every demo date counts from it."""
    return timezone.localtime(_REAL_NOW()).date()


def day(offset):
    """The date ``offset`` days from the real today."""
    return anchor() + datetime.timedelta(days=offset)


def semester_start():
    return day(SEMESTER_START)


def milestone_due(sequence_no):
    return semester_start() + datetime.timedelta(days=MILESTONE_GAP * sequence_no)


def academic_start_year():
    start = semester_start()
    return start.year if start.month >= 6 else start.year - 1


def moment(date, hour=10, minute=0):
    """An aware local instant on ``date``."""
    return timezone.make_aware(datetime.datetime.combine(date, datetime.time(hour, minute)))


def _now_defaults():
    return [
        field
        for model in apps.get_models()
        for field in model._meta.concrete_fields
        if getattr(field, "default", None) is _REAL_NOW
    ]


@contextlib.contextmanager
def at(when):
    """Run the block as if it were ``when`` (an aware datetime, or a date for 10:00 that day)."""
    if isinstance(when, datetime.date) and not isinstance(when, datetime.datetime):
        when = moment(when)

    def fake():
        return when

    fields = _now_defaults()
    timezone.now = fake
    for field in fields:
        _set_default(field, fake)
    try:
        yield when
    finally:
        timezone.now = _REAL_NOW
        for field in fields:
            _set_default(field, _REAL_NOW)


def _set_default(field, value):
    field.default = value
    field.__dict__.pop("_get_default", None)  # Django caches the default callable on first use
