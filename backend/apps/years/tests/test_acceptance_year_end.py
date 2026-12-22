"""Acceptance: the end of a semester and of the year, driven through the pages.

13. Check Rankings and Reports, complete Semester I and start Semester II (set up like
    step 2), complete Semester II and archive the year.

Semester I is brought to its end with the demo commands: four Batches, Reviews 1–3
evaluated and released, every project completed.
"""

import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.academics.models import Student
from apps.accounts.models import User
from apps.batches import services as batches
from apps.batches.models import MentorAssignment, SectionOffering
from apps.core import roles
from apps.projects.models import Project
from apps.years.models import AcademicYear

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _text(response):
    return response.content.decode()


@pytest.fixture
def ended(db, settings, client):
    """Semester I with every review released and every project completed; the Head signed in."""
    settings.DEBUG = True
    call_command("create_demo_users", verbosity=0)
    call_command("create_demo_semester", verbosity=0)
    offering = SectionOffering.objects.get()
    batches.sync_enrollments(offering)
    mentor = User.objects.get(login_id="EMP1021F")
    ids = list(offering.enrollments.order_by("student__roll_number").values_list("pk", flat=True))
    for number, chunk in enumerate((ids[:4], ids[4:9], ids[9:13], ids[13:]), start=1):
        batches.create_batch(mentor, offering, number, chunk, chunk[0])
    call_command("create_demo_results", verbosity=0)
    settings.DEBUG = False
    head = User.objects.get(login_id="EMP1021")
    client.force_login(head)
    year = AcademicYear.objects.get()
    return {
        "head": head,
        "year": year,
        "one": year.semesters.get(semester_no=1),
        "two": year.semesters.get(semester_no=2),
        "offering": offering,
    }


def _action(client, year, action):
    return client.post(reverse("years:action", args=[year.pk]), {"action": action}, follow=True)


def _close(client, semester):
    url = reverse("years:closure", args=[semester.pk])
    return client.post(url, {"confirm": "yes", "confirm_warnings": "yes"}, follow=True)


def _login(client, login_id):
    client.force_login(User.objects.get(login_id=login_id))


# ------------------------------------------------------------------- rankings


def test_head_sees_student_and_batch_rankings_with_the_formula(client, ended):
    page = client.get(reverse("rankings:index"))
    assert page.status_code == 200
    students = page.context["rows"]
    assert len(students) == 18 and [r.rank for r in students][:1] == [1]
    assert page.context["formula"]  # how the final score is made
    batch_rows = client.get(reverse("rankings:index") + "?kind=batch").context["rows"]
    assert sorted(r.batch.number for r in batch_rows) == [1, 2, 3, 4]


def test_ranking_per_review_and_filters_keep_the_overall_rank(client, ended):
    url = reverse("rankings:index")
    assert client.get(url + "?stage=1").status_code == 200
    everyone = {r.student.roll_number: r.rank for r in client.get(url).context["rows"]}
    query = f"?section={ended['offering'].section_id}&q=22CS10"
    narrowed = client.get(url + query).context["rows"]
    assert narrowed and all(everyone[r.student.roll_number] == r.rank for r in narrowed)


def test_head_exports_rankings(client, ended):
    response = client.get(reverse("rankings:index") + "?export=xlsx")
    assert response["Content-Type"] == XLSX
    assert client.get(reverse("rankings:index") + "?export=print").status_code == 200


def test_students_and_mentors_see_rankings_but_not_the_formula_or_export(client, ended):
    for login_id in ("22CS101", "EMP1088"):
        _login(client, login_id)
        page = client.get(reverse("rankings:index"))
        assert page.status_code == 200 and not page.context["formula"] and not page.context["may_export"]
        assert client.get(reverse("rankings:index") + "?export=xlsx").status_code == 403


# -------------------------------------------------------------------- reports


def test_head_opens_every_semester_report(client, ended):
    one = ended["one"]
    assert client.get(reverse("reports:index")).status_code == 200
    page = _text(client.get(reverse("reports:projects", args=[one.pk])))
    for title in (
        "Resume Screening Assistant",
        "Face-Recognition Attendance Kiosk",
        "Hostel Complaint Management App",
        "Fake News Detection: Comparing NLP Models",
    ):
        assert title in page
    assert client.get(reverse("reports:projects", args=[one.pk]) + "?format=xlsx")["Content-Type"] == XLSX
    for review in one.reviews.all():
        assert client.get(reverse("reports:review", args=[review.pk])).status_code == 200
    assert client.get(reverse("reports:progress", args=[one.pk])).status_code == 200


def test_reports_narrow_to_a_section(client, ended):
    o = ended["offering"]
    url = reverse("reports:projects", args=[ended["one"].pk])
    page = _text(client.get(url + f"?year={o.year_id}&branch={o.branch_id}&section={o.section_id}"))
    assert "Fake News Detection: Comparing NLP Models" in page


def test_user_lists_are_for_the_admin_and_reports_not_for_mentors(client, ended):
    assert client.get(reverse("reports:users", args=["students"])).status_code == 403
    _login(client, "EMP0001")
    assert client.get(reverse("reports:users", args=["students"])).status_code == 200
    _login(client, "EMP1088")
    assert client.get(reverse("reports:index")).status_code == 403


# ---------------------------------------------------------- Semester I → II


def test_semester_one_cannot_end_with_unfinished_work(client, ended):
    Project.objects.filter(batch__number=4).update(status="IN_PROGRESS")
    page = _text(client.get(reverse("years:detail", args=[ended["year"].pk])))
    assert "1 project is still open." in page
    assert "Semester I is not complete: 1 project is still open." in _text(_close(client, ended["one"]))
    assert "Close Semester I before starting Semester II." in _text(_action(client, ended["year"], "start_two"))
    ended["one"].refresh_from_db()
    assert ended["one"].status == "ACTIVE"


def test_head_copies_semester_one_settings_to_semester_two(client, ended):
    one, two = ended["one"], ended["two"]
    page = _text(_action(client, ended["year"], "copy_settings"))
    assert "Semester I settings copied to Semester II. Check the dates." in page
    assert two.milestones.count() == one.milestones.count()
    assert two.checklist_items.count() == one.checklist_items.count()
    assert two.reviews.count() == 3 and two.ranking.review_weight == one.ranking.review_weight
    assert "already has settings" in _text(_action(client, ended["year"], "copy_settings"))


def test_head_completes_semester_one_and_starts_semester_two(client, ended):
    one, two = ended["one"], ended["two"]
    page = _text(client.get(reverse("years:detail", args=[ended["year"].pk])))
    assert "Semester Closure" in page and 'value="start_two"' not in page
    assert "Semester I is closed." in _text(_close(client, one))
    two.refresh_from_db()
    assert two.status == "CONFIGURATION"
    page = _text(_action(client, ended["year"], "start_two"))
    assert "Semester II is active" in page
    one.refresh_from_db()
    two.refresh_from_db()
    assert (one.status, two.status) == ("COMPLETED", "ACTIVE")
    # The same Mentors carry forward to the same Section.
    carried = MentorAssignment.objects.filter(offering__semester=two, active=True)
    assert set(carried.values_list("faculty__employee_id", flat=True)) == {"EMP1088", "EMP1021F"}
    # Semester I is now read-only.
    ranking = client.post(
        reverse("years:semester", args=[one.pk, "ranking"]),
        {"review_weight": 50, "trl_weight": 30, "milestone_weight": 20},
        follow=True,
    )
    assert "can no longer be changed" in _text(ranking)
    one.ranking.refresh_from_db()
    assert one.ranking.review_weight == 60


def test_semester_two_is_set_up_while_active(client, ended):
    _close(client, ended["one"])
    _action(client, ended["year"], "start_two")
    two = ended["two"]
    assert "Semester II setup is not finished" in _text(client.get(reverse("dashboard:home")))
    assert client.get(reverse("years:semester_setup")).url == reverse("years:semester", args=[two.pk, "milestones"])
    _action(client, ended["year"], "copy_settings")
    assert two.reviews.count() == 3
    page = client.post(
        reverse("years:semester", args=[two.pk, "ranking"]),
        {"review_weight": 50, "trl_weight": 30, "milestone_weight": 20},
        follow=True,
    )
    assert "Ranking settings saved." in _text(page)


def test_admin_promotes_students_into_semester_two_batches(client, ended):
    _close(client, ended["one"])
    _action(client, ended["year"], "start_two")
    students = Student.objects.filter(current_semester_no=7)
    _login(client, "EMP0001")
    page = client.post(reverse("academics:promotion"), {"students": [s.pk for s in students]}, follow=True)
    assert f"{students.count()} promoted." in _text(page)
    assert set(Student.objects.filter(status="ACTIVE").values_list("current_semester_no", flat=True)) == {8}

    _login(client, "EMP1088")
    offering = SectionOffering.objects.get(semester=ended["two"])
    page = _text(client.get(reverse("batches:board", args=[offering.pk])))
    assert "22CS116" in page and offering.student_semester_no == 8


def test_head_cannot_promote(client, ended):
    assert client.get(reverse("academics:promotion")).status_code == 403


# ------------------------------------------------------- end of the year


def test_archive_waits_for_semester_two(client, ended):
    _close(client, ended["one"])
    _action(client, ended["year"], "start_two")
    page = _text(_action(client, ended["year"], "archive"))
    assert "Cannot archive yet: Semester II is not completed." in page
    ended["year"].refresh_from_db()
    assert ended["year"].status == "ACTIVE"


def test_head_completes_semester_two_and_archives_the_year(client, ended):
    year = ended["year"]
    _close(client, ended["one"])
    _action(client, year, "start_two")
    assert "Semester II is closed." in _text(_close(client, ended["two"]))
    assert f"{year.name} is archived and read-only." in _text(_action(client, year, "archive"))
    year.refresh_from_db()
    assert year.status == "ARCHIVED"
    assert set(year.semesters.values_list("status", flat=True)) == {"READ_ONLY"}

    # Archived records stay visible to the Head, not to students.
    page = client.get(reverse("rankings:index") + f"?semester={ended['one'].pk}")
    assert page.status_code == 200 and len(page.context["rows"]) == 18
    _login(client, "22CS101")
    assert client.get(reverse("rankings:index")).status_code == 302

    # The next year starts again from step 1.
    _login(client, "EMP1021")
    page = client.post(reverse("years:list"), {"start_year": 2027}, follow=True)
    assert "Academic year 2027–28 created as a Draft." in _text(page)


def test_head_can_unarchive_when_no_other_year_is_active(client, ended):
    year = ended["year"]
    _close(client, ended["one"])
    _action(client, year, "start_two")
    _close(client, ended["two"])
    _action(client, year, "archive")
    assert "is active again. Its records stay read-only." in _text(_action(client, year, "unarchive"))
    year.refresh_from_db()
    assert year.status == "ACTIVE"


def test_mentor_cannot_end_a_semester_or_archive(client, ended):
    _login(client, "EMP1088")
    assert _close(client, ended["one"]).status_code == 403
    _action(client, ended["year"], "start_two")
    ended["one"].refresh_from_db()
    assert ended["one"].status == "ACTIVE"
    assert roles.HEAD not in User.objects.get(login_id="EMP1088").role_codes()
