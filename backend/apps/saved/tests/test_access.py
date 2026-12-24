import pytest

from apps.batches.models import SectionOffering
from apps.core.permissions import can
from apps.dashboard.tests.hod_fixtures import remove_branches
from apps.projects.models import Project
from apps.saved import access
from apps.saved.models import Bookmark, Shortlist, ShortlistPerson

EVERYONE = {
    "owner", "admin", "head", "cse_staff", "ece_staff", "cse_hod", "ece_hod",
    "picked_staff", "cse_student", "ece_student", "picked_student",
}  # fmt: skip
STAFF = {name for name in EVERYONE if "student" not in name}


def fresh(project):
    return Project.objects.get(pk=project.pk)


def test_closed_semester_keeps_the_title_line_but_not_the_page(people, project, close_semester):
    close_semester()
    student, project = people.cse_student, fresh(project)
    assert project in access.listed_projects(student)
    assert access.openable(student, [project]) == set()
    assert not access.may_save(student, project)


def test_open_semester_title_can_be_saved_without_opening_the_project(people, project):
    assert access.openable(people.cse_student, [project]) == set()
    assert access.may_save(people.cse_student, project)


def test_a_bookmark_from_a_closed_semester_can_still_be_shortlisted(people, project, close_semester):
    Bookmark.objects.create(user=people.ece_staff, project=project)
    close_semester()
    assert access.may_save(people.ece_staff, fresh(project))
    assert not access.may_save(people.picked_staff, fresh(project))


def test_hod_sees_only_their_branches_and_loses_them_on_handover(people, project):
    assert project in access.listed_projects(people.cse_hod)
    assert project not in access.listed_projects(people.ece_hod)
    assert access.openable(people.cse_hod, [project]) == {project.pk}
    remove_branches(people.cse_hod)
    assert not access.listed_projects(type(people.cse_hod).objects.get(pk=people.cse_hod.pk)).exists()


def test_hod_sees_a_prime_batch_with_a_student_of_their_branch_once(people, project):
    SectionOffering.objects.filter(pk=project.batch.offering_id).update(branch=None)
    assert list(access.listed_projects(people.cse_hod)) == [project]  # three CSE members, one row
    assert project not in access.listed_projects(people.ece_hod)


def test_only_staff_may_create_shortlists(people):
    allowed = {name for name in EVERYONE if access.may_create_shortlist(getattr(people, name))}
    assert allowed == STAFF


@pytest.mark.parametrize(
    ("sharing", "students", "seen_by"),
    [
        ("PRIVATE", False, {"owner"}),
        ("INSTITUTION", False, STAFF),
        ("INSTITUTION", True, EVERYONE),
        ("DEPARTMENT", False, {"owner", "admin", "head", "cse_staff", "cse_hod"}),
        (
            "DEPARTMENT",
            True,
            {"owner", "admin", "head", "cse_staff", "cse_hod", "cse_student", "picked_student"},
        ),
        ("PEOPLE", False, {"owner", "picked_staff"}),
        ("PEOPLE", True, {"owner", "picked_staff", "picked_student"}),
    ],
)
def test_who_sees_a_shortlist(people, master, sharing, students, seen_by):
    shortlist = Shortlist.objects.create(
        owner=people.owner,
        name="Exhibition",
        sharing=sharing,
        students=students,
        department=master["cse_dept"] if sharing == "DEPARTMENT" else None,
    )
    for user in (people.picked_staff, people.picked_student):
        ShortlistPerson.objects.create(shortlist=shortlist, user=user)
    seen = {name for name in EVERYONE if shortlist in access.visible_shortlists(getattr(people, name))}
    # Being listed only counts while the shortlist is shared with selected people.
    assert seen == seen_by


@pytest.mark.parametrize("closed", [False, True])
def test_openable_agrees_with_the_project_page(people, project, close_semester, closed):
    if closed:
        close_semester()
    project = fresh(project)
    for name in EVERYONE:
        user = getattr(people, name)
        assert (project.pk in access.openable(user, [project])) == can(user, "project.view", project), name
