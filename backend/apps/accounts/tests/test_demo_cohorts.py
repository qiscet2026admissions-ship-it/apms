import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.academics.models import Branch, Faculty, Section, Student
from apps.core import roles


@pytest.fixture
def demo(db, settings):
    settings.DEBUG = True
    call_command("create_demo_users", verbosity=0)
    call_command("create_demo_semester", verbosity=0)  # IV CSE Section II: 18 students


def _cohort(branch, section, year=4):
    return Student.objects.filter(
        branch__code=branch, current_section__code=section, current_year__year_number=year, status="ACTIVE"
    )


def test_every_year_branch_and_section_is_filled(client, demo):
    call_command("create_demo_cohorts", per_section=20, verbosity=0)
    assert Branch.objects.count() == 10 and Section.objects.count() == 7  # I–V, plus seeded Prime I and Prime II
    branches = Branch.objects.values_list("code", flat=True)
    for year in (1, 2, 3, 4):
        assert all(_cohort(b, s, year).count() == 20 for b in branches for s in "I II III IV V".split())
        assert {s.term for s in _cohort("CSE", "I", year)} == {1}  # Semester I of every year
    assert _cohort("CSE", "II").filter(roll_number="22CS101").exists()  # existing students kept
    student = Student.objects.get(roll_number="25MEC01")
    assert student.placement == "I Year · Sem I · MECH · Section III"
    assert student.user.role_codes() == {roles.STUDENT} and not student.user.must_change_password
    assert client.login(username="25MEC01", password="Demo@2026")


def test_forty_faculty(client, demo):
    call_command("create_demo_cohorts", per_section=2, verbosity=0)
    group = Faculty.objects.filter(employee_id__startswith="EMP20")
    assert group.count() == 40 and set(group.values_list("status", flat=True)) == {"ACTIVE"}
    assert group.values("department").distinct().count() == 10
    faculty = Faculty.objects.get(employee_id="EMP2040")
    assert faculty.user.role_codes() == {roles.MENTOR, roles.REVIEWER}
    assert client.login(username="EMP2040", password="Demo@2026")
    # Contacts an HoD can use: the reserved .example domain, and 90000 + the ID's digits.
    assert faculty.user.email.endswith("@college.example") and faculty.user.phone == "9000002040"


def test_running_again_adds_nobody(demo):
    call_command("create_demo_cohorts", per_section=5, verbosity=0)
    before = (Student.objects.count(), Faculty.objects.count())
    call_command("create_demo_cohorts", per_section=5, verbosity=0)
    assert (Student.objects.count(), Faculty.objects.count()) == before


def test_refuses_without_debug(db, settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("create_demo_cohorts")
