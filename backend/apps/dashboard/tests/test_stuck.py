"""What APMS finds stuck by itself: one row per problem, each counting what the page behind it lists."""
# ruff: noqa: F811 (fixtures shared through admin_fixtures.py)

import datetime
import os
import re
from collections import namedtuple

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Faculty
from apps.accounts import refusals
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.batches import services, workspace
from apps.batches.models import Batch
from apps.core import failures, scheduler
from apps.dashboard import overview, stuck, viz
from apps.dashboard.services import active_semester
from apps.dashboard.tests.admin_fixtures import (  # noqa: F401
    admin,
    backup,
    deadline,
    full,
    make_batch,
    send_title,
    signed_in,
)
from apps.projects.models import MilestoneProgress, Project
from apps.projects.tests.test_deliverable_review_fixes import _progress, _requirement


@pytest.fixture(autouse=True)
def jobs_ran(admin):
    """jobs_ran(hours) says when the automatic jobs last ran; just now until called."""
    marker = scheduler._marker()

    def _set(**ago):
        marker.touch()
        moment = (timezone.now() - datetime.timedelta(**ago)).timestamp()
        os.utime(marker, (moment, moment))

    _set()
    return _set


def _rows(admin, now=None):
    now, semester = now or timezone.now(), active_semester()
    states = overview.batch_states(semester, now) if semester else []
    owed = stuck.on_mentors(semester, states, now)
    return {row["key"]: row for row in stuck.rows(semester, states, workspace.offerings_for(admin)[0], owed, now)}


def _open(client, admin, row):
    client.force_login(admin)
    response = client.get(row["link"])
    assert response.status_code == 200
    return response.context


def _day(**ago):
    return viz.day(timezone.now() - datetime.timedelta(**ago))


def _refuse(user, reason="wrong password"):
    AuditLog.objects.create(
        action_code=refusals.CODE, entity_type="accounts.user", entity_id=user.pk, new_value={"reason": reason}
    )


def test_nothing_is_stuck(admin, head, semester):
    signed_in(head)
    assert _rows(admin) == {}


def test_people_who_could_not_sign_in(client, admin, section):
    first, second = (s.user for s in section["students"][:2])
    _refuse(first)
    row = _rows(admin)["refused"]
    assert (row["n"], row["tone"], row["text"]) == (1, "bad", "person who could not sign in")
    assert row["detail"] == "wrong password"
    _refuse(second, "capitals in the Login ID do not match")
    row = _rows(admin)["refused"]
    assert (row["n"], row["text"]) == (2, "people who could not sign in")
    assert row["detail"] == "capitals in the Login ID do not match (1), wrong password (1)"
    assert {u.pk for u in _open(client, admin, row)["page"]} == {first.pk, second.pk}
    signed_in(first, second)
    assert "refused" not in _rows(admin)


def test_faculty_who_never_signed_in_and_the_batches_they_hold(client, admin, head, full):
    row = _rows(admin)["never"]
    assert (row["n"], row["tone"], row["text"]) == (3, "bad", "faculty who have never signed in")
    assert row["detail"] == "2 Batches are theirs" and row["action"] == "Phone list"
    assert {f.employee_id for f in _open(client, admin, row)["page"]} == {"EMP1021", "EMP1088", "EMP1090"}
    signed_in(full["menon"])
    assert _rows(admin)["never"]["detail"] == "1 Batch is theirs"
    Project.objects.filter(batch__number=1).update(status="COMPLETED")
    assert [_rows(admin)["never"][k] for k in ("n", "tone", "detail")] == [2, "wait", ""]
    Faculty.objects.filter(employee_id="EMP1088").update(status="INACTIVE")
    assert _rows(admin)["never"]["text"] == "faculty member who has never signed in"
    signed_in(head)
    assert "never" not in _rows(admin)


def test_batches_that_cannot_send_a_title(client, admin, full):
    row = _rows(admin)["leader"]
    assert (row["n"], row["tone"], row["text"]) == (2, "bad", "Batches that cannot send a project title")
    assert row["detail"] == "2 Leaders never signed in"
    signed_in(full["students"][1].user)
    row = _rows(admin)["leader"]
    assert row["detail"] == "2 Leaders never signed in · in 1 another member has"
    assert _open(client, admin, row)["count"] == 2
    signed_in(full["students"][0].user, full["students"][3].user)
    assert "leader" not in _rows(admin)


def test_batches_waiting_for_their_mentor(client, admin, full):
    first, second = Batch.objects.order_by("number")
    deadline(first, days=6)
    deadline(second, days=2)
    row = _rows(admin)["decisions"]
    assert (row["n"], row["tone"], row["text"]) == (2, "wait", "Batches waiting for their Mentor's decision")
    assert row["detail"] == f"M1 Problem Selection · the oldest since {_day(days=6)}"
    assert _open(client, admin, row)["count"] == 2
    deadline(first, days=7)
    assert _rows(admin)["decisions"]["tone"] == "bad"
    Project.objects.filter(batch=first).update(status="COMPLETED")
    row = _rows(admin)["decisions"]
    assert (row["n"], row["text"]) == (1, "Batch waiting for its Mentor's decision")
    assert row["detail"] == f"M1 Problem Selection · since {_day(days=2)}"


def test_project_titles_waiting(client, admin, full):
    batch = Batch.objects.get(number=1)
    sent = send_title(batch)
    row = _rows(admin)["title"]
    assert (row["n"], row["tone"], row["text"]) == (1, "wait", "project title waiting for a Mentor")
    assert row["detail"] == "since today" and _open(client, admin, row)["count"] == 1
    sent.submitted_at = timezone.now() - datetime.timedelta(days=7)
    sent.save()
    assert _rows(admin)["title"]["tone"] == "bad"


def test_batches_that_sent_nothing_by_the_deadline(client, admin, full):
    first, second = Batch.objects.order_by("number")
    _requirement(deadline(first, days=1).definition)
    deadline(second, days=1)
    row = _rows(admin)["overdue"]
    assert (row["n"], row["tone"], row["text"]) == (2, "wait", "Batches that sent nothing by the deadline")
    assert row["detail"] == "M1 Problem Selection" and _open(client, admin, row)["count"] == 2
    MilestoneProgress.objects.filter(pk=_progress(second).pk).update(status="APPROVED")
    _requirement(deadline(second, milestone=2, days=1).definition)
    assert _rows(admin)["overdue"]["detail"] == "M1 Problem Selection (1), M2 System Design (1)"


def test_sections_whose_mentors_have_not_finalised(client, admin, full):
    row = _rows(admin)["formation"]
    assert (row["n"], row["tone"], row["text"]) == (1, "wait", "Section whose Mentors have not finalised its Batches")
    assert row["remind"]["due"] == 2
    assert _open(client, admin, row)["section_page"].paginator.count == 1
    services.confirm_formation(full["kumar"], full["offering"])
    assert _rows(admin)["formation"]["remind"]["due"] == 1
    services.confirm_formation(full["menon"], full["offering"])
    assert "formation" not in _rows(admin)


def test_students_left_out_of_a_finalised_section(client, admin, full, make_student):
    for mentor in ("kumar", "menon"):
        services.confirm_formation(full[mentor], full["offering"])
    assert "left" not in _rows(admin)
    late = make_student("22CS050")
    row = _rows(admin)["left"]
    assert (row["n"], row["tone"], row["text"]) == (1, "bad", "student in no Batch of a finalised Section")
    assert list(_open(client, admin, row)["page"]) == [late]


def test_pages_that_failed(client, admin):
    failures.record(None, failures.CODE, ("page", None), new={"page": "/reviews/3/", "error": "KeyError", "where": ""})
    row = _rows(admin)["failed"]
    assert (row["n"], row["tone"], row["text"]) == (1, "bad", "page error in the last 3 days")
    assert row["detail"] == "the last on /reviews/3/, today"
    entry = AuditLog.objects.get(action_code=failures.CODE)
    assert "/reviews/3/" in str(entry.new_value) and "page.failed" in str(_open(client, admin, row)["page"].object_list)
    AuditLog.objects.filter(pk=entry.pk).update(created_at=timezone.now() - datetime.timedelta(days=3))
    assert "failed" not in _rows(admin)


def test_automatic_jobs_that_stopped(admin, jobs_ran):
    jobs_ran(minutes=119)
    assert "jobs" not in _rows(admin)
    jobs_ran(hours=30)
    row = _rows(admin)["jobs"]
    when = timezone.localtime(scheduler.last_run())
    assert (row["n"], row["tone"], row["link"]) == (None, "bad", "")
    assert row["text"] == "the automatic jobs have stopped"
    assert row["detail"] == f"last run {viz.day(when)} at {when:%H:%M}; reminders and deadline notices wait for them"
    scheduler._marker().unlink()
    row = _rows(admin)["jobs"]
    assert (row["tone"], row["text"]) == ("wait", "the automatic jobs have never run")


def test_a_disk_that_is_nearly_full(admin, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(stuck.shutil, "disk_usage", lambda path: usage(200 * 2**30, 0, 5 * 2**30))
    assert "disk" not in _rows(admin)
    monkeypatch.setattr(stuck.shutil, "disk_usage", lambda path: usage(200 * 2**30, 0, int(4.24 * 2**30)))
    row = _rows(admin)["disk"]
    assert (row["n"], row["tone"], row["text"]) == (None, "bad", "only 4.2 GB of disk space left")


def test_what_stops_work_comes_before_what_delays_it(admin, full, make_faculty):
    leaders = User.objects.filter(student__in=Batch.objects.values("leader"))
    signed_in(*User.objects.exclude(pk__in=leaders))
    for batch in Batch.objects.all():
        deadline(batch, days=1)
    assert list(_rows(admin)) == ["leader", "decisions", "formation"]
    _requirement(_progress(Batch.objects.get(number=1)).definition)
    make_faculty("EMP2001")  # holds no Batch, so it delays nobody
    _refuse(leaders[0])
    assert list(_rows(admin)) == ["refused", "leader", "never", "overdue", "formation"]


def test_every_number_is_the_number_behind_its_link(client, admin, full, make_student):
    """The list a row opens shows as many records as the row says, whatever the row."""
    _refuse(full["students"][0].user)
    for row in _rows(admin).values():
        context = _open(client, admin, row)
        shown = context.get("count")
        if shown is None:
            shown = (context.get("section_page") or context["page"]).paginator.count
        assert row["n"] == shown, row["key"]


def test_between_semesters_people_and_the_system_still_count(admin, make_faculty):
    make_faculty("EMP1088")
    assert list(_rows(admin)) == ["never"]
    assert not re.search("Batch", _rows(admin)["never"]["detail"])


def test_the_links_of_batch_rows(admin, full):
    rows = _rows(admin)
    assert rows["leader"]["link"] == reverse("dashboard:head_batches") + "?state=leader"
    assert rows["decisions"]["link"] == reverse("dashboard:head_batches") + "?state=awaiting"
