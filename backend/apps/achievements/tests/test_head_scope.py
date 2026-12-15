"""The Head of Projects is neither Mentor nor Reviewer: no project list in the Head's role, and achievements are
read-only (every one listed, none to verify). Achievements without an active Mentor go to the Admin instead."""

import datetime

import pytest
from django.urls import reverse

from apps.academics.models import Student
from apps.achievements import services
from apps.achievements.models import Achievement
from apps.batches.models import MentorAssignment
from apps.core import navigation, roles
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification

pytestmark = pytest.mark.django_db
DATA = {
    "kind": "OTHER",
    "title": "Certificate",
    "achieved_on": datetime.date(2026, 9, 1),
    "proof_url": "https://x.org/p",
}


def _orphan(batch):
    """A project achievement whose Batch has no active Mentor any more."""
    s = Student.objects.get(roll_number="22CS001")
    a = services.submit(s.user, dict(DATA), [s], project=batch.project)
    MentorAssignment.objects.filter(pk=batch.mentor_assignment_id).update(active=False)
    return a


def _menu(role):
    return [item.label for item in navigation.NAV[role]]


def test_head_menu_has_achievements_but_no_projects():
    assert "Projects" not in _menu(roles.HEAD) and "Achievements" in _menu(roles.HEAD)
    assert "Reports" in _menu(roles.HEAD)


def test_head_lists_every_achievement_read_only(client, head, batch):
    s = Student.objects.get(roll_number="22CS001")
    a = services.submit(s.user, dict(DATA), [s], project=batch.project)
    other = services.submit(s.user, {**DATA, "title": "Hackathon"}, [s])
    client.force_login(head)
    page = client.get(reverse("achievements:list"))
    html = page.content.decode()
    assert page.status_code == 200 and "All achievements" in html
    assert a.title in html and other.title in html
    assert "To verify" not in html and f'href="{reverse("achievements:new")}"' not in html
    assert f'href="{reverse("reports:index")}#achievements"' in html
    filtered = client.get(reverse("achievements:list"), {"status": "VERIFIED"}).content.decode()
    assert "Hackathon" not in filtered


def test_admin_menu_has_achievements():
    assert "Achievements" in _menu(roles.ADMIN)


def test_head_dashboard_has_no_achievements_card(client, head, batch):
    client.force_login(head)
    html = client.get(reverse("dashboard:home")).content.decode()
    assert 'card-title">Achievements' not in html
    assert f'href="{reverse("projects:list")}" class="card' not in html  # tiles no longer open the project list


def test_orphaned_achievement_goes_to_the_admin_not_the_head(head, admin, batch):
    a = _orphan(batch)
    assert a in services.queue_for(admin) and a not in services.queue_for(head)
    services.verify(admin, a)
    with pytest.raises(ActionNotAllowed):
        services.verify(head, Achievement.objects.create(**{**_fields(a), "status": "SUBMITTED"}))


def test_submission_without_a_mentor_notifies_the_admin(head, admin, section):
    s = Student.objects.get(roll_number="22CS001")  # no Batch in this fixture → no verifier
    services.submit(s.user, dict(DATA), [s])
    assert Notification.objects.filter(user=admin, notification_type="achievement.submitted").exists()
    assert not Notification.objects.filter(user=head, notification_type="achievement.submitted").exists()


def _fields(a):
    return {
        f: getattr(a, f)
        for f in (
            "kind",
            "scope",
            "project",
            "academic_year",
            "title",
            "achieved_on",
            "proof_url",
            "submitted_by",
            "verifier",
        )
    }


def test_admin_dashboard_flags_achievements_waiting_for_verification(client, admin, section):
    s = Student.objects.get(roll_number="22CS001")  # no Batch → no Mentor → the Admin verifies
    services.submit(s.user, dict(DATA), [s])
    client.force_login(admin)
    html = client.get(reverse("dashboard:home")).content.decode()
    assert "1 achievement is waiting for verification." in html
    assert f'href="{reverse("achievements:list")}"' in html
