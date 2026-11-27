import datetime

import pytest
from django.urls import reverse

from apps.academics.models import Student
from apps.achievements import services
from apps.achievements.models import Achievement
from apps.core import roles
from apps.core.navigation import menu_for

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


def test_student_records_a_project_achievement_end_to_end(client, section, batch):
    student = Student.objects.get(roll_number="22CS001")
    client.force_login(student.user)
    assert "No achievements recorded yet." in client.get(reverse("achievements:list")).content.decode()
    page = client.get(reverse("achievements:new"), {"project": batch.project.pk})
    assert page.status_code == 200
    assert page.content.decode().count("checked") >= 3
    assert {s.pk for s in page.context["form"].fields["students"].initial} == {
        s.pk for s in Student.objects.filter(roll_number__in=["22CS001", "22CS002", "22CS003"])
    }
    post = {
        "kind": "OTHER",
        "title": "Hackathon",
        "description": "Won a prize",
        "achieved_on": "2026-09-01",
        "proof_url": "https://x.org/p",
        "students": [s.pk for s in page.context["form"].fields["students"].initial],
    }
    response = client.post(reverse("achievements:new") + f"?project={batch.project.pk}", post)
    a = Achievement.objects.get()
    assert response.status_code == 302
    assert response.url == reverse("achievements:detail", args=[a.pk])
    assert a.status == Achievement.Status.SUBMITTED
    assert a.students.count() == 3
    detail = client.get(response.url)
    assert "Submitted" in detail.content.decode()
    assert "Withdraw" in detail.content.decode()
    assert "Hackathon" in client.get(reverse("achievements:list")).content.decode()


def test_mentor_verifies_from_the_detail_page(client, section, item):
    client.force_login(section["kumar"])
    assert "To verify" in client.get(reverse("achievements:list")).content.decode()
    url = reverse("achievements:detail", args=[item.pk])
    assert "Verify" in client.get(url).content.decode()
    response = client.post(url, {"action": "verify"})
    assert response.status_code == 302
    item.refresh_from_db()
    assert item.status == Achievement.Status.VERIFIED


def test_reject_without_reason_shows_the_error(client, section, item):
    client.force_login(section["kumar"])
    url = reverse("achievements:detail", args=[item.pk])
    response = client.post(url, {"action": "reject", "reason": " "}, follow=True)
    assert "Give a reason for rejecting." in response.content.decode()
    item.refresh_from_db()
    assert item.status == Achievement.Status.SUBMITTED
    client.post(url, {"action": "reject", "reason": "Proof unclear"})
    item.refresh_from_db()
    assert item.status == Achievement.Status.REJECTED


def test_other_students_get_403_on_detail(client, section, item):
    outsider = Student.objects.get(roll_number="22CS005")
    client.force_login(outsider.user)
    assert client.get(reverse("achievements:detail", args=[item.pk])).status_code == 403


def test_student_edits_then_withdraws(client, section, item):
    client.force_login(item.submitted_by)
    edit = reverse("achievements:edit", args=[item.pk])
    assert client.get(edit).status_code == 200
    post = {
        "kind": "OTHER",
        "title": "Renamed",
        "description": "d",
        "achieved_on": "2026-09-01",
        "proof_url": "https://x.org/p",
        "students": [s.pk for s in item.students.all()],
    }
    assert client.post(edit, post).status_code == 302
    item.refresh_from_db()
    assert item.title == "Renamed"
    client.post(reverse("achievements:detail", args=[item.pk]), {"action": "withdraw"})
    assert not Achievement.objects.exists()


def test_admin_list_filters_by_status(client, section, item, admin):
    client.force_login(admin)
    page = client.get(reverse("achievements:list"), {"status": "VERIFIED"})
    assert page.status_code == 200
    assert "Hackathon" not in page.content.decode().split("All achievements")[-1]


def test_nav_has_achievements_for_student_mentor_admin_head(section):
    def labels(role):
        return [m["label"] for m in menu_for(role, "/")]

    for role in (roles.STUDENT, roles.MENTOR, roles.ADMIN, roles.HEAD):
        assert "Achievements" in labels(role)
    assert "Achievements" not in labels(roles.REVIEWER)


def test_detail_shows_edit_only_to_users_the_edit_form_accepts(client, section, item, admin):
    url = reverse("achievements:detail", args=[item.pk])
    edit = reverse("achievements:edit", args=[item.pk])
    client.force_login(item.submitted_by)
    assert edit in client.get(url).content.decode()
    client.force_login(admin)
    page = client.get(url)
    assert edit not in page.content.decode()
    if page.context["can_edit"]:  # whatever the policy grants, the form itself stays the Student's
        assert client.get(edit).status_code == 404


def test_list_is_a_table_with_one_column_per_field(client, item, admin):
    import re

    client.force_login(admin)
    html = client.get(reverse("achievements:list")).content.decode()
    table = html[html.index("All achievements") :]
    head = re.search(r"<thead>(.*?)</thead>", table, re.S).group(1)
    headers = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<th[^>]*>(.*?)</th>", head, re.S)]
    assert headers == [
        "Title",
        "Kind",
        "Students",
        "Year",
        "Branch",
        "Semester",
        "Section",
        "Batch",
        "Mentor",
        "Level",
        "Result",
        "Date",
        "Status",
    ]
    row = re.search(r'<tr class="position-relative">(.*?)</tr>', table, re.S).group(1)
    cells = [
        re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
    ]
    student = Student.objects.get(roll_number="22CS001")
    assert cells[0].startswith("Hackathon") and cells[1] == "Other"
    assert f"{student.user.full_name} 22CS001" in cells[2]
    o, batch = item.project.batch.offering, item.project.batch
    assert cells[3:9] == [
        str(o.year),
        o.branch.code,
        f"{o.semester.academic_year.name} · {o.semester.label}",
        o.section.code,
        str(batch.number),
        batch.mentor_assignment.faculty.user.full_name,
    ]
    assert cells[11] == "01 Sep 2026" and cells[12] == "Awaiting verification"


def test_an_individual_achievement_takes_its_cohort_from_the_students_batch(section, batch, admin):
    from apps.achievements import cohort

    student = Student.objects.get(roll_number="22CS001")
    a = services.submit(student.user, {**DATA, "title": "Olympiad"}, [student])
    [row] = cohort.attach(
        Achievement.objects.filter(pk=a.pk).prefetch_related(
            "students__branch", "students__current_year", "students__current_section"
        )
    )
    o = batch.offering
    assert row.cohort == cohort.Cohort(
        year=str(o.year),
        branch=o.branch.code,
        semester=f"{o.semester.academic_year.name} · {o.semester.label}",
        section=o.section.code,
        mentor=batch.mentor_assignment.faculty.user.full_name,
    )


def test_the_list_takes_a_fixed_number_of_queries(client, section, batch, admin):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    student = Student.objects.get(roll_number="22CS001")

    def count():
        with CaptureQueriesContext(connection) as ctx:
            assert client.get(reverse("achievements:list")).status_code == 200
        return len(ctx)

    client.force_login(admin)
    services.submit(student.user, {**DATA, "title": "One"}, [student], project=batch.project)
    services.submit(student.user, {**DATA, "title": "Two"}, [student])
    count()  # warm-up
    few = count()
    for n in range(5):
        services.submit(student.user, {**DATA, "title": f"P{n}"}, [student], project=batch.project)
        services.submit(student.user, {**DATA, "title": f"S{n}"}, [student])
    assert count() == few


def _titles(client, **query):
    page = client.get(reverse("achievements:list"), query)
    assert page.status_code == 200
    return sorted(a.title for a in page.context["page"].object_list)


@pytest.mark.parametrize("key", ["section", "mentor", "year_level", "semester"])
def test_batch_filters_match_project_and_individual_achievements(client, section, batch, admin, make_faculty, key):
    from apps.academics.models import Section, YearDefinition

    student = Student.objects.get(roll_number="22CS001")
    services.submit(student.user, {**DATA, "title": "Project win"}, [student], project=batch.project)
    services.submit(student.user, {**DATA, "title": "Solo win"}, [student])
    o = batch.offering
    match = {
        "section": o.section_id,
        "mentor": batch.mentor_assignment.faculty_id,
        "year_level": o.year_id,
        "semester": o.semester.semester_no,
    }[key]
    miss = {
        "section": Section.objects.create(code="IX", display_name="Section IX").pk,
        "mentor": make_faculty("EMP9999").pk,
        "year_level": YearDefinition.objects.exclude(pk=o.year_id).first().pk,
        "semester": 3 - o.semester.semester_no,
    }[key]
    client.force_login(admin)
    assert _titles(client, **{key: match}) == ["Project win", "Solo win"]
    assert _titles(client, **{key: miss}) == []


def test_head_sees_the_new_filters_and_junk_values_are_ignored(client, section, batch, head):
    student = Student.objects.get(roll_number="22CS001")
    services.submit(student.user, {**DATA, "title": "Project win"}, [student], project=batch.project)
    client.force_login(head)
    html = client.get(reverse("achievements:list")).content.decode()
    for name in ("year_level", "semester", "section", "mentor"):
        assert f'name="{name}"' in html
    assert batch.mentor_assignment.faculty.user.full_name in html
    assert _titles(client, section="²", mentor="99999999999999999999", semester="x") == ["Project win"]


def test_mentor_options_name_the_department(client, section, batch, head):
    faculty = batch.mentor_assignment.faculty
    client.force_login(head)
    html = client.get(reverse("achievements:list")).content.decode()
    assert f"{faculty.user.full_name} · {faculty.department.code}</option>" in html


def test_detail_links_back_to_the_list_only_for_roles_that_can_open_it(client, review_world):
    w = review_world
    student = Student.objects.get(roll_number="22CS001")
    a = services.submit(student.user, dict(DATA), [student], project=w["b1"].project)
    services.verify(w["kumar"], a)  # a Reviewer reads verified achievements of the Batches they review
    url = reverse("achievements:detail", args=[a.pk])
    client.force_login(w["shah"].user)  # Reviewer only: the list is closed to them
    assert client.get(reverse("achievements:list")).status_code == 403
    html = client.get(url).content.decode()
    assert f'href="{reverse("achievements:list")}"' not in html
    assert f'{reverse("projects:detail", args=[a.project_id])}?tab=achievements' in html
    client.force_login(w["kumar"])
    html = client.get(url).content.decode()
    assert f'href="{reverse("achievements:list")}"' in html
