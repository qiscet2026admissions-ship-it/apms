import datetime
from decimal import Decimal
from io import BytesIO

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.academics.models import Branch, Department, ProjectDomain, Section
from apps.achievements.models import Achievement
from apps.audit.models import AuditLog
from apps.batches import services as batches
from apps.batches.models import Batch, BatchMember, MentorAssignment, SectionOffering, StudentEnrollment
from apps.core import navigation, roles
from apps.dashboard.tests.hod_fixtures import appoint, cse_hod, remove_branches
from apps.evaluations import services as evaluations
from apps.projects.models import MilestoneProgress, Project
from apps.rankings import services as ranking_services
from apps.results.models import ResultRelease
from apps.reviews import services as reviews
from apps.reviews.models import ReviewerAssignment
from apps.years.models import AcademicYear, SemesterProject
from conftest import service_marks

COMMON_SLUGS = ("profile", "trl", "achievements")
ANALYTICS_SLUGS = ("branch", "year", "section", "mentor", "domain", "technology", "project-type")
ALL_SLUGS = COMMON_SLUGS + ANALYTICS_SLUGS


def _url(slug, query=""):
    base = reverse("reports:project_report", args=[slug])
    return f"{base}?{query}" if query else base


def _xlsx(response):
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return load_workbook(BytesIO(response.content))


@pytest.fixture
def report_world(db, master, head, semester, make_student, make_faculty, make_user):
    """Rich multi-branch, multi-year, multi-mentor cohort with a Prime section and reviews."""
    admin = make_user("ADMIN_RPT", roles=[roles.ADMIN])
    dom_ai = ProjectDomain.objects.create(code="RPT_AI", name="AI")
    dom_iot = ProjectDomain.objects.create(code="RPT_IOT", name="IoT")

    # Two mentors share a display name and stay separate by employee id.
    rao1 = make_faculty("EMP5001", full_name="Dr. Rao", roles=(roles.MENTOR, roles.REVIEWER))
    rao2 = make_faculty("EMP5002", full_name="Dr. Rao", roles=(roles.MENTOR,))
    nair = make_faculty("EMP5003", full_name="Dr. Nair", roles=(roles.MENTOR,))
    rev = make_faculty("EMP5004", full_name="Dr. Reviewer", roles=(roles.REVIEWER,))
    dual = make_faculty("EMP5005", full_name="Dr. Dual", roles=(roles.MENTOR, roles.REVIEWER))

    # IV CSE II
    cse_students = [make_student(f"22CS1{n:02d}", year=4, semester=7, section="II", branch="cse") for n in range(1, 7)]
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["II"], rao1)
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["II"], rao2)
    off_cse = SectionOffering.objects.get(semester=semester, year=master["years"][4], branch=master["cse"], section=master["sections"]["II"])
    batches.sync_enrollments(off_cse)
    enr_cse = list(off_cse.enrollments.order_by("student__roll_number"))
    b1 = batches.create_batch(rao1.user, off_cse, 1, [enr_cse[0].pk, enr_cse[1].pk, enr_cse[2].pk], enr_cse[0].pk)
    b2 = batches.create_batch(rao2.user, off_cse, 2, [enr_cse[3].pk, enr_cse[4].pk, enr_cse[5].pk], enr_cse[3].pk)

    # III ECE II (same section label II, different Year and Branch)
    ece_students = [make_student(f"23EC1{n:02d}", year=3, semester=5, section="II", branch="ece") for n in range(1, 3)]
    batches.assign_mentor(head, semester, master["years"][3], master["ece"], master["sections"]["II"], nair)
    off_ece = SectionOffering.objects.get(semester=semester, year=master["years"][3], branch=master["ece"], section=master["sections"]["II"])
    batches.sync_enrollments(off_ece)
    enr_ece = list(off_ece.enrollments.order_by("student__roll_number"))
    b3 = batches.create_batch(nair.user, off_ece, 1, [enr_ece[0].pk, enr_ece[1].pk], enr_ece[0].pk)

    # IV Prime PI (shared CSE + ECE students)
    sec_pi, _ = Section.objects.get_or_create(code="PI", defaults={"display_name": "Prime I"})
    master["sections"]["PI"] = sec_pi
    p_cse = make_student("22CS201", year=4, semester=7, section="PI", branch="cse")
    p_ece = make_student("23EC201", year=4, semester=7, section="PI", branch="ece")
    ma_prime = MentorAssignment.objects.create(
        offering=SectionOffering.objects.create(semester=semester, year=master["years"][4], branch=None, section=sec_pi),
        faculty=dual,
        assigned_by=head,
    )
    e_pcse = StudentEnrollment.objects.create(student=p_cse, offering=ma_prime.offering)
    e_pece = StudentEnrollment.objects.create(student=p_ece, offering=ma_prime.offering)
    b_prime = Batch.objects.create(offering=ma_prime.offering, mentor_assignment=ma_prime, number=1, leader=p_cse)
    BatchMember.objects.create(batch=b_prime, enrollment=e_pcse)
    BatchMember.objects.create(batch=b_prime, enrollment=e_pece)

    # Configure projects
    now = timezone.now()
    p1 = b1.project
    p1.title = "Smart Irrigation"
    p1.domain = dom_ai
    p1.project_type = Project.ProjectType.PRODUCT
    p1.technologies = "Python, python , React"
    p1.current_trl = 5
    p1.trl_updated_at = now
    p1.status = Project.Status.COMPLETED
    p1.save()

    p2 = b2.project
    p2.title = '=HYPERLINK("http://evil.example","Click")'
    p2.domain = dom_iot
    p2.project_type = Project.ProjectType.RESEARCH
    p2.technologies = "React, ESP32"
    p2.current_trl = 1
    p2.trl_updated_at = None  # APMS default TRL 1
    p2.status = Project.Status.INCOMPLETE
    p2.save()

    p3 = b3.project
    p3.title = "Signal Filter"
    p3.domain = None
    p3.project_type = ""
    p3.technologies = ""
    p3.current_trl = 3
    p3.trl_updated_at = now
    p3.status = Project.Status.FINAL_SUBMISSION
    p3.save()

    p_prime = b_prime.project
    p_prime.title = "Campus Microgrid"
    p_prime.domain = dom_ai
    p_prime.project_type = Project.ProjectType.HARDWARE
    p_prime.technologies = "Python"
    p_prime.current_trl = 4
    p_prime.trl_updated_at = now
    p_prime.status = Project.Status.ACTIVE
    p_prime.save()

    # Approve 2 of 3 milestones on p1. The other projects have no progress rows.
    defs = list(semester.milestones.filter(active=True).order_by("sequence_no"))
    for d in defs[:2]:
        MilestoneProgress.objects.create(
            project=p1,
            definition=d,
            status=MilestoneProgress.Status.APPROVED,
            effective_deadline=now,
            approved_by=rao1,
            approved_at=now,
        )

    # Achievements:
    # One verified project paper on p1, shared by 3 students, counts once.
    paper = Achievement.objects.create(
        kind=Achievement.Kind.PAPER,
        scope=Achievement.Scope.PROJECT,
        status=Achievement.Status.VERIFIED,
        project=p1,
        academic_year=semester.academic_year,
        title="Shared Irrigation Paper",
        achieved_on=datetime.date(2026, 10, 1),
        submitted_by=cse_students[0].user,
    )
    paper.students.set(cse_students[:3])
    # - 1 verified PROJECT patent on p1
    Achievement.objects.create(
        kind=Achievement.Kind.PATENT,
        scope=Achievement.Scope.PROJECT,
        status=Achievement.Status.VERIFIED,
        project=p1,
        academic_year=semester.academic_year,
        title="Irrigation Patent",
        achieved_on=datetime.date(2026, 10, 5),
        submitted_by=cse_students[0].user,
    )
    # An unverified competition on p1 is excluded.
    Achievement.objects.create(
        kind=Achievement.Kind.COMPETITION,
        scope=Achievement.Scope.PROJECT,
        status=Achievement.Status.SUBMITTED,
        project=p1,
        academic_year=semester.academic_year,
        title="Pending Comp",
        achieved_on=datetime.date(2026, 10, 6),
        submitted_by=cse_students[0].user,
    )
    # A verified personal achievement is excluded.
    pers = Achievement.objects.create(
        kind=Achievement.Kind.OTHER,
        scope=Achievement.Scope.PERSONAL,
        status=Achievement.Status.VERIFIED,
        academic_year=semester.academic_year,
        title="Personal Award",
        achieved_on=datetime.date(2026, 10, 7),
        submitted_by=cse_students[0].user,
    )
    pers.students.add(cse_students[0])
    # - 1 verified PROJECT competition on p_prime
    Achievement.objects.create(
        kind=Achievement.Kind.COMPETITION,
        scope=Achievement.Scope.PROJECT,
        status=Achievement.Status.VERIFIED,
        project=p_prime,
        academic_year=semester.academic_year,
        title="Grid Hackathon",
        achieved_on=datetime.date(2026, 10, 8),
        submitted_by=p_cse.user,
    )

    # Reviews & assignments:
    from apps.reviews import scheduling

    rev_other = make_faculty("EMP5006", full_name="Dr. Other Rev", roles=(roles.REVIEWER,))
    r1, r2 = list(semester.reviews.order_by("number")[:2])
    reviews.update_settings(
        head,
        r1,
        mentor_score_max=r1.mentor_score_max,
        reviewer_score_max=r1.reviewer_score_max,
        rubric_mode=r1.rubric_mode,
        deadline=datetime.date.today() + datetime.timedelta(days=30),
        expected_trl=None,
    )
    reviews.save_documents(head, r1, [("Slides", True)])
    batches.confirm_formation(rao1.user, off_cse)
    batches.confirm_formation(rao2.user, off_cse)
    batches.confirm_formation(dual.user, ma_prime.offering)
    venue_cse = scheduling.save_venue(head, None, "Lab RPT 1", 60)
    venue_prime = scheduling.save_venue(head, None, "Lab RPT 2", 60)
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    scheduling.save_session(head, r1, off_cse, date=yesterday, start_time=datetime.time(10, 0), venue=venue_cse, batches=[b1, b2])
    scheduling.save_session(head, r1, ma_prime.offering, date=yesterday, start_time=datetime.time(14, 0), venue=venue_prime, batches=[b_prime])
    # rev is assigned to b1 on both reviews and appears once.
    scheduling.assign_reviewer(head, r1, b1, rev)
    ReviewerAssignment.objects.create(review=r2, batch=b1, reviewer=rev, assigned_by=head)
    scheduling.assign_reviewer(head, r1, b2, rev_other)
    scheduling.assign_reviewer(head, r1, b_prime, rev_other)
    # dual reviews b3, which is not the batch dual mentors.
    ReviewerAssignment.objects.create(review=r1, batch=b3, reviewer=dual, assigned_by=head)
    scheduling.publish(head, r1, off_cse)
    scheduling.publish(head, r1, ma_prime.offering)
    r1.refresh_from_db()

    # Release CSE and the Prime offering. ECE stays unreleased.
    ev1 = evaluations.get_or_start(rao1.user, r1, b1, "MENTOR")
    evaluations.submit(rao1.user, ev1, service_marks(ev1), [])
    ev_p = evaluations.get_or_start(dual.user, r1, b_prime, "MENTOR")
    # The CSE Prime student scores full marks. The ECE Prime student scores zero.
    members_by_student = {m.enrollment.student_id: m for m in b_prime.members.select_related("enrollment")}
    m_pcse = members_by_student[p_cse.pk]
    m_pece = members_by_student[p_ece.pk]
    prime_marks = {}
    for sec in ev_p.rubric.sections.all():
        for crit in sec.criteria.all():
            if sec.kind == "INDIVIDUAL":
                prime_marks[(crit.pk, m_pcse.pk)] = crit.max_marks
                prime_marks[(crit.pk, m_pece.pk)] = Decimal("0")
            else:
                prime_marks[(crit.pk, None)] = Decimal("0")
    evaluations.submit(dual.user, ev_p, prime_marks, [])

    ResultRelease.objects.create(review=r1, offering=off_cse, released_by=head)
    ResultRelease.objects.create(review=r1, offering=ma_prime.offering, released_by=head)

    return {
        "admin": admin,
        "head": head,
        "semester": semester,
        "master": master,
        "rao1": rao1,
        "rao2": rao2,
        "nair": nair,
        "rev": rev,
        "dual": dual,
        "student": cse_students[0],
        "p_cse": p_cse,
        "p_ece": p_ece,
        "b1": b1,
        "b2": b2,
        "b3": b3,
        "b_prime": b_prime,
        "off_cse": off_cse,
        "off_ece": off_ece,
        "off_prime": ma_prime.offering,
        "dom_ai": dom_ai,
        "dom_iot": dom_iot,
        "r1": r1,
        "r2": r2,
    }


def test_role_catalogue_and_access_matrix(client, report_world, cse_hod):
    w = report_world

    # Mentor: 3 allowed, 7 denied
    client.force_login(w["rao1"].user)
    session = client.session
    session["active_role"] = roles.MENTOR
    session.save()
    for slug in COMMON_SLUGS:
        assert client.get(_url(slug)).status_code == 200
        assert client.get(_url(slug, "format=xlsx")).status_code == 200
        assert client.get(_url(slug, "format=print")).status_code == 200
    for slug in ANALYTICS_SLUGS:
        assert client.get(_url(slug)).status_code == 403
        assert client.get(_url(slug, "format=xlsx")).status_code == 403
        assert client.get(_url(slug, "format=print")).status_code == 403

    # Reviewer: 3 allowed, 7 denied
    client.force_login(w["rev"].user)
    for slug in COMMON_SLUGS:
        assert client.get(_url(slug)).status_code == 200
    for slug in ANALYTICS_SLUGS:
        assert client.get(_url(slug)).status_code == 403

    # Head, Admin, HoD: all 10 allowed
    for user in (w["head"], w["admin"], cse_hod):
        client.force_login(user)
        for slug in ALL_SLUGS:
            assert client.get(_url(slug)).status_code == 200, f"{user} failed on {slug}"

    # Student: denied on ALL 10
    client.force_login(w["student"].user)
    for slug in ALL_SLUGS:
        assert client.get(_url(slug)).status_code == 403

    # Navigation check: 1 link for 5 roles, 0 for Student
    for role in (roles.ADMIN, roles.HEAD, roles.HOD, roles.MENTOR, roles.REVIEWER):
        labels = [item["label"] for item in navigation.menu_for(role, "/")]
        assert labels.count("Project Reports") == 1, f"{role} nav count wrong: {labels}"
    assert "Project Reports" not in [item["label"] for item in navigation.menu_for(roles.STUDENT, "/")]


def test_mentor_my_batches_vs_my_sections_and_closed_semester(client, report_world):
    w = report_world
    client.force_login(w["rao1"].user)
    session = client.session
    session["active_role"] = roles.MENTOR
    session.save()

    # Default opens on My Batches (only b1)
    resp = client.get(_url("profile"))
    titles = {r[5] for r in resp.context["result"].rows}
    assert titles == {"Smart Irrigation"}

    # Switching to My Sections includes rao2's batch in the same section
    resp_sec = client.get(_url("profile", "scope=sections"))
    titles_sec = {r[5] for r in resp_sec.context["result"].rows}
    assert titles_sec == {"Smart Irrigation", '=HYPERLINK("http://evil.example","Click")'}
    assert "scope=sections" in resp_sec.context["clear_url"]

    # Closed semester: strictly own assigned Batches even if ?scope=sections is passed
    w["semester"].status = SemesterProject.Status.COMPLETED
    w["semester"].save(update_fields=["status"])
    resp_closed = client.get(_url("profile", "scope=sections"))
    assert resp_closed.context["ctx"].closed_semester_clamped is True
    assert resp_closed.context["ctx"].scope_label == "My Batches"
    assert "This semester is closed" in resp_closed.content.decode()
    assert {r[5] for r in resp_closed.context["result"].rows} == {"Smart Irrigation"}


def test_reviewer_deduplicates_across_multiple_reviews(client, report_world):
    w = report_world
    client.force_login(w["rev"].user)
    resp = client.get(_url("profile"))
    assert resp.context["ctx"].scope_label == "Projects assigned to you"
    titles = [r[5] for r in resp.context["result"].rows]
    # b1 is assigned on both reviews and appears once.
    assert titles == ["Smart Irrigation"]


def test_dual_role_switch_isolates_project_sets(client, report_world):
    w = report_world
    client.force_login(w["dual"].user)

    # Mentor mode -> b_prime ("Campus Microgrid")
    session = client.session
    session["active_role"] = roles.MENTOR
    session.save()
    assert [r[5] for r in client.get(_url("profile")).context["result"].rows] == ["Campus Microgrid"]

    # Reviewer mode -> b3 ("Signal Filter")
    session = client.session
    session["active_role"] = roles.REVIEWER
    session.save()
    assert [r[5] for r in client.get(_url("profile")).context["result"].rows] == ["Signal Filter"]


def test_profile_batch_rank_matches_ranking_service_and_stays_global(client, report_world, cse_hod):
    w = report_world
    ranking = ranking_services.compute(w["semester"], "final")
    expected_ranks = {r.batch.pk: r.rank for r in ranking.batches}
    assert w["b1"].pk in expected_ranks
    assert w["b2"].pk not in expected_ranks  # INCOMPLETE
    assert w["b3"].pk not in expected_ranks  # Unreleased

    client.force_login(w["head"])
    rows = {r[5]: r for r in client.get(_url("profile")).context["result"].rows}
    assert rows["Smart Irrigation"][9] == expected_ranks[w["b1"].pk]
    assert rows["Campus Microgrid"][9] == expected_ranks[w["b_prime"].pk]
    assert rows['=HYPERLINK("http://evil.example","Click")'][9] == "Not ranked · Incomplete"
    assert rows["Signal Filter"][9] == "Awaiting release"

    # A section filter keeps the semester-wide batch rank.
    filtered = client.get(_url("profile", f"section={w['off_prime'].section_id}")).context["result"].rows
    assert filtered[0][5] == "Campus Microgrid"
    assert filtered[0][9] == expected_ranks[w["b_prime"].pk]

    # Head of Department sees batch rank for permitted projects and cannot open Rankings.
    client.force_login(cse_hod)
    assert client.get(reverse("rankings:index")).status_code == 403
    assert client.get(reverse("reports:index")).status_code == 403
    hod_rows = {r[5]: r for r in client.get(_url("profile")).context["result"].rows}
    assert set(hod_rows) == {"Smart Irrigation", '=HYPERLINK("http://evil.example","Click")', "Campus Microgrid"}
    assert hod_rows["Smart Irrigation"][9] == expected_ranks[w["b1"].pk]


def test_trl_report_groups_and_flags_default(client, report_world):
    w = report_world
    client.force_login(w["head"])
    resp = client.get(_url("trl"))
    result = resp.context["result"]
    counts = dict(result.trl_summary)
    assert sum(counts.values()) == 4
    assert counts[1] == 1 and counts[3] == 1 and counts[4] == 1 and counts[5] == 1
    assert "Default" in resp.content.decode()
    assert result.headers[-1] == "TRL Note"
    assert [row[result.headers.index("TRL Note")] for row in result.rows].count("Default (not updated)") == 1
    assert "Review target" not in resp.content.decode()

    export = _xlsx(client.get(_url("trl", "format=xlsx")))
    header, *data = export.active.values
    assert export.sheetnames == ["Technology Readiness"]
    assert header == ("Year", "Branch", "Section", "Mentor Name", "Batch No.", "Project Title", "TRL", "TRL Note")
    assert [row[6] for row in data] == [row[6] for row in result.rows]
    trl1_row = next(r for r in data if r[6] == 1)
    assert trl1_row[7] == "Default (not updated)"
    printed = client.get(_url("trl", "format=print")).content.decode()
    assert "TRL 1 — 1 project" in printed
    assert "Default (not updated)" in printed


def test_achievements_reconciliation_and_deduplication(client, report_world):
    w = report_world
    client.force_login(w["head"])
    ach_result = client.get(_url("achievements")).context["result"]
    prof_rows = {r[5]: r for r in client.get(_url("profile")).context["result"].rows}
    ach_rows = {r[5]: r for r in ach_result.rows}

    # Shared paper (3 students) counted ONCE + 1 patent; unverified & personal excluded
    assert ach_rows["Smart Irrigation"][6:] == [1, 1, 0, 0]
    assert prof_rows["Smart Irrigation"][7] == 2
    assert ach_rows["Campus Microgrid"][6:] == [0, 0, 1, 0]
    assert prof_rows["Campus Microgrid"][7] == 1
    # Zero projects have four zeroes
    assert ach_rows["Signal Filter"][6:] == [0, 0, 0, 0]
    assert ach_rows['=HYPERLINK("http://evil.example","Click")'][6:] == [0, 0, 0, 0]
    # Totals row
    assert ach_result.totals_row[6:] == [1, 1, 1, 0]
    ws = _xlsx(client.get(_url("achievements", "format=xlsx"))).active
    assert ws.auto_filter.ref == "A1:J5"
    assert ws["A6"].value == "Total (4 projects)"


def test_performance_reports_12_metrics_prime_and_hod_isolation(client, report_world, cse_hod):
    w = report_world
    client.force_login(w["head"])

    # The Prime project counts once in each branch and once in Overall.
    br_res = client.get(_url("branch")).context["result"]
    br_rows = {r[0]: r for r in br_res.rows}
    assert br_res.overlap_note != ""
    assert br_rows["CSE"][1] == 3  # b1, b2, b_prime
    assert br_rows["ECE"][1] == 2  # b3, b_prime
    assert br_res.totals_row[1] == 4
    # ECE marks are only the ECE Prime student's zero.
    assert br_rows["ECE"][7] == "0.0%"
    # Milestone completion uses the 3 active definitions, including projects with no progress rows.
    assert br_res.totals_row[5] == "16.7%"  # 2 approved / (4 * 3 = 12)
    # Incomplete counts only the Incomplete status.
    assert br_res.totals_row[4] == 1
    # Projects with achievements: 2 of 4 = 50.0%
    assert br_res.totals_row[12] == "50.0%"
    assert br_res.headers[7] == "Average released marks"
    year_res = client.get(_url("year")).context["result"]
    assert year_res.totals_row[1:] == br_res.totals_row[1:]
    assert sum(span for _, span in year_res.header_groups) == len(year_res.headers)
    printed = client.get(_url("branch", "format=print")).content.decode()
    assert '<th scope="col" class="print-number">Average released marks</th>' in printed
    assert '<th scope="row">CSE</th>' in printed
    assert '<th scope="row">Overall (distinct)</th>' in printed
    assert br_res.overlap_note in printed
    screen = client.get(_url("profile")).content.decode()
    assert 'form.removeAttribute("target")' in screen
    assert 'input.name = "format"' not in screen

    # The two Dr. Rao mentors stay separate.
    m_rows = {r[0]: r for r in client.get(_url("mentor")).context["result"].rows}
    assert "Dr. Rao (EMP5001)" in m_rows and "Dr. Rao (EMP5002)" in m_rows

    # Section-wise: same section label II distinguished by Year and Branch
    s_rows = {r[0]: r for r in client.get(_url("section")).context["result"].rows}
    assert "IV · CSE · II" in s_rows and "III · ECE · II" in s_rows

    # A CSE Head of Department does not see the other branch.
    client.force_login(cse_hod)
    hod_br = client.get(_url("branch")).context["result"]
    hod_br_rows = {r[0]: r for r in hod_br.rows}
    assert list(hod_br_rows.keys()) == ["CSE"]
    assert "ECE" not in client.get(_url("profile")).content.decode()
    assert hod_br_rows["CSE"][7] != "0.0%"

    # HoD unauthorised branch/semester/ay rejected with 403
    assert client.get(_url("branch", f"branch={w['master']['ece'].pk}")).status_code == 403
    other_ay = AcademicYear.objects.create(name="2025–26", start_year=2025, end_year=2026, status=AcademicYear.Status.ARCHIVED, created_by=w["head"])
    assert client.get(_url("branch", f"ay={other_ay.pk}")).status_code == 403

    # HoD export auditing (xlsx + print)
    before = AuditLog.objects.filter(action_code="hod.export").count()
    assert client.get(_url("profile", "format=xlsx")).status_code == 200
    assert client.get(_url("branch", "format=print")).status_code == 200
    after = AuditLog.objects.filter(action_code="hod.export").count()
    assert after == before + 2
    latest = AuditLog.objects.filter(action_code="hod.export").order_by("-pk").first()
    assert latest.new_value["report"] == "project.branch"
    assert latest.new_value["format"] == "print"
    assert "Smart Irrigation" not in str(latest.new_value)  # never stores row data

    # Revoking HoD branches removes access on next request
    remove_branches(cse_hod)
    assert client.get(_url("profile")).status_code == 403


def test_analysis_reports_overlap_and_not_set(client, report_world):
    w = report_world
    client.force_login(w["head"])

    # Technology: Python (2/4 = 50%), React (2/4 = 50%), ESP32 (1/4 = 25%), Not set (1/4 = 25%)
    tech_res = client.get(_url("technology")).context["result"]
    tech_rows = {r[0]: r for r in tech_res.rows}
    assert tech_rows["Python"][1] == 2 and tech_rows["Python"][2] == "50.0%"
    assert tech_rows["React"][1] == 2 and tech_rows["React"][2] == "50.0%"
    assert tech_rows["Not set"][1] == 1 and tech_rows["Not set"][2] == "25.0%"
    assert tech_res.totals_row[1] == 4 and tech_res.totals_row[2] == "100.0%"
    assert "multiple technologies" in tech_res.overlap_note

    # Domain: AI (2), IoT (1), Not set (1)
    dom_rows = {r[0]: r for r in client.get(_url("domain")).context["result"].rows}
    assert dom_rows["AI"][1] == 2 and dom_rows["IoT"][1] == 1 and dom_rows["Not set"][1] == 1

    # Project Type: missing grouped under Not set
    type_rows = {r[0]: r for r in client.get(_url("project-type")).context["result"].rows}
    assert type_rows["Product / Prototype"][1] == 1 and type_rows["Not set"][1] == 1


def test_shared_filters_excel_formula_safety_and_query_count(client, report_world):
    w = report_world
    client.force_login(w["head"])

    # Filters: achievements=with, trl=5, q=irrigation, type=PRODUCT, domain=dom_ai, status=COMPLETED
    q = f"achievements=with&trl=5&q=irrigation&type=PRODUCT&domain={w['dom_ai'].pk}&status=COMPLETED"
    resp = client.get(_url("profile", q))
    assert [r[5] for r in resp.context["result"].rows] == ["Smart Irrigation"]

    # Report switcher preserves querystring
    html = resp.content.decode()
    assert f'/reports/project/achievements/?' in html and "achievements=with" in html
    assert "More filters" in html
    assert "Report notes" not in html

    export = _xlsx(client.get(_url("profile", f"{q}&format=xlsx")))
    assert export.sheetnames == ["Project Profile"]
    assert export.properties.title == "Project Profile"
    ctx = resp.context["ctx"]
    assert export.properties.description.splitlines() == [
        f"Period — {ctx.period_label}",
        f"Scope — {ctx.scope_label}",
        f"Filters — {ctx.filters_label}",
    ]
    assert tuple(export.active.values)[1][5] == "Smart Irrigation"

    printed = client.get(_url("profile", f"{q}&format=print")).content.decode()
    assert "print-notes" not in printed
    assert "<dt>Filters</dt>" in printed
    assert "Smart Irrigation" in printed

    # The data begins at row one and user-supplied titles remain text.
    ws = _xlsx(client.get(_url("profile", "format=xlsx"))).active
    assert ws["F1"].value == "Project Title"
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:K5"
    evil_cell = next(
        row[5] for row in ws.iter_rows(min_row=2) if row[5].value and "HYPERLINK" in str(row[5].value)
    )
    assert evil_cell.data_type == "s"

    # Fixed query count check (no N+1 per Batch)
    def count_queries(slug):
        with CaptureQueriesContext(connection) as ctx:
            assert client.get(_url(slug)).status_code == 200
        return len(ctx)

    before_counts = {slug: count_queries(slug) for slug in ("profile", "trl", "achievements", "branch", "technology")}
    for num in range(10, 16):
        extra = Batch.objects.create(offering=w["off_cse"], mentor_assignment=w["b1"].mentor_assignment, number=num)
        extra.project.title = f"Extra {num}"
        extra.project.technologies = "Python, Django"
        extra.project.current_trl = 2
        extra.project.save()
    after_counts = {slug: count_queries(slug) for slug in ("profile", "trl", "achievements", "branch", "technology")}
    assert after_counts == before_counts


def test_hod_branch_checkboxes_keep_a_subset(client, report_world, make_user, make_faculty):
    w = report_world
    electrical = Department.objects.create(code="EEE", name="Electrical")
    third = Branch.objects.create(department=electrical, code="EEE", name="Electrical")
    user = appoint(
        make_user,
        make_faculty,
        [w["master"]["cse"], w["master"]["ece"], third],
        "HOD_THREE",
        "EMP6003",
        "Dr. Three",
    )
    client.force_login(user)
    cse = w["master"]["cse"].pk
    ece = w["master"]["ece"].pk
    response = client.get(_url("profile", f"branch={cse}&branch={ece}"))
    assert response.status_code == 200
    page = response.content.decode()
    assert f'value="{cse}" checked' in page
    assert f'value="{ece}" checked' in page
    assert page.count('name="branch"') >= 2
    assert response.context["ctx"].hod.all_branches_selected is False
