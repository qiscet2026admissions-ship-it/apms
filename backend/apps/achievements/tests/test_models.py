import pytest
from django.utils import timezone

from apps.achievements.models import Achievement
from apps.core import permissions
from apps.files import services as files
from apps.years.models import AcademicYear

pytestmark = pytest.mark.django_db


@pytest.fixture
def make_achievement(head, semester):
    def _make(**extra):
        fields = {
            "kind": Achievement.Kind.OTHER,
            "scope": Achievement.Scope.PERSONAL,
            "academic_year": AcademicYear.objects.get(),
            "title": "Something",
            "achieved_on": timezone.localdate(),
            "submitted_by": head,
        }
        fields.update(extra)
        return Achievement.objects.create(**fields)

    return _make


def test_kind_badge_comes_from_the_kind_specific_field(make_achievement):
    competition = make_achievement(kind=Achievement.Kind.COMPETITION, result=Achievement.Result.WINNER)
    paper = make_achievement(kind=Achievement.Kind.PAPER, indexing=Achievement.Indexing.SCOPUS)
    patent = make_achievement(kind=Achievement.Kind.PATENT, patent_status=Achievement.PatentStatus.GRANTED)
    other = make_achievement(kind=Achievement.Kind.OTHER)
    assert competition.badge == "Winner"
    assert paper.badge == "Scopus"
    assert patent.badge == "Granted"
    assert other.badge == ""
    assert str(competition) == "Competition: Something"


def test_new_achievement_is_submitted(make_achievement):
    assert make_achievement().status == Achievement.Status.SUBMITTED


def test_permission_codes_are_registered():
    for code in (
        "achievement.submit",
        "achievement.edit_own",
        "achievement.verify",
        "achievement.reopen",
        "achievement.view",
        "achievement.report",
    ):
        assert permissions.is_registered(code), code


def test_achievement_proofs_is_a_file_area():
    assert "achievement-proofs" in files.AREAS
