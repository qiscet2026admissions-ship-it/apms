"""HoD Sections plan, task 4: a Section's Mentors, Batches and students, and its Excel and print."""

import io
import re

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.accounts import services as accounts
from apps.audit.models import AuditLog
from apps.batches import services as batches
from apps.batches.models import MentorAssignment, SectionOffering
from apps.batches.tests.test_hod_phase3_scope import prime_world  # noqa: F401  (fixture)
from apps.core import roles
from apps.dashboard import hod_views
from apps.dashboard.tests.hod_fixtures import cse_hod, ece_hod  # noqa: F401  (fixtures)
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.dashboard.tests.test_hod_sections import _clear, _offer
from apps.projects.models import ProgressAttendance, ProgressLog, Project
from apps.years.models import SemesterProject

pytestmark = pytest.mark.usefixtures("file_root")


def _url(offering, **params):
    url = reverse("dashboard:hod_section", args=[offering.pk])
    return f"{url}?{'&'.join(f'{k}={v}' for k, v in params.items())}" if params else url


def _groups(response):
    return [
        (g["mentor"].employee_id if g["mentor"] else None, [r.batch.number for r in g["rows"]])
        for g in response.context["groups"]
    ]


def _student(batch, roll):
    return batch.members.get(enrollment__student__roll_number=roll).enrollment.student


def test_section_page_groups_batches_under_mentors_with_contacts(client, run, cse_hod):  # noqa: F811
    kumar, menon = run["kumar"], run["menon"]
    kumar.phone, kumar.email = "+91 98450 12345", "kumar@example.edu"
    kumar.save(update_fields=["phone", "email"])
    menon.phone, menon.email = "", ""
    menon.save(update_fields=["phone", "email"])
    _clear(run["b1"], kumar)  # Kumar's Batch is through; Menon's still waits for the M1 check
    page(client, cse_hod, roles.HOD)
    response = client.get(_url(run["o"]))
    assert response.status_code == 200
    assert _groups(response) == [("EMP1090", [2]), ("EMP1088", [1])]  # attention first, then by name
    html = response.content.decode()
    assert '<h1 class="page-title">IV Year · CSE · Section II</h1>' in html
    assert "2 Batches · 6 students · 1 needs attention" in html
    assert 'href="tel:+91 98450 12345"' in html and 'href="mailto:kumar@example.edu"' in html
    assert "No phone or email recorded" in html
    assert 'id="mentor-' in html and "Awaiting Mentor decision" in html


def test_opening_a_batch_lists_its_students_with_attendance(client, run, cse_hod):  # noqa: F811
    b1 = run["b1"]
    absent = _student(b1, "22CS001")
    mentor = run["kumar"].faculty
    log = ProgressLog.objects.create(project=b1.project, mentor=mentor, work_completed="x", pending_work="y")
    ProgressAttendance.objects.create(log=log, student=absent, present=False)
    gone = ProgressLog.objects.create(
        project=b1.project, mentor=mentor, work_completed="x", pending_work="y", withdrawn_at=timezone.now()
    )
    ProgressAttendance.objects.create(log=gone, student=absent, present=True)
    page(client, cse_hod, roles.HOD)
    response = client.get(_url(run["o"], batch=b1.pk))
    html = response.content.decode()
    assert re.search(rf'<details class="hod-batch" id="batch-{b1.pk}" open>', html)
    rows = {row["student"].roll_number: row for row in response.context["students"][b1.pk]}
    assert (rows["22CS001"]["present"], rows["22CS001"]["recorded"]) == (0, 1)
    assert rows["22CS002"]["recorded"] == 0
    assert '<td class="hod-att hod-low">0 of 1</td>' in html  # below 75%: red
    assert "No records" in html and "Leader" in html
    assert f'href="{reverse("projects:detail", args=[b1.project.pk])}"' in html and "Open project ›" in html


def test_batch_query_param_opens_that_batch_only_when_it_belongs(client, run, cse_hod):  # noqa: F811
    page(client, cse_hod, roles.HOD)
    html = client.get(_url(run["o"], batch=run["b2"].pk)).content.decode()
    assert html.count(" open>") == 1 and f'id="batch-{run["b2"].pk}" open>' in html
    for value in ("999999", "abc", "-1", ""):
        response = client.get(_url(run["o"], batch=value))
        assert response.status_code == 200, value
        assert " open>" not in response.content.decode(), value


def test_prime_section_lists_only_permitted_batches_and_own_students(client, prime_world):  # noqa: F811
    w = prime_world
    hod_user = w["hod_a"].user
    page(client, hod_user, roles.HOD)
    response = client.get(_url(w["prime_offering"]))
    assert _groups(response) == [("EMP5001", [1, 2])]  # Batch 3 (ME only) and its Mentor are not shown
    accounts.update_hod_branches(
        w["admin"], w["hod_a"], branches=[w["master"]["cse"]], expected_owners=accounts.branch_owner_map()
    )
    response = client.get(_url(w["prime_offering"]))
    assert _groups(response) == [("EMP5001", [1])]
    rolls = [row["student"].roll_number for row in response.context["students"][w["b1"].pk]]
    assert rolls == ["22CS101", "22CS102"]  # the ECE member of the shared Batch is not this HoD's
    assert "22EC101" not in response.content.decode()


def test_no_mentor_group_and_no_project_link(client, run, cse_hod):  # noqa: F811
    MentorAssignment.objects.filter(pk=run["b2"].mentor_assignment_id).update(active=False)
    Project.objects.filter(pk=run["b1"].project.pk).delete()
    page(client, cse_hod, roles.HOD)
    response = client.get(_url(run["o"]))
    assert _groups(response) == [("EMP1088", [1]), (None, [2])]
    html = response.content.decode()
    assert "No Mentor assigned" in html
    assert html.count("Open project ›") == 1  # Batch 2 only: Batch 1 has no project record


def test_out_of_scope_section_is_refused(client, run, ece_hod):  # noqa: F811
    page(client, ece_hod, roles.HOD)
    assert client.get(_url(run["o"])).status_code == 403
    assert client.get(reverse("dashboard:hod_section", args=[999999])).status_code == 404


def test_back_link_keeps_the_semester(client, run, semester, cse_hod):  # noqa: F811
    page(client, cse_hod, roles.HOD)
    html = client.get(_url(run["o"])).content.decode()
    assert f'<a href="/?semester={semester.pk}">‹ Dashboard</a>' in html


def test_empty_section_says_no_batches_yet(client, run, semester, master, head, cse_hod):  # noqa: F811
    _offer(head, semester, master, "I", run["kumar"].faculty)
    empty = SectionOffering.objects.get(semester=semester, section__code="I")
    batches.sync_enrollments(empty)  # 22CS091 is enrolled here, in no Batch
    page(client, cse_hod, roles.HOD)
    response = client.get(_url(empty, batch=run["b1"].pk))  # a Batch from another Section opens nothing
    html = response.content.decode()
    assert response.status_code == 200 and "No Batches yet" in html
    assert "22CS091" not in html and " open>" not in html


def test_completed_semester_shows_states_without_reasons(client, run, semester, cse_hod):  # noqa: F811
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    page(client, cse_hod, roles.HOD)
    response = client.get(_url(run["o"]))
    html = response.content.decode()
    assert response.status_code == 200
    assert "Awaiting Mentor decision" not in html and "need attention" not in html
    assert all(not r.reasons for g in response.context["groups"] for r in g["rows"])


def _sheet(response):
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/vnd.openxmlformats")
    return [list(row) for row in load_workbook(io.BytesIO(response.content)).active.iter_rows(values_only=True)]


def test_section_excel_and_print_rows_and_audit(client, run, cse_hod):  # noqa: F811
    ProgressLog.objects.create(
        project=run["b1"].project, mentor=run["kumar"].faculty, work_completed="SECRET-NOTE", pending_work="y"
    )
    page(client, cse_hod, roles.HOD)
    lines = _sheet(client.get(_url(run["o"], format="xlsx")))
    start = lines.index(hod_views.SECTION_HEADERS)
    rows = lines[start + 1 :]
    assert [r[5] for r in rows] == ["22CS001", "22CS002", "22CS003", "22CS004", "22CS005", "22CS006"]
    assert rows[0][2] == 1 and rows[0][7] == "Yes" and not rows[1][7]  # an empty cell reads back as None
    flat = " ".join(str(c) for row in lines for c in row if c is not None)
    assert "IV Year · CSE · Section II" in flat and "SECRET-NOTE" not in flat
    entry = AuditLog.objects.get(action_code="hod.export")
    assert entry.new_value["report"] == "section" and entry.new_value["offering"] == run["o"].pk
    assert "22CS001" not in str(entry.new_value)
    printed = client.get(_url(run["o"], format="print"))
    html = printed.content.decode()
    assert printed.status_code == 200 and "Print / Save as PDF" in html
    assert "Batch 1 · No title yet · User EMP1088" in html  # grouped by Batch and Mentor
    assert html.count("<td>22CS00") == 6  # one row per student (test names repeat the roll number)
    assert f'href="{_url(run["o"])}?semester=' in html  # back to the Section page


def test_section_page_queries_do_not_grow_with_batches(client, section, batch, make_student, cse_hod):  # noqa: F811
    from conftest import enrollment_ids

    offering = section["offering"]  # no review has begun, so Batches can still be formed
    page(client, cse_hod, roles.HOD)
    url = _url(offering)

    def count():
        with CaptureQueriesContext(connection) as ctx:
            assert client.get(url).status_code == 200
        return len(ctx)

    small = count()
    rolls = [f"22CS0{n}" for n in range(70, 76)]
    for roll in rolls:
        make_student(roll)
    batches.sync_enrollments(offering)
    for n, pair in enumerate((rolls[0:2], rolls[2:4], rolls[4:6]), 2):
        ids = enrollment_ids(offering, *pair)
        batches.create_batch(section["kumar"], offering, n, ids, ids[0])
    assert count() <= small + 2
