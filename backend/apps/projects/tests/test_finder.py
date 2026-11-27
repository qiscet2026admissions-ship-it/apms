"""Context selector and search within each role's scope (UC-22, BR-274..BR-282)."""

import pytest
from django.urls import reverse

from apps.batches import services as batches
from apps.core import roles
from apps.projects import services
from apps.reviews import scheduling
from apps.years.models import AcademicYear


def enr(o, *rolls):
    return [o.enrollments.get(student__roll_number=r).pk for r in rolls]


@pytest.fixture
def world(section, head, make_faculty, semester):
    """Batch 1 (Kumar: 001-003, 'Smart Irrigation'), Batch 2 (Menon: 004-006); Shah reviews Batch 2."""
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002", "22CS003"), enr(o, "22CS001")[0])
    b2 = batches.create_batch(section["menon"], o, 2, enr(o, "22CS004", "22CS005", "22CS006"), enr(o, "22CS004")[0])
    services.define(section["kumar"], b1.project, {"title": "Smart Irrigation Scheduler"})
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER], full_name="Dr. P. Shah")
    scheduling.assign_reviewer(head, semester.reviews.get(number=1), b2, shah)
    return {"b1": b1, "b2": b2, "shah": shah.user, **section, "head": head, "semester": semester}


def found(client, user, **params):
    client.force_login(user)
    response = client.get(reverse("projects:list"), params)
    assert response.status_code == 200
    return [p.batch.number for p in response.context["projects"]]


@pytest.mark.parametrize(
    ("q", "batches_found"),
    [
        ("22CS005", [2]),  # Roll Number
        ("User 22CS002", [1]),  # student name
        ("Batch 2", [2]),
        ("2", [2]),
        ("irrigation", [1]),  # problem title
        ("EMP1090", [2]),  # Mentor's Employee ID
        ("Shah", [2]),  # Reviewer
        ("nothing like this", []),
    ],
)
def test_head_searches_every_field(client, world, q, batches_found):
    assert found(client, world["head"], q=q) == batches_found


def test_scope_follows_the_role(client, world):
    assert found(client, world["head"]) == [1, 2]
    assert found(client, world["kumar"]) == [1]  # own Batches first
    assert found(client, world["kumar"], show="section") == [1, 2]  # same Section, read only
    assert found(client, world["kumar"], q="22CS005") == [2]
    assert found(client, world["shah"]) == [2]  # assigned Batches only
    assert found(client, world["shah"], q="22CS001") == []
    student = world["students"][0].user
    client.force_login(student)
    assert client.get(reverse("projects:list")).url == reverse("projects:mine")


def test_filters_narrow_by_section(client, world, master):
    head = world["head"]
    assert found(client, head, section=master["sections"]["II"].pk) == [1, 2]
    # A Section or Branch with no Batches this semester is not offered, so the dropdown shows "All" and the list
    # matches it, instead of filtering invisibly to nothing (e.g. a filter left over from another semester).
    assert found(client, head, section=master["sections"]["I"].pk) == [1, 2]
    assert found(client, head, branch=master["ece"].pk) == [1, 2]


def test_archived_years_stay_reachable_for_head_only(client, world):
    year = world["semester"].academic_year
    AcademicYear.objects.filter(pk=year.pk).update(status="ARCHIVED")
    client.force_login(world["head"])
    response = client.get(reverse("projects:list"), {"ay": year.pk})
    assert [p.batch.number for p in response.context["projects"]] == [1, 2]
    assert "is archived" in response.content.decode()
    assert found(client, world["kumar"]) == []  # Mentors work in the active year
    client.force_login(world["head"])
    assert client.get(reverse("rankings:index")).status_code in (200, 302)


def test_head_opens_on_the_first_year_and_all_years_still_works(client, world):
    client.force_login(world["head"])
    response = client.get(reverse("projects:list"))
    ctx = response.context["ctx"]
    first = min(ctx.year_levels, key=lambda y: y.year_number)
    assert ctx.filters["year"] == first.pk
    assert 'id="f-year"' not in response.content.decode()  # one Year this semester: nothing to choose
    every = client.get(reverse("projects:list"), {"year": ""}).context["ctx"]
    assert every.filters["year"] is None
    assert client.get(reverse("projects:list"), {"q": "Batch 2"}).context["ctx"].filters["year"] is None


def test_filter_options_come_from_the_batches_the_user_can_see(client, world, master, make_student, head, semester):
    from apps.batches.models import SectionOffering

    others = [make_student(f"22EC00{n}", branch="ece", section="I") for n in (1, 2, 3)]
    batches.assign_mentor(
        head, semester, master["years"][4], master["ece"], master["sections"]["I"], world["menon"].faculty
    )
    other = SectionOffering.objects.get(branch=master["ece"])
    batches.sync_enrollments(other)
    batches.create_batch(
        world["menon"], other, 1, enr(other, *(s.roll_number for s in others)), enr(other, others[0].roll_number)[0]
    )
    client.force_login(world["head"])
    ctx = client.get(reverse("projects:list")).context["ctx"]
    assert {b.code for b in ctx.branches} == {"CSE", "ECE"}
    assert 'id="f-branch"' in client.get(reverse("projects:list")).content.decode()
    client.force_login(world["kumar"])
    response = client.get(reverse("projects:list"))
    assert {b.code for b in response.context["ctx"].branches} == {"CSE"}
    assert {s.code for s in response.context["ctx"].sections} == {"II"}
    html = response.content.decode()
    assert 'id="f-branch"' not in html
    assert 'id="f-section"' not in html


@pytest.mark.parametrize("query", ["Django", "Test domain", "SensorTag"])
def test_search_matches_project_profile(client, world, query):
    from apps.academics.models import ProjectDomain

    project = world["b1"].project
    project.domain = ProjectDomain.objects.create(code="TESTD1", name="Test domain")
    project.technologies, project.keywords = "Django", "SensorTag"
    project.save()
    assert found(client, world["head"], q=query) == [1]
    assert found(client, world["shah"], q=query) == []
