"""HoD Sections plan, task 1: which projects, semesters and students an HoD may open read-only."""

import pytest

from apps.accounts import services as accounts
from apps.batches import hod_scope
from apps.batches.tests.test_hod_phase3_scope import prime_world  # noqa: F401  (fixture)
from apps.years.models import AcademicYear, SemesterProject


def _student(roll):
    from apps.academics.models import Student

    return Student.objects.get(roll_number=roll)


def test_hod_may_open_branch_and_shared_prime_batches_only(prime_world):  # noqa: F811
    w = prime_world
    hod_user = w["hod_a"].user
    assert hod_scope.permits_project(hod_user, w["b1"].project)  # 2 CSE + 1 ECE
    assert hod_scope.permits_project(hod_user, w["b2"].project)  # ECE only
    assert not hod_scope.permits_project(hod_user, w["b3"].project)  # ME only
    for b in (w["b1"], w["b2"], w["b3"]):
        assert not hod_scope.permits_project(w["head"], b.project)
    assert set(hod_scope.permitted_batches(hod_user)) == {w["b1"], w["b2"]}


def test_completed_semester_this_year_counts_and_last_year_does_not(prime_world):  # noqa: F811
    w = prime_world
    hod_user, project, semester = w["hod_a"].user, w["b1"].project, w["semester"]
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    assert hod_scope.permits_project(hod_user, project)
    assert hod_scope.permits_semester(hod_user, semester)
    AcademicYear.objects.filter(pk=semester.academic_year_id).update(status=AcademicYear.Status.ARCHIVED)
    assert not hod_scope.permits_project(hod_user, project)
    assert not hod_scope.permits_semester(hod_user, semester)


def test_a_semester_being_set_up_is_not_open_to_hods(prime_world):  # noqa: F811
    w = prime_world
    SemesterProject.objects.filter(pk=w["semester"].pk).update(status=SemesterProject.Status.CONFIGURATION)
    assert not hod_scope.permits_project(w["hod_a"].user, w["b1"].project)
    assert not hod_scope.permits_semester(w["hod_a"].user, w["semester"])


def test_handover_empties_permitted_batches(prime_world):  # noqa: F811
    w = prime_world
    appt = w["hod_a"]
    assert hod_scope.permitted_batches(appt.user).exists()
    accounts.update_hod_branches(w["admin"], appt, branches=[], expected_owners=accounts.branch_owner_map())
    assert not hod_scope.permitted_batches(appt.user).exists()
    assert not hod_scope.permits_project(appt.user, w["b1"].project)
    assert not hod_scope.permits_student(appt.user, _student("22CS101"))


def test_permits_student_covers_other_branch_members_of_a_shared_batch(prime_world):  # noqa: F811
    w = prime_world
    hod_user = w["hod_a"].user
    assert hod_scope.permits_student(hod_user, _student("22CS101"))
    assert hod_scope.permits_student(hod_user, _student("22EC101"))
    assert not hod_scope.permits_student(hod_user, _student("22ME101"))  # only in the ME Batch
    assert not hod_scope.permits_student(w["head"], _student("22CS101"))


@pytest.mark.django_db
def test_a_user_without_the_hod_role_needs_no_query(prime_world, django_assert_num_queries):  # noqa: F811
    w = prime_world
    head = w["head"]
    head.role_codes()  # roles are cached on the user after the first read
    with django_assert_num_queries(0):
        assert not hod_scope.permits_project(head, w["b1"].project)
