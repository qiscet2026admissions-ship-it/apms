import pytest
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects

from apps.audit.models import AuditLog
from apps.batches import changes
from apps.batches import services as batches
from apps.core import roles
from apps.years.models import AcademicYear, SemesterProject
from conftest import enrollment_ids

LOOKUP_URL = "/students/reset-password/"
NEW_PASSWORD = "New#StudentPass26"


def test_mentor_can_reset_a_student_in_their_batch(client, section, batch):
    mentor = section["kumar"]
    student = section["students"][0]
    client.force_login(mentor)

    assertContains(client.get(LOOKUP_URL), f'href="{LOOKUP_URL}"')
    lookup = client.post(LOOKUP_URL, {"roll_number": " 22 cs 001 "}, follow=True)
    assertContains(lookup, student.user.full_name)
    assertContains(lookup, student.roll_number)
    assertContains(lookup, "Batch 1")

    reset_url = lookup.redirect_chain[-1][0]
    assertRedirects(client.post(reset_url, {"new_password": NEW_PASSWORD}), LOOKUP_URL)
    assert AuditLog.objects.filter(user=mentor, action_code="user.password_reset", entity_id=student.user_id).exists()

    client.logout()
    client.post(reverse("accounts:login"), {"username": student.roll_number, "password": NEW_PASSWORD})
    assertRedirects(client.get("/"), reverse("accounts:password_change"))


def test_mentor_lookup_and_reset_are_limited_to_their_batch(client, section, batch):
    offering = section["offering"]
    enrollments = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    peer_batch = batches.create_batch(section["menon"], offering, 2, enrollments, enrollments[0])
    member = peer_batch.members.first()
    student = member.enrollment.student
    client.force_login(section["kumar"])

    for roll in (student.roll_number, "22CS00"):
        response = client.post(LOOKUP_URL, {"roll_number": roll})
        assertContains(response, "Ask Admin for help")
        assertNotContains(response, student.user.full_name)

    reset_url = reverse("accounts:mentor_student_password_reset", args=[member.pk])
    assert client.get(reset_url).status_code == 404
    assert client.post(reset_url, {"new_password": NEW_PASSWORD}).status_code == 404
    admin_url = reverse("accounts:reset_password", args=[student.user_id])
    assert client.post(admin_url, {"new_password": NEW_PASSWORD}).status_code == 403
    assert not AuditLog.objects.filter(action_code="user.password_reset").exists()


def test_reassignment_revokes_a_mentor_reset_form_already_open(client, section, batch, head):
    mentor, replacement = section["kumar"], section["menon"]
    student = section["students"][0]
    client.force_login(mentor)
    reset_url = client.post(LOOKUP_URL, {"roll_number": student.roll_number}).url

    assignment = batch.offering.mentor_assignments.get(faculty__user=replacement)
    request = changes.request_reassignment(mentor, batch, assignment, "New mentor for the batch")
    changes.decide_change(head, request, approve=True)

    assert client.post(reset_url, {"new_password": NEW_PASSWORD}).status_code == 404
    assert not AuditLog.objects.filter(action_code="user.password_reset").exists()
    client.force_login(replacement)
    assertContains(client.get(reset_url), student.user.full_name)


def test_ambiguous_roll_number_lookup_refers_the_mentor_to_admin(client, section, batch):
    legacy_student = section["students"][1]
    legacy_student.roll_number = "22 Cs001"
    legacy_student.save(update_fields=["roll_number"])
    client.force_login(section["kumar"])

    response = client.post(LOOKUP_URL, {"roll_number": "22CS001"})
    assertContains(response, "Ask Admin for help")
    assertNotContains(response, 'name="new_password"')


@pytest.mark.parametrize("archived_year", [False, True])
def test_mentor_reset_requires_the_batch_to_be_in_the_active_semester(client, section, batch, archived_year):
    semester = batch.offering.semester
    if archived_year:
        semester.academic_year.status = AcademicYear.Status.ARCHIVED
        semester.academic_year.save(update_fields=["status"])
    else:
        semester.status = SemesterProject.Status.COMPLETED
        semester.save(update_fields=["status"])
    member = batch.members.first()
    client.force_login(section["kumar"])

    response = client.post(LOOKUP_URL, {"roll_number": member.enrollment.student.roll_number})
    assertContains(response, "Ask Admin for help")
    reset_url = reverse("accounts:mentor_student_password_reset", args=[member.pk])
    assert client.post(reset_url, {"new_password": NEW_PASSWORD}).status_code == 404


def test_mentor_cannot_reset_a_staff_account_linked_to_a_student_record(client, section, batch):
    member = batch.members.first()
    student = member.enrollment.student
    student.user.grant_role(roles.ADMIN)
    client.force_login(section["kumar"])

    response = client.post(LOOKUP_URL, {"roll_number": student.roll_number})
    assertContains(response, "Ask Admin for help")
    reset_url = reverse("accounts:mentor_student_password_reset", args=[member.pk])
    assert client.post(reset_url, {"new_password": NEW_PASSWORD}).status_code == 404


def test_mentor_reset_link_requires_a_mentor_login(client, make_user):
    assertRedirects(client.get(LOOKUP_URL), f"{reverse('accounts:login')}?next={LOOKUP_URL}")
    client.force_login(make_user(roles=[roles.REVIEWER]))
    response = client.get(LOOKUP_URL)
    assertNotContains(response, f'href="{LOOKUP_URL}"', status_code=403)
