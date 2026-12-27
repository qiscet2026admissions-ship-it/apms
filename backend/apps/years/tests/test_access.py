"""Which semesters a person may open once they are closed (apps.years.access)."""

import pytest

from apps.accounts.models import User
from apps.years.access import visible_semesters
from apps.years.models import AcademicYear, SemesterProject
from apps.years.tests.test_acceptance_year_end import ended  # noqa: F401  (fixture)

EVERY = SemesterProject.objects.all


@pytest.mark.parametrize("close", ["semester", "year"])
def test_a_closed_semester_stays_open_to_its_own_mentors_only(ended, make_user, close):  # noqa: F811
    one, two = ended["one"], ended["two"]
    of_its_batches = User.objects.get(login_id="EMP1021F")
    another = make_user(roles=["MENTOR"])
    student = User.objects.get(login_id="22CS101")
    assert {frozenset(visible_semesters(user, EVERY())) for user in (of_its_batches, another, student)} == {
        frozenset([one, two])
    }
    if close == "semester":
        SemesterProject.objects.filter(pk=one.pk).update(status=SemesterProject.Status.COMPLETED)
        left = [two]
    else:
        AcademicYear.objects.update(status=AcademicYear.Status.ARCHIVED)
        left = []
    assert sorted(visible_semesters(of_its_batches, EVERY()), key=lambda s: s.pk) == [one, *left]
    assert list(visible_semesters(another, EVERY())) == list(visible_semesters(student, EVERY())) == left
    assert set(visible_semesters(ended["head"], EVERY())) == {one, two}
