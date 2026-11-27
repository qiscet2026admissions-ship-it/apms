import datetime

import pytest

from apps.academics.models import Student
from apps.achievements import services
from apps.achievements.models import Achievement
from apps.audit.models import AuditLog
from apps.batches.models import MentorAssignment
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification

pytestmark = pytest.mark.django_db

DATA = {
    "kind": Achievement.Kind.OTHER,
    "title": "Hackathon",
    "achieved_on": datetime.date(2026, 9, 1),
    "proof_url": "https://x.org/p",
}


@pytest.fixture
def item(section, batch):
    student = Student.objects.get(roll_number="22CS001")
    return services.submit(student.user, dict(DATA), [student], project=batch.project)


def test_verifier_verifies_and_students_are_told(section, item):
    a = services.verify(section["kumar"], item)
    a.refresh_from_db()
    assert a.status == Achievement.Status.VERIFIED
    assert a.decided_by == section["kumar"]
    assert a.decided_at is not None
    assert Notification.objects.filter(user=a.students.get().user, notification_type="achievement.verified").exists()


def test_reject_needs_a_reason(section, item):
    with pytest.raises(ActionNotAllowed, match="Give a reason for rejecting."):
        services.reject(section["kumar"], item, "  ")
    a = services.reject(section["kumar"], item, "Proof unclear")
    a.refresh_from_db()
    assert a.status == Achievement.Status.REJECTED
    assert a.rejection_reason == "Proof unclear"
    assert a.decided_by == section["kumar"]
    assert Notification.objects.filter(user=a.students.get().user, notification_type="achievement.rejected").exists()


def test_other_mentor_cannot_verify(section, item, make_faculty):
    other = make_faculty("EMP3001").user
    with pytest.raises(ActionNotAllowed):
        services.verify(other, item)


def test_head_reopens_a_verified_achievement(section, item, head):
    services.verify(section["kumar"], item)
    a = services.reopen(head, item)
    a.refresh_from_db()
    assert a.status == Achievement.Status.SUBMITTED
    assert a.verifier.user == section["kumar"]
    # The decision is cleared on the item; the audit log keeps who verified and who reopened.
    assert a.decided_by is None and a.decided_at is None
    codes = AuditLog.objects.filter(entity_id=a.pk).values_list("action_code", "user")
    assert set(codes) >= {("achievement.verify", section["kumar"].pk), ("achievement.reopen", head.pk)}


def test_reopen_needs_a_verified_item(section, item, head):
    with pytest.raises(ActionNotAllowed):
        services.reopen(head, item)


def test_inactive_mentor_hands_the_item_to_the_admin(section, item, admin):
    assert item in services.queue_for(section["kumar"])
    assert item not in services.queue_for(admin)
    MentorAssignment.objects.filter(faculty__user=section["kumar"]).update(active=False)
    assert item not in services.queue_for(section["kumar"])
    assert item in services.queue_for(admin)
    services.verify(admin, item)


def test_queue_is_oldest_first_and_submitted_only(section, batch, head):
    student = Student.objects.get(roll_number="22CS001")
    first = services.submit(student.user, dict(DATA, title="A"), [student], project=batch.project)
    second = services.submit(student.user, dict(DATA, title="B"), [student], project=batch.project)
    Achievement.objects.filter(pk=first.pk).update(submitted_at=datetime.datetime(2026, 9, 2, tzinfo=datetime.UTC))
    Achievement.objects.filter(pk=second.pk).update(submitted_at=datetime.datetime(2026, 9, 1, tzinfo=datetime.UTC))
    assert list(services.queue_for(section["kumar"])) == [second, first]
    Achievement.objects.filter(pk=first.pk).update(status="VERIFIED")
    assert list(services.queue_for(section["kumar"])) == [second]


def test_unassigned_items_are_in_the_admin_queue(section, admin):
    loner = Student.objects.get(roll_number="22CS005")
    a = services.submit(loner.user, dict(DATA), [loner])
    assert a.verifier is None
    assert a in services.queue_for(admin)
    assert a not in services.queue_for(section["kumar"])


def test_mentor_scope_covers_verified_items_and_batch_students(section, batch, make_faculty):
    s1 = Student.objects.get(roll_number="22CS001")
    own = services.submit(s1.user, dict(DATA), [s1], project=batch.project)
    services.verify(section["kumar"], own)
    # Personal entry by a Batch member whose verifier was later changed.
    s2 = Student.objects.get(roll_number="22CS002")
    personal = services.submit(s2.user, dict(DATA, title="P"), [s2])
    Achievement.objects.filter(pk=personal.pk).update(verifier=None)
    outsider = Student.objects.get(roll_number="22CS005")
    elsewhere = services.submit(outsider.user, dict(DATA, title="Z"), [outsider])
    scope = services.mentor_scope(section["kumar"])
    assert set(scope) == {own, personal}
    assert elsewhere not in scope
    assert scope.count() == 2
    assert not services.mentor_scope(make_faculty("EMP3001").user).exists()


@pytest.mark.parametrize("status", ["VERIFIED", "REJECTED"])
def test_only_a_submitted_item_can_be_decided(section, item, status):
    Achievement.objects.filter(pk=item.pk).update(status=status)
    item.refresh_from_db()
    with pytest.raises(ActionNotAllowed, match="Only a submitted achievement can be decided."):
        services.verify(section["kumar"], item)
    with pytest.raises(ActionNotAllowed, match="Only a submitted achievement can be decided."):
        services.reject(section["kumar"], item, "Late")
    item.refresh_from_db()
    assert item.status == status
