"""Admin reminds Mentors of every decision that waits for them, in one notice each and under the 24-hour rule."""
# ruff: noqa: F811 (fixtures shared through admin_fixtures.py)

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.batches.models import Batch, MentorAssignment
from apps.core import roles
from apps.dashboard import overview, remind, stuck
from apps.dashboard.services import active_semester
from apps.dashboard.tests.admin_fixtures import (  # noqa: F401
    admin,
    backup,
    full,
    make_batch,
    send_title,
    signed_in,
)
from apps.notifications import reminders
from apps.notifications.models import Notification, ReminderHistory

URL = "/dashboard/remind-mentors/"


def _waiting(**scope):
    semester = active_semester()
    return remind.waiting_on_mentors(overview.batch_states(semester), stuck.titles_waiting(semester), **scope)


def _notices(user):
    return list(Notification.objects.filter(user=user, notification_type="reminder.mentor").order_by("pk"))


@pytest.fixture
def as_admin(client, admin):
    client.force_login(admin)
    return client


@pytest.fixture
def three(section):
    """Kumar holds Batches 1 and 3, Menon Batch 2; the check of Milestone 1 waits in all of them."""
    for mentor, number, rolls in (
        ("kumar", 1, ("22CS001", "22CS002")),
        ("menon", 2, ("22CS003", "22CS004")),
        ("kumar", 3, ("22CS005", "22CS006")),
    ):
        make_batch(section, mentor, number, *rolls)
    signed_in(section["kumar"], section["menon"])
    return section


def test_one_notice_with_a_line_for_each_kind_of_work(as_admin, admin, three):
    send_title(Batch.objects.get(number=3))
    response = as_admin.post(URL, {"next": "/"}, follow=True)
    assert response.redirect_chain == [("/", 302)]
    assert "2 Mentors reminded." in response.content.decode()
    (kumar,), (menon,) = _notices(three["kumar"]), _notices(three["menon"])
    place = str(three["offering"])
    assert kumar.title == "Reminder: Batches are waiting for your decision"
    assert kumar.message.splitlines() == [
        f"Check M1 Problem Selection: 2 Batches of {place}",
        f"Review the project title: Batch 3 of {place}",
    ]
    assert kumar.link == "/#my-batches"
    assert menon.message == f"Check M1 Problem Selection: Batch 2 of {place}"
    assert menon.link == reverse("projects:detail", args=[Batch.objects.get(number=2).project.pk]) + "?tab=milestones"
    entry = AuditLog.objects.get(action_code="mentor.remind")
    assert entry.user == admin and entry.new_value == {"mentors": 2}


def test_not_again_within_24_hours(as_admin, three):
    as_admin.post(URL)
    response = as_admin.post(URL, follow=True)
    assert "Nobody was reminded" in response.content.decode()
    assert len(_notices(three["kumar"])) == 1
    send_title(Batch.objects.get(number=1))  # new work is told at once, the old work is not repeated
    as_admin.post(URL)
    assert _notices(three["kumar"])[1].message == f"Review the project title: Batch 1 of {three['offering']}"
    assert len(_notices(three["menon"])) == 1
    ReminderHistory.objects.update(last_sent_at=timezone.now() - datetime.timedelta(hours=24))
    as_admin.post(URL)
    assert (len(_notices(three["kumar"])), len(_notices(three["menon"]))) == (3, 2)


def test_the_heads_reminder_and_this_one_share_the_limit(as_admin, head, three):
    kumar = three["kumar"]
    plan = remind.head_plan(active_semester(), [kumar.faculty.pk])
    first = remind.send(plan[:1], [plan[0].token], "reminder.mentor")
    assert len(first[0]) == 1
    as_admin.post(URL)
    assert len(_notices(kumar)) == 2
    plan = remind.mark_duplicates(remind.head_plan(active_semester(), [kumar.faculty.pk, three["menon"].faculty.pk]))
    assert len(plan) == 3 and all(p.duplicate for p in plan)


def test_one_mentor_only(as_admin, three):
    menon = three["menon"]
    assert "1 Mentor reminded." in as_admin.post(URL, {"mentor": menon.faculty.pk}, follow=True).content.decode()
    assert _notices(three["kumar"]) == [] and len(_notices(menon)) == 1


@pytest.mark.parametrize("gone", ["assignment", "account", "status"])
def test_a_mentor_who_left_is_not_told(three, gone):
    kumar = three["kumar"]
    if gone == "assignment":
        MentorAssignment.objects.filter(faculty=kumar.faculty).update(active=False)
    elif gone == "account":
        type(kumar).objects.filter(pk=kumar.pk).update(is_active=False)
    else:
        type(kumar.faculty).objects.filter(pk=kumar.faculty.pk).update(status="INACTIVE")
    assert set(_waiting()) == {three["menon"]}


def test_a_mentor_who_has_never_signed_in_does_not_count_as_reminded(as_admin, three):
    """A reminder shows inside APMS only, so they would not see it. The page gives their phone number instead."""
    kumar = three["kumar"]
    User.objects.filter(pk=kumar.pk).update(last_login=None)
    assert "1 Mentor reminded." in as_admin.post(URL, follow=True).content.decode()
    page = as_admin.post(URL, {"mentor": kumar.faculty.pk}, follow=True).content.decode()
    assert "Nobody was reminded" in page and "never signed in" in page
    assert _notices(kumar) == [] and len(_notices(three["menon"])) == 1


@pytest.mark.parametrize("role", [roles.HEAD, roles.HOD, roles.MENTOR, roles.REVIEWER, roles.STUDENT])
def test_only_admin_may(client, make_user, three, role):
    client.force_login(make_user("WHO1", roles=[role]))
    assert client.post(URL).status_code == 404
    assert Notification.objects.filter(notification_type="reminder.mentor").count() == 0


def test_it_is_never_sent_by_opening_an_address(as_admin, three):
    assert as_admin.get(URL).status_code == 405


def test_it_goes_with_the_other_targeted_reminders(as_admin, three, settings):
    settings.APMS_TARGETED_REMINDERS = False
    assert as_admin.post(URL).status_code == 404


def test_more_batches_cost_no_more_queries(section):
    def cost():
        with CaptureQueriesContext(connection) as queries:
            assert reminders.deliver_bundles(_waiting(), "reminder.mentor", "Again", now=timezone.now() + later)
        return len(queries)

    signed_in(section["kumar"])
    make_batch(section, "kumar", 1, "22CS001", "22CS002")
    later = datetime.timedelta(0)
    cost()  # each run below reminds of work already in the history and of one new Batch
    make_batch(section, "kumar", 2, "22CS003", "22CS004")
    later = datetime.timedelta(days=2)
    two = cost()
    make_batch(section, "kumar", 3, "22CS005", "22CS006")
    later = datetime.timedelta(days=4)
    assert cost() == two


def test_a_bundle_follows_the_rule_of_single_reminders(three):
    kumar, menon, now = three["kumar"], three["menon"], timezone.now()
    assert reminders.deliver(kumar, "decision:1", "t", "First", now=now)
    tasks = {"decision:1": ("One", "/one/"), "decision:2": ("Two", "/two/"), "decision:3": ("Two", "/three/")}
    told = reminders.deliver_bundles(
        {kumar: tasks, menon: {"decision:1": ("One", "/one/")}}, "t", "All", "/all/", now=now
    )
    assert told == {kumar.pk: {"decision:2", "decision:3"}, menon.pk: {"decision:1"}}
    notice = Notification.objects.filter(user=kumar).latest("pk")
    assert (notice.message, notice.link) == ("Two", "/all/")
    assert Notification.objects.get(user=menon, notification_type="t").link == "/one/"  # one task: straight to it
    history = ReminderHistory.objects.get(recipient=kumar, task_key="decision:2")
    assert (history.sends, history.last_source, history.last_sent_at) == (1, "manual", now)
    assert reminders.deliver_bundles({kumar: tasks}, "t", "All", now=now) == {}
    assert not reminders.deliver(kumar, "decision:2", "t", "Again", now=now)


def test_the_row_offers_it_and_then_says_when(admin, three):
    from apps.batches import workspace

    def row():
        semester, now = active_semester(), timezone.now()
        states = overview.batch_states(semester, now)
        owed = stuck.on_mentors(semester, states, now)
        found = stuck.rows(semester, states, workspace.offerings_for(admin)[0], owed, now)
        return next(r for r in found if r["key"] == "decisions")["remind"]

    assert row() == {"url": URL, "action": "", "due": 2}
    reminders.deliver_bundles(_waiting(faculty=three["kumar"].faculty.pk), "reminder.mentor", "One")
    assert row()["due"] == 1
    reminders.deliver_bundles(_waiting(), "reminder.mentor", "All")
    assert row() == {"url": URL, "action": "", "told": 2, "when": f"today at {timezone.localtime():%H:%M}"}
