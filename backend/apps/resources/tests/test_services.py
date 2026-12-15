import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.accounts.services import assign_head
from apps.audit.models import AuditLog
from apps.batches.services import replace_mentor
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.resources import services
from apps.resources.models import Resource
from apps.years.models import AcademicYear, SemesterProject


def test_audience_combines_held_roles_and_filters_inactive_accounts(head, make_user, save_resource):
    mentor = make_user(roles=[roles.MENTOR, roles.REVIEWER])
    student = make_user(roles=[roles.STUDENT])
    reviewer = make_user(roles=[roles.REVIEWER])
    inactive_student = make_user(roles=[roles.STUDENT], is_active=False)
    admin = make_user(roles=[roles.ADMIN])
    for reader in (mentor, student, reviewer):
        with pytest.raises(ActionNotAllowed):
            save_resource(reader)

    mentors = save_resource(admin, audience=Resource.Audience.MENTORS)
    students = save_resource(audience=Resource.Audience.STUDENTS)
    both = save_resource()
    withdrawn = services.withdraw(head, save_resource())

    assert set(services.visible_to(mentor)) == {mentors, both}
    assert set(services.visible_to(student)) == {students, both}
    assert not services.visible_to(reviewer).exists()
    assert not services.visible_to(inactive_student).exists()
    assert set(services.visible_to(head)) == set(services.visible_to(admin)) == {mentors, students, both, withdrawn}


def test_semester_visibility_covers_branches_and_survives_archive(
    head, section, semester, semester_students, make_faculty, make_student, save_resource
):
    ece, other_semester = semester_students
    student = section["students"][0].user
    no_enrollment = make_student("25CS104", year=1, semester=1).user
    old_mentor = section["kumar"]
    new_mentor = make_faculty("EMP1250", roles=[roles.MENTOR])
    scoped = save_resource(semester=semester)
    standing = save_resource()

    for reader in (ece, student, old_mentor):
        assert set(services.visible_to(reader)) == {scoped, standing}
    for reader in (no_enrollment, other_semester, new_mentor.user):
        assert list(services.visible_to(reader)) == [standing]

    assignment = section["offering"].mentor_assignments.get(faculty__user=old_mentor)
    replace_mentor(head, assignment, new_mentor)
    assert list(services.visible_to(old_mentor)) == [standing]
    assert set(services.visible_to(new_mentor.user)) == {scoped, standing}

    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    AcademicYear.objects.filter(pk=semester.academic_year_id).update(status=AcademicYear.Status.ARCHIVED)
    assert set(services.visible_to(ece)) == {scoped, standing}
    assert set(services.visible_to(student)) == {scoped, standing}


def test_semester_membership_must_match_the_audience_role(section, semester, save_resource):
    student = section["students"][0].user
    student.grant_role(roles.MENTOR)
    mentor = section["kumar"]
    mentor.grant_role(roles.STUDENT)

    mentors = save_resource(semester=semester, audience=Resource.Audience.MENTORS)
    students = save_resource(semester=semester, audience=Resource.Audience.STUDENTS)
    both = save_resource(semester=semester)

    assert set(services.visible_to(student)) == {students, both}
    assert set(services.visible_to(mentor)) == {mentors, both}


def test_attachment_download_and_inline_view_follow_visibility(client, head, make_user, save_resource, file_root):
    student = make_user(roles=[roles.STUDENT])
    mentor = make_user(roles=[roles.MENTOR])
    resource = save_resource(
        audience=Resource.Audience.STUDENTS,
        links=[],
        new_files=[SimpleUploadedFile("rubric.pdf", b"sample pdf", content_type="application/pdf")],
    )
    attachment = resource.attachments.get()
    assert (file_root / attachment.storage_path).read_bytes() == b"sample pdf"
    assert attachment.area == "resource-files"
    urls = [reverse(f"files:{name}", args=[attachment.pk]) for name in ("download", "view")]

    for reader, expected in ((mentor, 403), (student, 200), (head, 200)):
        client.force_login(reader)
        for url in urls:
            response = client.get(url)
            assert response.status_code == expected
            if response.streaming:
                assert b"".join(response.streaming_content) == b"sample pdf"

    services.withdraw(head, resource)
    client.force_login(student)
    for url in urls:
        assert client.get(url).status_code == 403
    client.force_login(head)
    for url in urls:
        response = client.get(url)
        assert response.status_code == 200
        assert b"".join(response.streaming_content) == b"sample pdf"


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"title": "  "}, "Enter a title"),
        ({"title": "x" * 301}, "at most 300"),
        ({"audience": "REVIEWERS"}, "Choose who should see"),
        ({"links": []}, "Add a file or a link"),
        ({"links": [("", "https://example.com")]}, "Each link needs"),
        ({"links": [("Label", "")]}, "Each link needs"),
        ({"links": [("x" * 201, "https://example.com")]}, "at most 200"),
        ({"links": [("Label", "https://example.com/" + "x" * 2000)]}, "too long"),
        ({"links": [("Label", "javascript:void(0)")]}, "http or https"),
        ({"links": [("Label", "//example.com")]}, "http or https"),
        ({"links": [("Label", "https://[broken")]}, "http or https"),
        ({"links": [("Label", "https://example.com")] * 11}, "at most 10"),
    ],
)
def test_create_validation(save_resource, fields, message):
    with pytest.raises(ActionNotAllowed, match=message):
        save_resource(**fields)
    assert not Resource.objects.exists()


def test_attachment_limit_applies_to_files_kept_on_edit(save_resource, file_root):
    uploads = [SimpleUploadedFile(f"guide-{i}.txt", b"guide") for i in range(10)]
    resource = save_resource(new_files=uploads)
    with pytest.raises(ActionNotAllowed, match="at most 10"):
        save_resource(resource=resource, new_files=[SimpleUploadedFile("extra.txt", b"extra")])

    removed = resource.attachments.first()
    edited = save_resource(
        resource=resource,
        remove_files=[removed],
        new_files=[SimpleUploadedFile("updated.txt", b"updated")],
        links=[],
    )
    assert edited.attachments.count() == 10
    assert not edited.attachments.filter(pk=removed.pk).exists()
    assert (file_root / removed.storage_path).is_file()
    with pytest.raises(ActionNotAllowed, match="Add a file or a link"):
        save_resource(resource=resource, links=[], remove_files=edited.attachments.all())
    assert resource.attachments.count() == 10


def test_audit_contains_only_link_hostnames_and_later_head_can_manage_resource(
    head, make_user, make_faculty, save_resource
):
    resource = save_resource(links=[("Handbook", "https://user:secret@files.example:8443/a?token=abc#page")])
    entry = AuditLog.objects.get(action_code="resource.create", entity_id=resource.pk)
    assert entry.entity_type == "resources.resource"
    assert entry.new_value["links"] == [{"label": "Handbook", "hostname": "files.example"}]
    assert resource.links.get().url == "https://user:secret@files.example:8443/a?token=abc#page"

    next_head = make_faculty("EMP1022", roles=()).user
    assign_head(make_user(roles=[roles.ADMIN]), next_head)
    withdrawn = services.withdraw(next_head, resource)
    assert withdrawn.withdrawn_at is not None
    edited = save_resource(next_head, resource, title="Updated handbook")
    assert edited.status == Resource.Status.WITHDRAWN
    assert edited.withdrawn_at == withdrawn.withdrawn_at
    assert edited.published_by == head
    assert edited.published_at == resource.published_at

    restored = services.restore(next_head, edited)
    assert restored.status == Resource.Status.PUBLISHED
    assert restored.withdrawn_at is None
    assert set(AuditLog.objects.filter(entity_type="resources.resource").values_list("action_code", flat=True)) == {
        "resource.create",
        "resource.edit",
        "resource.withdraw",
        "resource.restore",
    }


def test_django_admin_resource_records_are_read_only(client, make_user, save_resource):
    client.force_login(make_user(roles=[roles.ADMIN], is_staff=True, is_superuser=True))
    resource = save_resource()
    for model, pk in (("resource", resource.pk), ("resourcelink", resource.links.get().pk)):
        assert client.get(reverse(f"admin:resources_{model}_change", args=[pk])).status_code == 200
        assert client.post(reverse(f"admin:resources_{model}_change", args=[pk])).status_code == 403
        assert client.get(reverse(f"admin:resources_{model}_add")).status_code == 403
        assert client.post(reverse(f"admin:resources_{model}_delete", args=[pk])).status_code == 403
