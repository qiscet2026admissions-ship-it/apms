"""Start project hour: Section-scoped Save & next (Mentor dashboard plan, phase 2)."""

import pytest
from django.urls import reverse

from apps.batches import services as batches
from apps.core import roles
from apps.notifications.models import Notification
from apps.projects import hours
from apps.projects.models import ProgressLog, Project
from conftest import enrollment_ids


@pytest.fixture
def three(section):
    """Kumar mentors Batches 1-3 (two students each) in IV CSE II; Menon shares the Section with none yet."""
    o = section["offering"]
    made = []
    for number, rolls in enumerate((("22CS001", "22CS002"), ("22CS003", "22CS004"), ("22CS005", "22CS006")), 1):
        ids = enrollment_ids(o, *rolls)
        made.append(batches.create_batch(section["kumar"], o, number, ids, ids[0]))
    return {**section, "batches": made}


def _as_mentor(client, user):
    client.force_login(user)
    session = client.session
    session["active_role"] = roles.MENTOR
    session.save()


def _entry(batch, **extra):
    students = [m.enrollment.student.pk for m in batch.members.all()]
    data = {
        "project": batch.project.pk,
        "work_completed": "Built the parser",
        "pending_work": "Tests",
        "issues_blockers": "",
        "next_action": "Write three tests",
        "attendance": "1",
        "roster": students,
        "present": students,
    }
    data.update(extra)
    return data


def test_one_section_opens_its_first_batch(client, three):
    _as_mentor(client, three["kumar"])
    url = reverse("projects:hours", args=[three["offering"].pk])
    assert client.get(reverse("projects:hours_start")).url == url
    page = client.get(url)
    assert page.context["project"] == three["batches"][0].project
    assert "0 of 3 Batches covered" in page.content.decode()


def test_a_completed_batch_leaves_the_rest_of_its_section_open(client, three):
    b1, _, b3 = three["batches"]
    Project.objects.filter(pk=b3.project.pk).update(status=Project.Status.COMPLETED)
    _as_mentor(client, three["kumar"])
    url = reverse("projects:hours", args=[three["offering"].pk])
    start = client.get(reverse("projects:hours_start"))
    assert start.status_code == 302 and start.url == url
    assert "0 of 2 Batches covered" in client.get(url).content.decode()
    client.post(url, _entry(b1, client_token="c1"))
    assert hours.resumable(client.session, three["kumar"]) == three["offering"]  # Resume project hour


def test_any_order_covers_each_batch_once(client, three):
    _as_mentor(client, three["kumar"])
    url = reverse("projects:hours", args=[three["offering"].pk])
    b1, b2, b3 = three["batches"]
    response = client.post(url, _entry(b1, client_token="t1"))
    assert response.url.endswith(f"?batch={b2.project.pk}")  # Save & next
    response = client.post(url, _entry(b3, client_token="t3"))
    assert response.url.endswith(f"?batch={b2.project.pk}")  # wraps round to what is left
    assert "2 of 3 Batches covered" in client.get(response.url).content.decode()
    # Back on Batch 1: its saved entry opens for correction, not a second entry.
    again = client.get(url + f"?batch={b1.project.pk}")
    assert again.context["editing"] is not None
    client.post(url, _entry(b1, client_token="t1b", next_action="Write five tests"))
    response = client.post(url, _entry(b2, client_token="t2"))
    assert response.url.endswith("?finished=1")
    assert ProgressLog.objects.filter(project__batch__in=three["batches"]).count() == 3
    assert ProgressLog.objects.get(project=b1.project).next_action == "Write five tests"
    finished = client.get(response.url).content.decode()
    assert "Every Batch has an entry for this project hour" in finished


def test_a_repeated_save_makes_one_entry_and_one_set_of_notices(client, three):
    _as_mentor(client, three["kumar"])
    url = reverse("projects:hours", args=[three["offering"].pk])
    b1 = three["batches"][0]
    client.post(url, _entry(b1, client_token="same"))
    notices = Notification.objects.count()
    client.session.pop("project_hour_runs", None)
    session = client.session
    session["project_hour_runs"] = {}  # even with the run forgotten, the token holds
    session.save()
    client.post(url, _entry(b1, client_token="same"))
    assert ProgressLog.objects.filter(project=b1.project).count() == 1
    assert Notification.objects.count() == notices
    assert ProgressLog.objects.get(project=b1.project).attendance.count() == 2


def test_an_invalid_entry_stays_on_the_batch_with_its_input(client, three):
    _as_mentor(client, three["kumar"])
    url = reverse("projects:hours", args=[three["offering"].pk])
    b1 = three["batches"][0]
    page = client.post(url, _entry(b1, client_token="x", work_completed="", pending_work="Kept text"))
    assert page.status_code == 200 and page.context["project"] == b1.project
    assert "Fill in Work completed." in page.content.decode() and "Kept text" in page.content.decode()
    assert not ProgressLog.objects.exists()


def test_a_changed_roster_asks_for_attendance_again(client, three):
    _as_mentor(client, three["kumar"])
    url = reverse("projects:hours", args=[three["offering"].pk])
    b1 = three["batches"][0]
    stale = _entry(b1, client_token="r", roster=[b1.members.first().enrollment.student.pk])
    page = client.post(url, stale)
    assert "roster changed" in page.content.decode() and not ProgressLog.objects.exists()


def test_everyone_absent_needs_no_next_action(client, three):
    _as_mentor(client, three["kumar"])
    url = reverse("projects:hours", args=[three["offering"].pk])
    b1 = three["batches"][0]
    data = _entry(b1, client_token="a", next_action="")
    data.pop("present")
    assert client.post(url, data).status_code == 302
    assert ProgressLog.objects.get(project=b1.project).attendance.filter(present=True).count() == 0


def test_only_the_mentors_own_batches_and_role(client, three):
    o = three["offering"]
    ids = enrollment_ids(o, "22CS001", "22CS002")
    _as_mentor(client, three["menon"])
    # Menon shares the Section but none of Kumar's Batches are offered or saved.
    response = client.get(reverse("projects:hours", args=[o.pk]))
    assert response.status_code == 302 and response.url == reverse("dashboard:home")
    response = client.post(reverse("projects:hours", args=[o.pk]), _entry(three["batches"][0], client_token="m"))
    assert not ProgressLog.objects.exists()
    assert ids  # fixture sanity
    # A Reviewer role does not get the Mentor's run.
    client.force_login(three["kumar"])
    session = client.session
    session["active_role"] = roles.REVIEWER
    session.save()
    assert client.get(reverse("projects:hours", args=[o.pk])).status_code == 404


def test_a_reassigned_batch_refuses_the_save(client, three):
    _as_mentor(client, three["kumar"])
    url = reverse("projects:hours", args=[three["offering"].pk])
    b1 = three["batches"][0]
    client.get(url)
    b1.mentor_assignment.active = False
    b1.mentor_assignment.save(update_fields=["active"])
    client.post(url, _entry(b1, client_token="late"))
    assert not ProgressLog.objects.exists()
