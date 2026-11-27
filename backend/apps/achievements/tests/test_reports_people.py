import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Student
from apps.achievements.models import Achievement
from apps.core import roles
from apps.years.models import AcademicYear

pytestmark = pytest.mark.django_db

A = Achievement


@pytest.fixture
def make(section, head):
    def _make(kind=A.Kind.OTHER, title="Item", status=A.Status.VERIFIED, rolls=("22CS001",), year=None, **extra):
        a = A.objects.create(
            kind=kind,
            scope=extra.pop("scope", A.Scope.PERSONAL),
            status=status,
            academic_year=year or AcademicYear.objects.order_by("-start_year").first(),
            title=title,
            achieved_on=datetime.date(2026, 9, 1),
            proof_url="https://x.org/p",
            submitted_by=head,
            decided_by=head if status == A.Status.VERIFIED else None,
            decided_at=timezone.now() if status == A.Status.VERIFIED else None,
            **extra,
        )
        a.students.set(Student.objects.filter(roll_number__in=rolls))
        return a

    return _make


def get(client, user, slug, **params):
    client.force_login(user)
    return client.get(reverse("achievements:report", args=[slug]), params)


def table(response):
    return response.context["headers"], response.context["rows"]


def student(roll="22CS001"):
    return Student.objects.get(roll_number=roll)


# Mentor-wise and Batch reports


def test_mentor_wise_columns_and_row(client, head, make, batch):
    make(A.Kind.PAPER, "Deep nets", rolls=("22CS001", "22CS002"), project=batch.project, scope=A.Scope.PROJECT)
    headers, rows = table(get(client, head, "mentor-wise"))
    assert headers == ["Mentor", "Section", "Batch", "Kind", "Title", "Students", "Date"]
    assert len(rows) == 1
    mentor, section_name, batch_name, kind, title, students, date = rows[0]
    assert mentor == batch.mentor_assignment.faculty.user.full_name
    assert section_name == str(batch.offering)  # Year · Branch · Section, not the bare Section code
    assert batch_name == f"Batch {batch.number}"
    assert (kind, title, date) == ("Paper", "Deep nets", datetime.date(2026, 9, 1))
    assert students.count("; ") == 1


def test_mentor_sees_only_own_batches_in_mentor_wise(client, section, batch, make):
    make(title="In Kumar's Batch", rolls=("22CS001",))
    make(title="Not in a Batch", rolls=("22CS005",))
    rows = table(get(client, section["kumar"], "mentor-wise"))[1]
    assert [r[4] for r in rows] == ["In Kumar's Batch"]
    # Another Mentor, with a filter trying to widen the view, still sees nothing of Kumar's.
    rows = table(get(client, section["menon"], "mentor-wise", year=AcademicYear.objects.get().pk))[1]
    assert rows == []


def test_mentor_filter_cannot_widen_scope(client, section, batch, make):
    make(title="Foreign", rolls=("22CS005",))
    rows = table(get(client, section["kumar"], "batch", status="SUBMITTED", kind="OTHER"))[1]
    assert rows == []


def test_batch_report_rows_per_student_and_project_filter(client, head, make, batch):
    make(A.Kind.PAPER, "Deep nets", rolls=("22CS001", "22CS002"), project=batch.project, scope=A.Scope.PROJECT)
    make(title="Elsewhere", rolls=("22CS004",))
    headers, rows = table(get(client, head, "batch"))
    assert headers == ["Section", "Batch", "Project", "Student", "Kind", "Title", "Date"]
    assert sorted(r[3] for r in rows if r[5] == "Deep nets") == [
        f"22CS001 — {student('22CS001').user.full_name}",
        f"22CS002 — {student('22CS002').user.full_name}",
    ]
    assert len(rows) == 3
    rows = table(get(client, head, "batch", project=batch.project.pk))[1]
    assert {r[5] for r in rows} == {"Deep nets"}
    assert rows[0][1] == f"Batch {batch.number}"


@pytest.mark.parametrize("slug", ["mentor-wise", "batch"])
def test_students_get_403_on_mentor_reports(client, section, slug):
    assert get(client, student().user, slug).status_code == 403


def test_admin_sees_all_mentor_wise(client, make_user, make, section, batch):
    admin = make_user("ADM1", roles=[roles.ADMIN])
    make(rolls=("22CS005",))
    assert len(table(get(client, admin, "mentor-wise"))[1]) == 1


def test_mentor_wise_query_count_does_not_grow(client, head, make, batch):
    url = reverse("achievements:report", args=["mentor-wise"])
    client.force_login(head)
    client.get(url)

    def count():
        with CaptureQueriesContext(connection) as q:
            assert client.get(url).status_code == 200
        return len(q)

    for n in range(10):
        make(title=f"a{n}", rolls=("22CS001", "22CS002"), project=batch.project, scope=A.Scope.PROJECT)
    ten = count()
    for n in range(20):
        make(title=f"b{n}", rolls=("22CS002", "22CS003"), project=batch.project, scope=A.Scope.PROJECT)
    assert count() == ten


# Portfolio


def test_portfolio_rows_and_title(client, section, make):
    s = student()
    make(A.Kind.COMPETITION, "Hack", organiser="IIT", level=A.Level.STATE, result=A.Result.WINNER)
    make(title="Pending", status=A.Status.SUBMITTED)
    make(title="Someone else", rolls=("22CS002",))
    response = get(client, s.user, "portfolio")
    assert response.status_code == 200
    assert response.context["title"] == f"{s.user.full_name} (22CS001) — Achievements"
    headers, rows = table(response)
    assert headers == ["Kind", "Title", "Details", "Date", "Level / Status"]
    assert rows == [["Competition", "Hack", "IIT", datetime.date(2026, 9, 1), "State / Winner"]]


def test_portfolio_ignores_status_filter(client, section, make):
    make(title="Pending", status=A.Status.SUBMITTED)
    assert table(get(client, student().user, "portfolio", status="SUBMITTED"))[1] == []


def test_student_portfolio_is_self_only(client, section, make):
    other = student("22CS002")
    assert get(client, student().user, "portfolio", student=other.pk).status_code == 403
    assert get(client, student().user, "portfolio", student=student().pk).status_code == 200


def test_portfolio_for_mentor_head_and_admin(client, section, batch, head, make_user, make):
    make(title="Mine", rolls=("22CS001",))
    pk = student("22CS001").pk
    admin = make_user("ADM1", roles=[roles.ADMIN])
    for user in (section["kumar"], head, admin):
        assert len(table(get(client, user, "portfolio", student=pk))[1]) == 1
    # Menon mentors no Batch of this student and verifies none of the items.
    assert get(client, section["menon"], "portfolio", student=pk).status_code == 403


def test_mentor_may_open_portfolio_of_student_in_their_batch_without_entries(client, section, batch):
    response = get(client, section["kumar"], "portfolio", student=student("22CS003").pk)
    assert response.status_code == 200 and table(response)[1] == []


def test_portfolio_needs_a_student(client, head, section):
    assert get(client, head, "portfolio").status_code == 404
    assert get(client, head, "portfolio", student="999999").status_code == 404
    assert get(client, head, "portfolio", student="x").status_code == 404


# Verification status


def test_verification_report_counts_days_waiting(client, head, make):
    a = make(title="Waiting", status=A.Status.SUBMITTED)
    A.objects.filter(pk=a.pk).update(submitted_at=timezone.now() - datetime.timedelta(days=3))
    make(title="Done")
    headers, rows = table(get(client, head, "verification"))
    assert headers == [
        "Title",
        "Kind",
        "Students",
        "Verifier",
        "Status",
        "Submitted on",
        "Days waiting",
        "Reason",
    ]
    row = rows[0]
    assert row[:2] == ["Waiting", "Other"] and row[3] == "Head" and row[4] == "Awaiting verification"
    assert row[5] == timezone.localdate() - datetime.timedelta(days=3)
    assert row[6] == 3
    assert "Done" not in [r[0] for r in rows if r]


def test_verification_defaults_to_open_statuses_and_shows_reason(client, head, make):
    make(title="Refused", status=A.Status.REJECTED, rejection_reason="No proof")
    make(title="Waiting", status=A.Status.SUBMITTED)
    make(title="Verified")
    rows = table(get(client, head, "verification"))[1]
    assert {r[0]: r[7] for r in rows if r and r[0] in ("Refused", "Waiting", "Verified")} == {
        "Refused": "No proof",
        "Waiting": "",
    }
    verified = table(get(client, head, "verification", status="VERIFIED"))[1]
    assert [r[0] for r in verified] == ["Verified"]


def test_verification_backlog_block_by_verifier(client, head, section, make):
    kumar = section["kumar"].faculty
    make(title="K1", status=A.Status.SUBMITTED, verifier=kumar)
    make(title="K2", status=A.Status.SUBMITTED, verifier=kumar)
    make(title="H1", status=A.Status.SUBMITTED)
    make(title="Refused", status=A.Status.REJECTED, verifier=kumar)
    rows = table(get(client, head, "verification"))[1]
    assert len(rows) == 4 + 4
    assert rows[4] == []
    assert rows[5] == ["Verifier", "Waiting"]
    assert rows[6:] == [[kumar.user.full_name, 2], ["Head", 1]]


def test_verification_is_head_and_admin_only(client, section, make_user):
    admin = make_user("ADM1", roles=[roles.ADMIN])
    assert get(client, admin, "verification").status_code == 200
    for user in (section["kumar"], student().user):
        assert get(client, user, "verification").status_code == 403


def test_verification_query_count_does_not_grow(client, head, section, make):
    url = reverse("achievements:report", args=["verification"])
    client.force_login(head)
    client.get(url)
    kumar = section["kumar"].faculty

    def count():
        with CaptureQueriesContext(connection) as q:
            assert client.get(url).status_code == 200
        return len(q)

    for n in range(10):
        make(title=f"a{n}", status=A.Status.SUBMITTED, rolls=("22CS001", "22CS002"), verifier=kumar)
    ten = count()
    for n in range(20):
        make(title=f"b{n}", status=A.Status.REJECTED, rolls=("22CS002", "22CS003"))
    assert count() == ten


# Trend


def test_trend_spans_years(client, head, make):
    old = AcademicYear.objects.create(
        name="2025–26", start_year=2025, end_year=2026, status="ARCHIVED", created_by=head
    )
    make(A.Kind.PAPER, "Old paper", year=old)
    make(A.Kind.COMPETITION, "Won", result=A.Result.WINNER)
    make(A.Kind.COMPETITION, "Took part", result=A.Result.PARTICIPANT)
    make(A.Kind.PATENT, "P")
    make(A.Kind.OTHER, "O")
    make(A.Kind.OTHER, "Pending", status=A.Status.SUBMITTED)
    headers, rows = table(get(client, head, "trend"))
    assert headers == ["Academic year", "Papers", "Patents", "Competitions", "Wins", "Other"]
    assert rows == [["2025–26", 1, 0, 0, 0, 0], ["2026–27", 0, 1, 2, 1, 1]]


def test_trend_is_head_and_admin_only(client, section):
    assert get(client, section["kumar"], "trend").status_code == 403
    assert get(client, student().user, "trend").status_code == 403


# Links


def test_reports_index_lists_new_reports(client, head, section):
    client.force_login(head)
    html = client.get(reverse("reports:index")).content.decode()
    for slug in ("mentor-wise", "batch", "verification", "trend"):
        assert reverse("achievements:report", args=[slug]) in html
    assert "report/portfolio/" not in html


def test_student_list_links_my_portfolio_once_there_is_an_achievement(client, section, make):
    client.force_login(student().user)
    assert "My portfolio" not in client.get(reverse("achievements:list")).content.decode()
    make()
    html = client.get(reverse("achievements:list")).content.decode()
    assert "My portfolio" in html
    assert reverse("achievements:report", args=["portfolio"]) in html


def test_mentor_list_links_my_batches_report(client, section):
    client.force_login(section["kumar"])
    html = client.get(reverse("achievements:list")).content.decode()
    assert "My Batches report" in html
    assert reverse("achievements:report", args=["mentor-wise"]) in html


def test_project_tab_batch_report_link(client, section, batch, head):
    link = reverse("achievements:report", args=["batch"]) + f"?project={batch.project.pk}"
    url = reverse("projects:detail", args=[batch.project.pk])
    for user, shown in ((section["kumar"], True), (head, True), (student().user, False)):
        client.force_login(user)
        html = client.get(url, {"tab": "achievements"}).content.decode()
        assert ("Batch report" in html and link in html) is shown


def test_a_personal_achievement_sits_in_its_students_batch(client, head, make, batch):
    """No project, but the student is in a Batch that year: By Batch and By Mentor place it there."""
    member = batch.members.select_related("enrollment__student").first().enrollment.student
    make(A.Kind.PAPER, "Solo paper", rolls=(member.roll_number,))
    rows = table(get(client, head, "batch"))[1]
    assert rows[0][:2] == [str(batch.offering), f"Batch {batch.number}"]
    rows = table(get(client, head, "mentor-wise"))[1]
    assert rows[0][0] == batch.mentor_assignment.faculty.user.full_name
