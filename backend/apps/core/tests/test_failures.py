"""What nobody reports: pages that failed for someone, and automatic jobs that stopped."""

import datetime

import pytest
from django.core.management import call_command
from django.db import OperationalError
from django.urls import include, path
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.core import failures, restore, roles, scheduler
from apps.core.permissions import ActionNotAllowed

ERRORS = {"key": KeyError("one"), "value": ValueError("private words"), "refused": ActionNotAllowed("Not yours.")}


def broken(request, kind):
    raise ERRORS[kind]


urlpatterns = [path("broken/<str:kind>/", broken), path("", include("config.urls"))]
pytestmark = [pytest.mark.urls(__name__), pytest.mark.django_db]


@pytest.fixture
def visitor(client, make_user):
    client.raise_request_exception = False
    client.user = make_user("EMP7", roles=[roles.MENTOR])
    client.force_login(client.user)
    return client


def entries():
    return AuditLog.objects.filter(action_code=failures.CODE)


def test_a_failed_page_is_recorded_with_the_person_and_the_place(visitor):
    assert visitor.get("/broken/value/?q=22CS041").status_code == 500
    entry = entries().get()
    assert entry.user == visitor.user and (entry.entity_type, entry.entity_id) == ("page", None)
    where = entry.new_value.pop("where")
    assert where.startswith("apps/core/tests/test_failures.py:")
    assert entry.new_value == {"page": "/broken/value/", "error": "ValueError"}  # no query, no message


def test_a_visitor_who_is_not_signed_in_counts_too(client):
    client.raise_request_exception = False
    client.get("/broken/key/")
    assert entries().get().user is None


def test_the_same_failure_is_recorded_once_an_hour(visitor):
    visitor.get("/broken/key/")
    visitor.get("/broken/key/")
    assert entries().count() == 1
    visitor.get("/broken/value/")
    assert entries().count() == 2
    entries().update(created_at=timezone.now() - datetime.timedelta(minutes=61))
    visitor.get("/broken/key/")
    assert entries().count() == 3


def test_a_refused_or_missing_page_is_not_a_failure(visitor):
    assert visitor.get("/broken/refused/").status_code == 403
    assert visitor.get("/nowhere/").status_code == 404
    assert not entries().exists()


def test_the_visitor_still_gets_the_error_page_when_recording_fails(visitor, monkeypatch, caplog):
    def no_database(*args, **kwargs):
        raise OperationalError("the connection is closed")

    monkeypatch.setattr(failures, "record", no_database)
    assert visitor.get("/broken/key/").status_code == 500
    assert "/broken/key/" in caplog.text and "the connection is closed" in caplog.text


def test_recent_failures_are_those_of_three_days(visitor):
    noon = timezone.make_aware(datetime.datetime(2026, 12, 23, 12))
    for day, hour in ((20, 23), (21, 0), (23, 11)):
        AuditLog.objects.create(
            action_code=failures.CODE,
            entity_type="page",
            created_at=timezone.make_aware(datetime.datetime(2026, 12, day, hour, 5)),
        )
    assert failures.first_day(noon) == datetime.date(2026, 12, 21)
    assert failures.recent(noon).count() == 2


def test_the_jobs_leave_the_time_of_their_last_run():
    assert scheduler.last_run() is None
    call_command("apms_tick")
    assert abs(timezone.now() - scheduler.last_run()) < datetime.timedelta(seconds=30)


def test_a_skipped_run_leaves_no_time(monkeypatch):
    monkeypatch.setattr(restore, "in_progress", lambda: True)
    call_command("apms_tick")
    assert scheduler.last_run() is None
