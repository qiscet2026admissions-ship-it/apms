import datetime

import pytest

from apps.academics.models import Student
from apps.achievements import services
from apps.achievements.models import Achievement
from apps.batches.models import MentorAssignment
from apps.core.permissions import can

pytestmark = pytest.mark.django_db


@pytest.fixture
def item(section, batch):
    student = Student.objects.get(roll_number="22CS001")
    data = {
        "kind": Achievement.Kind.OTHER,
        "title": "Hackathon",
        "achieved_on": datetime.date(2026, 9, 1),
        "proof_url": "https://x.org/p",
    }
    return services.submit(student.user, data, [student], project=batch.project)


def test_orphaned_verifier_hands_verification_to_the_admin(section, item, head, admin):
    assert can(section["kumar"], "achievement.verify", item)
    assert not can(head, "achievement.verify", item)
    MentorAssignment.objects.filter(faculty__user=section["kumar"]).update(active=False)
    assert can(admin, "achievement.verify", item)
    assert not can(head, "achievement.verify", item)  # the Head never verifies achievements
    assert not can(section["kumar"], "achievement.verify", item)


def test_archived_year_denies_edit_own(section, item):
    owner = item.submitted_by
    assert can(owner, "achievement.edit_own", item)
    item.academic_year.status = "ARCHIVED"
    item.academic_year.save()
    assert not can(owner, "achievement.edit_own", item)


def test_view_is_for_credited_students_and_the_verifier(section, item):
    credited = Student.objects.get(roll_number="22CS001").user
    unrelated = Student.objects.get(roll_number="22CS005").user
    assert can(credited, "achievement.view", item)
    assert can(section["kumar"], "achievement.view", item)
    assert not can(unrelated, "achievement.view", item)
