from unittest.mock import patch

import pytest
from django.urls import reverse
from pytest_django.asserts import assertRedirects

from apps.announcements.services import unread_count
from apps.audit.models import AuditLog
from apps.batches.services import replace_mentor
from apps.core import roles
from apps.core.updates import feed
from apps.notifications.models import Notification
from apps.notifications.services import notify
from apps.resources import services
from apps.resources.models import Resource


def test_semester_notice_reaches_active_readers_across_branches(
    head, section, semester, semester_students, make_faculty, make_student, make_user, save_resource
):
    ece, other_semester = semester_students
    reviewer = make_user(roles=[roles.REVIEWER])
    unassigned_student = make_student("25CS022", year=1, semester=1).user
    students = [student.user for student in section["students"]]
    inactive_student = students.pop()
    inactive_student.is_active = False
    inactive_student.save(update_fields=["is_active"])
    former_mentor = section["menon"]
    replacement = make_faculty("EMP1450", roles=[roles.MENTOR]).user
    previous = section["offering"].mentor_assignments.get(faculty__user=former_mentor)
    replace_mentor(head, previous, replacement.faculty)

    with patch("apps.resources.services.notify", wraps=notify) as send:
        resource = save_resource(semester=semester)
    send.assert_called_once()
    notes = Notification.objects.filter(notification_type="resource")
    eligible = [ece, section["kumar"], replacement, *students]
    assert set(notes.values_list("user_id", flat=True)) == {user.pk for user in eligible}
    assert notes.count() == len(eligible)
    for user in eligible:
        assert services.visible_to(user).filter(pk=resource.pk).exists()
    for user in (reviewer, unassigned_student, inactive_student, former_mentor, other_semester):
        assert not services.visible_to(user).filter(pk=resource.pk).exists()
    assert all(
        note.title == resource.title
        and note.link == reverse("resources:detail", args=[resource.pk])
        and note.related_entity_type == "resources.resource"
        and note.related_entity_id == resource.pk
        for note in notes
    )


def test_semester_notice_uses_the_membership_for_the_audience_role(section, semester, save_resource):
    mentor = section["kumar"]
    mentor.grant_role(roles.STUDENT)
    student = section["students"][0].user
    student.grant_role(roles.MENTOR)

    resource = save_resource(semester=semester, audience=Resource.Audience.MENTORS)
    notes = Notification.objects.filter(notification_type="resource", related_entity_id=resource.pk)
    assert set(notes.values_list("user_id", flat=True)) == {mentor.pk, section["menon"].pk}


def test_standing_notices_are_in_app_only_and_sent_only_once(client, make_user, save_resource):
    publisher = make_user(roles=[roles.ADMIN, roles.MENTOR])
    mentor = make_user(roles=[roles.MENTOR, roles.STUDENT])
    student = make_user(roles=[roles.STUDENT])
    make_user(roles=[roles.ADMIN])

    with patch("apps.resources.services.notify", wraps=notify) as send:
        resource = save_resource(publisher)
        notes = Notification.objects.filter(notification_type="resource")
        assert set(notes.values_list("user_id", flat=True)) == {mentor.pk, student.pk}
        assert notes.count() == 2
        assert unread_count(student) == 0
        note = notes.get(user=student)
        startup_groups = feed(student, roles.STUDENT)["groups"]
        assert all(item["link"] != note.link for group in startup_groups for item in group["items"])
        client.force_login(student)
        assertRedirects(client.get(reverse("notifications:open", args=[note.pk])), note.link)
        note.refresh_from_db()
        assert note.read_at is not None

        services.withdraw(publisher, resource)
        edited = save_resource(publisher, resource, title="Updated handbook")
        services.restore(publisher, edited)
        send.assert_called_once()
        assert notes.count() == 2


def test_failed_notification_rolls_back_publication_and_audit(save_resource):
    with patch("apps.resources.services.notify", side_effect=RuntimeError("Notification write failed")):
        with pytest.raises(RuntimeError, match="Notification write failed"):
            save_resource()
    assert not Resource.objects.exists()
    assert not AuditLog.objects.filter(action_code="resource.create").exists()
