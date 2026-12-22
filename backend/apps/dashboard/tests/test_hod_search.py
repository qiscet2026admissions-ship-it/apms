"""HoD Sections plan, task 6: search within the HoD's own students, Batches and Mentors."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts import services as accounts
from apps.batches.tests.test_hod_phase3_scope import prime_world  # noqa: F401  (fixture)
from apps.core import roles
from apps.dashboard.tests.hod_fixtures import cse_hod  # noqa: F401  (fixture)
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.projects.models import Project

pytestmark = pytest.mark.usefixtures("file_root")
URL = "/hod/search/"


def _found(response):
    ctx = response.context
    return (
        [m.enrollment.student.roll_number for m in ctx["students"]],
        [b.number for b in ctx["batches"]],
        [f.employee_id for f in ctx["mentors"]],
    )


def test_search_finds_own_students_batches_and_mentors_only(client, prime_world):  # noqa: F811
    w = prime_world
    accounts.update_hod_branches(
        w["admin"], w["hod_a"], branches=[w["master"]["cse"]], expected_owners=accounts.branch_owner_map()
    )
    page(client, w["hod_a"].user, roles.HOD)
    # Every test student is named "User <roll>": only this HoD's own are found, never the ECE member of the
    # shared Batch nor an ME student.
    assert _found(client.get(URL, {"q": "user"})) == (["22CS101", "22CS102"], [], [])
    assert _found(client.get(URL, {"q": "Shared"})) == ([], [], ["EMP5001"])
    assert _found(client.get(URL, {"q": "ME Mentor"})) == ([], [], [])  # mentors only Batches outside the scope
    html = client.get(URL, {"q": "22CS101"}).content.decode()
    section = reverse("dashboard:hod_section", args=[w["prime_offering"].pk])
    assert f'href="{section}?batch={w["b1"].pk}#batch-{w["b1"].pk}"' in html


def test_search_by_batch_number_and_title(client, run, semester, cse_hod):  # noqa: F811
    Project.objects.filter(pk=run["b2"].project.pk).update(title="Crop Disease Detection")
    page(client, cse_hod, roles.HOD)
    assert _found(client.get(URL, {"q": "2"})) == ([], [2], [])  # a short number is a Batch number
    assert _found(client.get(URL, {"q": "Batch 1"})) == ([], [1], [])
    assert _found(client.get(URL, {"q": "crop disease"})) == ([], [2], [])
    response = client.get(URL, {"q": "EMP1088"})
    assert _found(response) == ([], [], ["EMP1088"])
    mentor = run["kumar"].faculty
    assert f'href="{reverse("dashboard:hod_mentors")}?semester={semester.pk}#mentor-{mentor.pk}"' in (
        response.content.decode()
    )


def test_search_keeps_the_pages_semester_and_has_its_menu_entry(client, run, semester, cse_hod):  # noqa: F811
    response = page(client, cse_hod, roles.HOD)
    html = response.content.decode()
    assert f'action="{URL}"' in html and f'<input type="hidden" name="semester" value="{semester.pk}">' in html
    response = client.get(URL, {"q": "22CS001", "semester": semester.pk})
    assert [i["label"] for i in response.context["menu"] if i["active"]] == ["Search"]
    assert 'value="22CS001"' in response.content.decode()


def test_odd_queries_are_safe(client, run, cse_hod):  # noqa: F811
    page(client, cse_hod, roles.HOD)
    for q in ("", "   ", "%", "_", "'", '"', "x" * 300, "22CS%"):
        response = client.get(URL, {"q": q})
        assert response.status_code == 200, q
        assert _found(response) == ([], [], []), q


def test_other_roles_cannot_search_here(client, run):  # noqa: F811
    page(client, run["head"], roles.HEAD)
    assert client.get(URL, {"q": "22"}).status_code == 404


def test_search_queries_are_bounded(client, run, cse_hod):  # noqa: F811
    page(client, cse_hod, roles.HOD)
    with CaptureQueriesContext(connection) as small:
        assert len(client.get(URL, {"q": "22CS001"}).context["students"]) == 1
    with CaptureQueriesContext(connection) as large:
        assert len(client.get(URL, {"q": "22CS00"}).context["students"]) == 6
    assert len(large) <= len(small) + 2


def test_the_search_page_has_one_search_box_of_its_own_at_every_width(client, run, semester, cse_hod):  # noqa: F811
    """From the menu on a computer too, the page has a box to type in: its own, not a second one in the top bar."""
    page(client, cse_hod, roles.HOD)
    html = client.get(URL, {"semester": semester.pk}).content.decode()
    assert html.count('role="search"') == 1 and 'class="hod-search"' in html and " autofocus" in html
    html = client.get(URL, {"q": "22CS001", "semester": semester.pk}).content.decode()
    assert html.count('role="search"') == 1 and 'value="22CS001"' in html and " autofocus" not in html
    assert f'<input type="hidden" name="semester" value="{semester.pk}">' in html
