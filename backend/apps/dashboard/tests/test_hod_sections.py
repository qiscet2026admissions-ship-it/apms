"""HoD Sections plan, task 3: the Sections home, its one Excel, and the old pages gone."""

import io

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from openpyxl import load_workbook

from apps.academics.models import Branch, Section
from apps.audit.models import AuditLog
from apps.batches import services as batches
from apps.batches.tests.test_hod_phase3_scope import prime_world  # noqa: F401  (fixture)
from apps.core import roles
from apps.dashboard import hod_views
from apps.dashboard.tests.hod_fixtures import appoint, cse_hod  # noqa: F401  (fixture)
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.projects.models import MilestoneProgress
from apps.projects.tests.test_deliverable_review_fixes import _progress
from apps.years.models import SemesterProject

pytestmark = pytest.mark.usefixtures("file_root")


def _block(batch):
    MilestoneProgress.objects.filter(pk=_progress(batch).pk).update(submissions_suspended=True)


def _clear(batch, mentor):
    """The fixture's milestones are long past due, so every Batch waits for its Mentor's check: approve them all."""
    from apps.projects import services as projects

    projects.approve_milestones_up_to(mentor, batch.project, _progress(batch, -1))


def _section(code):
    return Section.objects.get_or_create(code=code, defaults={"display_name": f"Section {code}"})[0]


def _offer(head, semester, master, code, faculty, branch="cse", year=4):
    batches.assign_mentor(head, semester, master["years"][year], master[branch], _section(code), faculty)


def _tiles(response):
    return [
        (group["year"].year_number, line["label"], [(t.numeral, t.batches, t.attention) for t in line["tiles"]])
        for group in response.context["groups"]
        for line in group["lines"]
    ]


def test_home_shows_one_tile_per_section_with_red_counts(client, run, semester, master, head, cse_hod):  # noqa: F811
    _offer(head, semester, master, "I", run["kumar"].faculty)  # an empty Section still has its tile
    _clear(run["b2"], run["menon"])  # Batch 1 still waits for Kumar's M1 check
    response = page(client, cse_hod, roles.HOD)
    assert _tiles(response) == [(4, "", [("I", 0, 0), ("II", 2, 1)])]  # one branch: no branch label
    html = response.content.decode()
    assert 'aria-label="IV Year · CSE · Section II, 1 Batch needs attention"' in html
    assert 'aria-label="IV Year · CSE · Section I"' in html
    assert "2 Sections · 1 Batch needs attention" in html
    assert "Red number: Batches needing attention" in html
    section_ii = reverse("dashboard:hod_section", args=[run["o"].pk])
    assert f'href="{section_ii}"' in html


def test_sections_sort_numerically_past_ten(client, run, semester, master, head, cse_hod):  # noqa: F811
    for code in ("XI", "IX", "I", "X", "V"):
        _offer(head, semester, master, code, run["kumar"].faculty)
    response = page(client, cse_hod, roles.HOD)
    (line,) = response.context["groups"][0]["lines"]
    assert [t.numeral for t in line["tiles"]] == ["I", "II", "V", "IX", "X", "XI"]


def test_two_branches_and_prime_get_labelled_lines(client, prime_world):  # noqa: F811
    w = prime_world
    for branch in ("cse", "ece"):
        _offer(w["head"], w["semester"], w["master"], "I", w["shared_mentor"], branch=branch)
    response = page(client, w["hod_a"].user, roles.HOD)
    # The Prime Section counts only the Batches with the HoD's own students: Batch 3 (ME only) is not one.
    assert _tiles(response) == [(4, "CSE", [("I", 0, 0)]), (4, "ECE", [("I", 0, 0)]), (4, "Prime", [("I", 2, 2)])]


def test_a_prime_section_shows_only_to_hods_with_students_in_it(client, prime_world, make_user, make_faculty):  # noqa: F811
    w = prime_world
    me_hod = appoint(make_user, make_faculty, [w["master"]["me"]], "HOD_ME", "EMP6003", "Dr. ME HoD")
    assert _tiles(page(client, me_hod, roles.HOD)) == [(4, "Prime", [("I", 1, 1)])]  # Batch 3 only
    civil = Branch.objects.create(department=w["master"]["me_dept"], code="CIV", name="Civil Engineering")
    civ_hod = appoint(make_user, make_faculty, [civil], "HOD_CIV", "EMP6004", "Dr. Civil HoD")
    response = page(client, civ_hod, roles.HOD)
    assert response.context["groups"] == [] and "No Sections" in response.content.decode()


def test_completed_semester_has_no_red_counts(client, run, semester, cse_hod):  # noqa: F811
    _block(run["b1"])
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    response = page(client, cse_hod, roles.HOD)
    assert _tiles(response) == [(4, "", [("II", 2, 0)])]
    html = response.content.decode()
    assert "need attention" not in html and "Red number" not in html


def _sheet(response):
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/vnd.openxmlformats")
    return [list(row) for row in load_workbook(io.BytesIO(response.content)).active.iter_rows(values_only=True)]


def test_home_excel_has_every_permitted_batch_and_is_audited(client, run, semester, cse_hod):  # noqa: F811
    _block(run["b1"])
    page(client, cse_hod, roles.HOD)
    url = reverse("dashboard:hod_export")
    lines = _sheet(client.get(url, {"semester": semester.pk, "format": "xlsx"}))
    start = lines.index(hod_views.BATCH_HEADERS)
    rows = lines[start + 1 :]
    assert [(r[2], r[3]) for r in rows] == [("Section II", 1), ("Section II", 2)]
    assert rows[0][6].startswith("Blocked")
    entry = AuditLog.objects.get(action_code="hod.export")
    assert entry.new_value["report"] == "sections" and entry.new_value["rows"] == 2
    assert "22CS001" not in str(entry.new_value)
    assert client.get(url, {"format": "print"}).status_code == 404  # Excel only on the home
    html = client.get("/").content.decode()
    assert f'href="{url}?semester={semester.pk}&amp;format=xlsx"' in html


def test_old_hod_links_are_gone(client, run, cse_hod):  # noqa: F811
    page(client, cse_hod, roles.HOD)
    for path in ("/hod/batches/", f"/hod/batches/{run['b1'].pk}/", "/hod/branches/", "/hod/students/"):
        assert client.get(path).status_code == 404, path


def test_other_roles_get_404_on_hod_pages(client, run):  # noqa: F811
    page(client, run["head"], roles.HEAD)
    for url in (
        reverse("dashboard:hod_mentors"),
        reverse("dashboard:hod_export"),
        reverse("dashboard:hod_section", args=[run["o"].pk]),
    ):
        assert client.get(url).status_code == 404, url


def test_home_queries_do_not_grow(client, run, semester, master, head, make_student, cse_hod):  # noqa: F811
    from apps.batches.models import SectionOffering
    from conftest import enrollment_ids

    page(client, cse_hod, roles.HOD)

    def count():
        with CaptureQueriesContext(connection) as ctx:
            assert client.get("/").status_code == 200
        return len(ctx)

    small = count()
    rolls = [f"22CS1{n:02d}" for n in range(1, 7)]
    for roll in rolls:
        make_student(roll, section="I")
    _offer(head, semester, master, "I", run["kumar"].faculty)
    other = SectionOffering.objects.get(semester=semester, section__code="I")
    batches.sync_enrollments(other)
    for n, pair in enumerate((rolls[0:2], rolls[2:4], rolls[4:6]), 1):
        ids = enrollment_ids(other, *pair)
        batches.create_batch(run["kumar"], other, n, ids, ids[0])
    assert count() <= small + 2
