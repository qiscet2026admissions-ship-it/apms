import datetime

import pytest

from apps.academics.models import Student
from apps.achievements import services
from apps.achievements.models import Achievement
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification

pytestmark = pytest.mark.django_db

K = Achievement.Kind


def _data(**extra):
    data = {
        "kind": K.OTHER,
        "title": "Hackathon",
        "achieved_on": datetime.date(2026, 9, 1),
        "proof_url": "https://x.org/p",
    }
    data.update(extra)
    return data


def test_project_achievement_goes_to_the_batch_mentor(section, batch):
    student = Student.objects.get(roll_number="22CS001")
    a = services.submit(student.user, _data(), [student], project=batch.project)
    assert a.scope == Achievement.Scope.PROJECT
    assert a.verifier.user == section["kumar"]
    assert a.status == Achievement.Status.SUBMITTED
    assert a.submitted_by == student.user
    assert list(a.students.all()) == [student]
    assert Notification.objects.filter(user=section["kumar"], notification_type="achievement.submitted").exists()


def test_personal_achievement_goes_to_the_current_mentor_or_admin(section, batch, admin):
    member = Student.objects.get(roll_number="22CS002")
    a = services.submit(member.user, _data(), [member])
    assert a.scope == Achievement.Scope.PERSONAL
    assert a.verifier.user == section["kumar"]

    loner = Student.objects.get(roll_number="22CS005")
    b = services.submit(loner.user, _data(), [loner])
    assert b.verifier is None
    assert Notification.objects.filter(user=admin, notification_type="achievement.submitted").exists()


def test_duplicate_paper_or_patent_is_refused(section, batch):
    student = Student.objects.get(roll_number="22CS001")
    paper = _data(kind=K.PAPER, identifier="10.1000/X1 ")
    services.submit(student.user, paper, [student], project=batch.project)
    with pytest.raises(ActionNotAllowed, match="already recorded"):
        services.submit(student.user, _data(kind=K.PAPER, identifier="10.1000/x1"), [student], project=batch.project)
    services.submit(student.user, _data(kind=K.PATENT, application_number="IN-1 "), [student])
    with pytest.raises(ActionNotAllowed, match="already recorded for this student"):
        services.submit(student.user, _data(kind=K.PATENT, application_number="in-1"), [student])


def test_rejected_then_edited_goes_back_to_submitted(section, batch):
    student = Student.objects.get(roll_number="22CS001")
    a = services.submit(student.user, _data(), [student], project=batch.project)
    Achievement.objects.filter(pk=a.pk).update(status="REJECTED", rejection_reason="Unclear")
    a.refresh_from_db()
    a = services.update(student.user, a, _data(title="Better"), [student])
    assert a.status == Achievement.Status.SUBMITTED
    assert a.rejection_reason == ""
    assert a.title == "Better"


def test_verified_or_archived_cannot_be_edited_or_withdrawn(section, batch):
    student = Student.objects.get(roll_number="22CS001")
    a = services.submit(student.user, _data(), [student], project=batch.project)
    Achievement.objects.filter(pk=a.pk).update(status="VERIFIED")
    a.refresh_from_db()
    with pytest.raises(ActionNotAllowed):
        services.update(student.user, a, _data(), [student])
    with pytest.raises(ActionNotAllowed):
        services.withdraw(student.user, a)
    Achievement.objects.filter(pk=a.pk).update(status="SUBMITTED")
    a.refresh_from_db()
    a.academic_year.status = "ARCHIVED"
    a.academic_year.save()
    with pytest.raises(ActionNotAllowed):
        services.withdraw(student.user, a)


def _student(roll="22CS001"):
    return Student.objects.get(roll_number=roll)


def test_submit_needs_a_proof_file_or_link(section, batch):
    student = _student()
    with pytest.raises(ActionNotAllowed, match="Add a proof file or a link."):
        services.submit(student.user, _data(proof_url=""), [student], project=batch.project)
    a = services.submit(student.user, _data(), [student], project=batch.project)
    with pytest.raises(ActionNotAllowed, match="Add a proof file or a link."):
        services.update(student.user, a, _data(proof_url=""), [student])


def test_proof_file_alone_is_enough(section, batch, file_root):
    from django.core.files.uploadedfile import SimpleUploadedFile

    student = _student()
    upload = SimpleUploadedFile("proof.pdf", b"%PDF-1.4 x", content_type="application/pdf")
    a = services.submit(student.user, _data(proof_url=""), [student], proof_file=upload, project=batch.project)
    assert a.proof_file is not None
    # Clearing the link keeps the file as proof.
    a = services.update(student.user, a, _data(proof_url=""), [student])
    assert a.proof_file is not None


def test_personal_duplicate_matches_project_records_too(section, batch):
    student = _student()
    services.submit(student.user, _data(kind=K.PAPER, identifier="10.1/A"), [student], project=batch.project)
    with pytest.raises(ActionNotAllowed, match="already recorded for this student"):
        services.submit(student.user, _data(kind=K.PAPER, identifier="10.1/a"), [student])


def test_rejected_duplicate_does_not_block(section, batch):
    student = _student()
    a = services.submit(student.user, _data(kind=K.PAPER, identifier="10.1/A"), [student])
    Achievement.objects.filter(pk=a.pk).update(status="REJECTED")
    services.submit(student.user, _data(kind=K.PAPER, identifier="10.1/A"), [student])


def test_update_ignores_non_editable_fields(section, batch):
    student = _student()
    a = services.submit(student.user, _data(), [student], project=batch.project)
    other = _student("22CS005").user
    a = services.update(
        student.user,
        a,
        _data(
            title="New",
            scope="PERSONAL",
            status="VERIFIED",
            verifier=None,
            submitted_by=other,
            decided_by=other,
            rejection_reason="x",
        ),
        [student],
    )
    a.refresh_from_db()
    assert a.title == "New"
    assert a.scope == Achievement.Scope.PROJECT
    assert a.status == Achievement.Status.SUBMITTED
    assert a.verifier.user == section["kumar"]
    assert a.submitted_by == student.user
    assert a.decided_by is None


def test_project_submit_with_no_students_uses_the_project_verifier(section, batch):
    student = _student()
    a = services.submit(student.user, _data(), [], project=batch.project)
    assert a.verifier.user == section["kumar"]


def test_submit_without_an_active_year_is_refused(section):
    from apps.years.models import AcademicYear

    AcademicYear.objects.update(status="CLOSED")
    student = _student("22CS005")
    with pytest.raises(ActionNotAllowed, match="There is no active academic year."):
        services.submit(student.user, _data(), [student])


def test_withdraw_removes_submitted_and_rejected_items(section, batch):
    student = _student()
    a = services.submit(student.user, _data(), [student], project=batch.project)
    services.withdraw(student.user, a)
    assert not Achievement.objects.filter(pk=a.pk).exists()
    b = services.submit(student.user, _data(), [student], project=batch.project)
    Achievement.objects.filter(pk=b.pk).update(status="REJECTED")
    b.refresh_from_db()
    services.withdraw(student.user, b)
    assert not Achievement.objects.filter(pk=b.pk).exists()


def test_resubmitting_a_rejected_item_notifies_the_verifier_again(section, batch):
    student = _student()
    a = services.submit(student.user, _data(), [student], project=batch.project)
    Achievement.objects.filter(pk=a.pk).update(status="REJECTED", rejection_reason="No")
    a.refresh_from_db()
    services.update(student.user, a, _data(title="Fixed"), [student])
    assert Notification.objects.filter(user=section["kumar"], notification_type="achievement.submitted").count() == 2


def test_update_in_an_archived_year_is_refused(section, batch):
    student = _student()
    a = services.submit(student.user, _data(), [student], project=batch.project)
    a.academic_year.status = "ARCHIVED"
    a.academic_year.save()
    with pytest.raises(ActionNotAllowed, match="archived"):
        services.update(student.user, a, _data(title="Late"), [student])
