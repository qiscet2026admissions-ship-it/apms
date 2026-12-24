"""A student who moves to another Section is shown only there; a detained student stays listed with the reason."""

import datetime

import pytest
from django.test import RequestFactory
from django.urls import reverse

from apps.achievements import reports
from apps.achievements.models import Achievement
from apps.announcements import services as announcements
from apps.batches import services
from apps.notifications.models import Notification
from apps.reports.views import _own_offering


@pytest.fixture
def moved(section, semester, master, make_faculty, head):
    """22CS006 leaves Section II for Section III, which has its own Mentor. III sorts after II."""
    student = section["students"][5]
    student.current_section = master["sections"]["III"]
    student.save()
    services.assign_mentor(
        head, semester, master["years"][4], master["cse"], master["sections"]["III"], make_faculty("EMP1095")
    )
    new = type(section["offering"]).objects.get(section__code="III")
    services.sync_enrollments(new)
    services.sync_enrollments(section["offering"])
    return {"student": student, "old": section["offering"], "new": new}


def _board(client, user, offering):
    client.force_login(user)
    return client.get(reverse("batches:board", args=[offering.pk]) + "?view=batches").content.decode()


def test_moved_student_shows_only_in_the_new_section(client, moved, section, head):
    old = moved["old"].enrollments.get(student=moved["student"])
    assert old.eligibility == "INELIGIBLE"  # the entry itself is kept
    html = _board(client, section["kumar"], moved["old"])
    assert "22CS006" not in html and "not-eligible" not in html
    assert "Strength <strong>6</strong>" in html
    destination = _board(client, head, moved["new"])
    assert "22CS006" in destination and "Strength <strong>1</strong>" in destination


def test_detained_student_stays_listed_with_the_reason(client, section):
    student = section["students"][5]
    student.status = "DETAINED"
    student.save()
    html = _board(client, section["kumar"], section["offering"])
    pane = html[html.index('data-pane-id="not-eligible"') :]
    pane = pane[: pane.index("</ul>")]
    assert "22CS006" in pane and "Detained" in pane


def test_student_with_no_entry_in_the_new_section_yet_stays_listed_with_the_new_section(client, section, master):
    student = section["students"][5]
    student.current_section = master["sections"]["III"]
    student.save()
    html = _board(client, section["kumar"], section["offering"])
    pane = html[html.index('data-pane-id="not-eligible"') :]
    assert "Now in IV Year · Sem I · CSE · Section III" in pane[: pane.index("</ul>")]


def test_moved_student_still_in_an_old_batch_stays_flagged(client, section, batch, moved):
    member = batch.members.get(enrollment__student__roll_number="22CS003")
    student = member.enrollment.student
    student.current_section = moved["new"].section
    student.save()
    services.sync_enrollments(moved["new"])
    html = _board(client, section["kumar"], section["offering"])
    assert "22CS003" in html and "Not eligible" in html


def test_section_announcements_follow_the_move(moved, section, head):
    for title, offering in (("Old", moved["old"]), ("New", moved["new"])):
        announcements.save(head, None, title=title, message="Hello.", targets=[("SECTION", None, offering)])
    user = moved["student"].user
    assert set(announcements.visible_to(user).values_list("title", flat=True)) == {"New"}
    assert not Notification.objects.filter(user=user, title="Old").exists()
    assert Notification.objects.filter(user=user, title="New").exists()
    assert Notification.objects.filter(user=section["students"][0].user, title="Old").exists()


def test_reports_use_the_new_section(moved, semester, head):
    student = moved["student"]
    assert _own_offering(student.user, semester) == moved["new"]
    item = Achievement.objects.create(
        academic_year=semester.academic_year,
        title="Hackathon",
        kind="OTHER",
        status="VERIFIED",
        submitted_by=student.user,
        achieved_on=datetime.date(2026, 9, 1),
    )
    item.students.add(student)

    def found(offering):
        return list(reports.filtered(RequestFactory().get("/", {"section": offering.section_id})))

    assert found(moved["old"]) == [] and found(moved["new"]) == [item]
