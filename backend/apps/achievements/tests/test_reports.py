import datetime
import io

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.academics.models import Student
from apps.achievements.models import Achievement
from apps.core import roles
from apps.years.models import AcademicYear

pytestmark = pytest.mark.django_db

A = Achievement


@pytest.fixture
def make(section, head):
    def _make(kind=A.Kind.OTHER, title="Item", status=A.Status.VERIFIED, rolls=("22CS001",), **extra):
        year = AcademicYear.objects.get()
        a = A.objects.create(
            kind=kind,
            scope=A.Scope.PERSONAL,
            status=status,
            academic_year=year,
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


def test_register_columns_and_row(client, head, make):
    make(
        A.Kind.PAPER,
        "Deep nets",
        rolls=("22CS001", "22CS002"),
        indexing=A.Indexing.SCOPUS,
        venue="IEEE Access",
    )
    headers, rows = table(get(client, head, "register"))
    assert headers == [
        "Kind",
        "Title",
        "Students",
        "Branch",
        "Academic year",
        "Date",
        "Level / Indexing / Status",
        "Details",
        "Proof",
        "Verified by",
        "Verified on",
    ]
    row = rows[0]
    assert row[:2] == ["Paper", "Deep nets"]
    assert row[2].count("; ") == 1 and row[2].startswith("22CS001 — ")
    assert row[3] == "CSE"
    assert row[4] == "2026–27"
    assert row[6] == "Scopus"
    assert row[7] == "IEEE Access"
    assert row[8] == "https://x.org/p"


def test_proof_column_joins_file_url_and_link(client, head, make):
    from apps.files.models import FileRecord

    a = make()
    f = FileRecord.objects.create(
        original_file_name="p.pdf",
        stored_file_name="x",
        storage_path="x",
        mime_type="application/pdf",
        file_size_bytes=1,
        sha256="0" * 64,
        uploaded_by=head,
        area="achievement-proofs",
    )
    a.proof_file = f
    a.save()
    row = table(get(client, head, "register"))[1][0]
    assert row[8] == f"http://testserver{reverse('files:download', args=[f.pk])} ; https://x.org/p"


def test_summary_counts_per_year_and_branch(client, head, make):
    make(A.Kind.PAPER, indexing=A.Indexing.SCOPUS)
    make(A.Kind.PAPER, "P2", indexing=A.Indexing.NONE)
    make(A.Kind.PATENT, patent_status=A.PatentStatus.GRANTED)
    make(A.Kind.COMPETITION, "Won", level=A.Level.NATIONAL, result=A.Result.WINNER)
    make(A.Kind.COMPETITION, "Second", level=A.Level.NATIONAL, result=A.Result.RUNNER_UP)
    make(A.Kind.COMPETITION, "Took part", level=A.Level.NATIONAL, result=A.Result.PARTICIPANT)
    make(A.Kind.OTHER)
    headers, rows = table(get(client, head, "summary"))
    assert headers[:3] == ["Academic year", "Branch", "Papers (Scopus)"]
    assert len(headers) == 15
    assert rows == [["2026–27", "CSE", 1, 0, 0, 1, 0, 0, 1, 0, 3, 0, 0, 2, 1]]


def test_papers(client, head, make):
    make(
        A.Kind.PAPER,
        "Deep nets",
        authors="A, B",
        venue="IEEE",
        venue_type=A.VenueType.JOURNAL,
        identifier="10.1/x",
        indexing=A.Indexing.SCI,
    )
    make(A.Kind.PATENT, "Not a paper")
    headers, rows = table(get(client, head, "papers"))
    assert headers == ["Title", "Authors", "Venue", "Type", "Identifier", "Indexing", "Year", "Students"]
    assert len(rows) == 1
    assert rows[0][:7] == ["Deep nets", "A, B", "IEEE", "Journal", "10.1/x", "SCI", "2026–27"]
    assert rows[0][7].startswith("22CS001 — ")


def test_patents(client, head, make):
    make(
        A.Kind.PATENT,
        "Widget",
        inventors="A",
        application_number="2026/1",
        patent_office=A.PatentOffice.INDIA,
        patent_status=A.PatentStatus.FILED,
        filed_on=datetime.date(2026, 5, 1),
    )
    headers, rows = table(get(client, head, "patents"))
    assert headers == [
        "Title",
        "Inventors",
        "Application no.",
        "Office",
        "Status",
        "Filed",
        "Published",
        "Granted",
        "Students",
    ]
    assert rows[0][:8] == ["Widget", "A", "2026/1", "India", "Filed", datetime.date(2026, 5, 1), None, None]


def test_competitions(client, head, make):
    make(A.Kind.COMPETITION, "Hack", organiser="IIT", level=A.Level.STATE, result=A.Result.RUNNER_UP)
    headers, rows = table(get(client, head, "competitions"))
    assert headers == ["Event", "Organiser", "Level", "Result", "Date", "Team", "Status"]
    assert rows[0][:5] == ["Hack", "IIT", "State", "Runner-up", datetime.date(2026, 9, 1)]
    assert rows[0][5].startswith("22CS001 — ")


def test_reports_exclude_unverified(client, head, make):
    make(title="Kept")
    make(title="Pending", status=A.Status.SUBMITTED)
    make(title="Refused", status=A.Status.REJECTED)
    assert [r[1] for r in table(get(client, head, "register"))[1]] == ["Kept"]


def test_archived_year_is_still_reported(client, head, make):
    make()
    year = AcademicYear.objects.get()
    AcademicYear.objects.filter(pk=year.pk).update(status="ARCHIVED")
    response = get(client, head, "register", year=year.pk)
    assert len(table(response)[1]) == 1


def test_invalid_filters_are_ignored_and_branch_section_filter(client, head, make):
    make()
    response = get(client, head, "register", year="x", branch="abc", kind="NOPE", level="??", status="bad")
    assert len(table(response)[1]) == 1
    student = Student.objects.get(roll_number="22CS001")
    assert len(table(get(client, head, "register", branch=student.branch_id))[1]) == 1
    assert len(table(get(client, head, "register", section=student.current_section_id))[1]) == 1
    assert table(get(client, head, "register", kind="PAPER"))[1] == []


def test_excel_download(client, head, make):
    make()
    year = AcademicYear.objects.get()
    response = get(client, head, "register", format="xlsx", year=year.pk)
    assert response["Content-Type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert "achievements-register-2026-27.xlsx" in response["Content-Disposition"]
    ws = load_workbook(io.BytesIO(response.content)).active
    assert ws["A1"].value == "Kind"
    assert ws["B2"].value == "Item"


def test_admin_allowed_unknown_slug_404(client, head, make_user):
    admin = make_user("ADM1", roles=[roles.ADMIN])
    assert get(client, admin, "papers").status_code == 200
    assert get(client, head, "nope").status_code == 404


@pytest.mark.parametrize("slug", ["register", "summary", "papers", "patents", "competitions"])
def test_students_and_mentors_get_403(client, section, slug):
    for user in (Student.objects.get(roll_number="22CS001").user, section["kumar"]):
        assert get(client, user, slug).status_code == 403


def test_register_query_count_does_not_grow(client, head, make):
    url = reverse("achievements:report", args=["register"])
    client.force_login(head)
    client.get(url)  # warm one-off settings rows

    def count():
        with CaptureQueriesContext(connection) as q:
            assert client.get(url).status_code == 200
        return len(q)

    for n in range(10):
        make(title=f"a{n}", rolls=("22CS001", "22CS002"))
    ten = count()
    for n in range(20):
        make(title=f"b{n}", rolls=("22CS002", "22CS003"))
    assert count() == ten


def test_reports_index_shows_achievements_card(client, head, section):
    client.force_login(head)
    html = client.get(reverse("reports:index")).content.decode()
    assert "Achievements" in html
    assert reverse("achievements:report", args=["papers"]) in html


def test_reports_index_links_carry_the_achievement_filters(client, head, section):
    client.force_login(head)
    year = AcademicYear.objects.get()
    html = client.get(
        reverse("reports:index"), {"a_year": year.pk, "a_kind": "PAPER", "a_level": "bogus"}
    ).content.decode()
    assert f"report/papers/?year={year.pk}&amp;kind=PAPER&format=xlsx" in html
    assert "level=bogus" not in html


def test_summary_prints_one_row_per_measure_and_excel_keeps_the_wide_layout(client, head, make):
    make(A.Kind.PAPER, indexing=A.Indexing.SCOPUS)
    make(A.Kind.PATENT, patent_status=A.PatentStatus.GRANTED)
    response = get(client, head, "summary")
    headers, rows = table(response)
    layout = response.context["transposed"]
    assert layout["columns"] == [("2026–27", "CSE")]
    measures = [(group, m, v) for group, lines in layout["groups"] for m, v in lines]
    assert len(measures) == len(headers) - 2
    assert ("Papers", "Scopus", [1]) in measures and ("Patents", "Granted", [1]) in measures
    assert [v[0] for _, _, v in measures] == rows[0][2:]
    assert get(client, head, "summary", format="xlsx")["Content-Type"].startswith("application/vnd.openxml")


def test_register_verified_on_is_the_college_date_not_utc(client, head, make):
    a = make(A.Kind.PAPER, "Late-night verify")
    # 20:00 UTC on 8 Oct is 01:30 on 9 Oct in India: the register must say 9 Oct.
    A.objects.filter(pk=a.pk).update(decided_at=datetime.datetime(2026, 10, 8, 20, 0, tzinfo=datetime.UTC))
    _, rows = table(get(client, head, "register"))
    assert rows[0][-1] == datetime.date(2026, 10, 9)
