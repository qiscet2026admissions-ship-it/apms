import pytest
from django.urls import reverse

from apps.audit.services import record
from apps.core import roles


@pytest.fixture
def admin(make_user):
    return make_user(roles=[roles.ADMIN])


def test_audit_log_is_admin_only_and_filters(client, admin, head):
    record(head, "result.release", ("review", 1))
    record(admin, "user.password_reset", ("user", 2))
    client.force_login(head)
    assert client.get(reverse("audit:log")).status_code == 403
    client.force_login(admin)
    page = client.get(reverse("audit:log") + "?action=result").content.decode()
    assert "result.release" in page and "user.password_reset" not in page
    xlsx = client.get(reverse("audit:log") + "?format=xlsx")
    assert xlsx.status_code == 200 and xlsx["Content-Type"].startswith("application/vnd.openxml")


def test_reports_for_head(client, head, section, semester):
    from apps.batches import services as batches

    o = section["offering"]
    batches.create_batch(section["kumar"], o, 1, [e.pk for e in o.enrollments.all()[:2]], o.enrollments.first().pk)
    client.force_login(head)
    assert "Projects" in client.get(reverse("reports:index")).content.decode()
    page = client.get(reverse("reports:projects", args=[semester.pk])).content.decode()
    # Nothing chosen: every Year and Branch, so the Section column names them in full; no Leader column
    assert "Print / Save as PDF" in page and ">IV Year · CSE · Section II</td>" in page
    assert "<th>Leader</th>" not in page and "(Leader)" in page
    for url in (
        reverse("reports:projects", args=[semester.pk]),
        reverse("reports:progress", args=[semester.pk]),
        reverse("reports:review", args=[semester.reviews.first().pk]),
    ):
        resp = client.get(url + "?format=xlsx")
        assert resp.status_code == 200 and resp["Content-Disposition"].endswith('.xlsx"')
        assert "2026-27" in resp["Content-Disposition"]  # plain ASCII file name
    assert client.get(reverse("reports:users", args=["students"])).status_code == 403  # Admin only


def test_reports_page_lists_every_semester_report_in_one_table(client, head, semester):
    client.force_login(head)
    page = client.get(reverse("reports:index")).content.decode()
    assert "data-filter-fold" in page  # filters fold behind one button, chosen ones shown as chips
    for name in ("Projects", "Progress logs", *(f"{r.name} results" for r in semester.reviews.all())):
        assert f'<div class="fw-medium">{name}</div>' in page
    assert "Open Rankings" not in page  # the Rankings page has its own export


def test_mentors_cannot_export(client, section, semester):
    client.force_login(section["kumar"])
    assert client.get(reverse("reports:index")).status_code == 403


def test_reports_narrow_to_a_section(client, head, section, semester, master, make_student, make_faculty):
    """Interface §45: Year / Branch / Section filters apply to every report."""
    from apps.batches import services as batches
    from apps.batches.models import SectionOffering

    o2 = section["offering"]
    batches.create_batch(section["kumar"], o2, 1, [e.pk for e in o2.enrollments.all()[:2]], o2.enrollments.first().pk)
    make_student("22CS092", section="I")
    iyer = make_faculty("EMP1200")
    batches.assign_mentor(head, semester, master["years"][4], master["cse"], master["sections"]["I"], iyer)
    o1 = SectionOffering.objects.get(section__code="I")
    batches.sync_enrollments(o1)
    batches.create_batch(iyer.user, o1, 1, [e.pk for e in o1.enrollments.all()], o1.enrollments.first().pk)
    client.force_login(head)
    url = reverse("reports:projects", args=[semester.pk])
    everything = client.get(url).context["rows"]
    assert {r[0] for r in everything} == {"IV Year · CSE · Section I", "IV Year · CSE · Section II"}
    from io import BytesIO

    from openpyxl import load_workbook

    sheet = load_workbook(BytesIO(client.get(url, {"format": "xlsx"}).content)).active
    assert {c.value for c in sheet["A"][1:]} == {"IV Year · CSE · Section I", "IV Year · CSE · Section II"}
    assert "Leader" in [c.value for c in sheet[1]]  # Excel keeps every column
    response = client.get(url, {"section": master["sections"]["I"].pk})
    assert {r[0] for r in response.context["rows"]} == {"IV Year · CSE · Section I"}
    assert response.context["title"].endswith("· Section I")
    index = client.get(reverse("reports:index"), {"section": master["sections"]["I"].pk}).content.decode()
    assert f"?section={master['sections']['I'].pk}&format=xlsx" in index


def test_rankings_print_and_excel(client, head, semester):
    client.force_login(head)
    from apps.rankings import services as rankings
    from apps.rankings.views import _table

    headers, rows = _table(rankings.compute(semester, "final"), [], "student")
    assert headers[:3] == ["Rank", "Roll Number", "Student"] and headers[-1] == "Score" and rows == []
    page = client.get(reverse("rankings:index"), {"export": "print"})
    assert page.status_code == 200 and "Student ranking · Final" in page.content.decode()
    xlsx = client.get(reverse("rankings:index"), {"export": "xlsx", "kind": "batch"})
    assert xlsx["Content-Disposition"].endswith('-batch-final.xlsx"')


def _queries(client, url):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as ctx:
        assert client.get(url).status_code == 200
    return len(ctx)


def test_projects_and_review_reports_take_a_fixed_number_of_queries(client, head, section, semester):
    """The print reports once took 121 s for 2,400 Batches: queries must not grow with the Batch count."""
    from apps.batches import services as batches
    from apps.batches.models import Batch

    o = section["offering"]
    first = batches.create_batch(
        section["kumar"], o, 1, [e.pk for e in o.enrollments.all()[:2]], o.enrollments.first().pk
    )
    client.force_login(head)
    urls = [
        reverse("reports:projects", args=[semester.pk]),
        reverse("reports:review", args=[semester.reviews.first().pk]),
        reverse("reports:progress", args=[semester.pk]),
    ]
    for url in urls:
        _queries(client, url)  # warm-up: first views create milestone rows
    few = [_queries(client, url) for url in urls]
    for n in range(2, 8):
        Batch.objects.create(offering=o, number=n, mentor_assignment=first.mentor_assignment)
    for url in urls:
        _queries(client, url)
    assert [_queries(client, url) for url in urls] == few


def test_print_covers_exactly_the_chosen_scope_and_links_back(client, head, section, semester, master):
    from apps.batches import services as batches

    o = section["offering"]
    batches.create_batch(section["kumar"], o, 1, [e.pk for e in o.enrollments.all()[:2]], o.enrollments.first().pk)
    client.force_login(head)
    url = reverse("reports:projects", args=[semester.pk])
    page = client.get(url)
    assert not page.context["title"].endswith("· CSE")  # "All" stays all: no Year and Branch picked for the user
    html = page.content.decode()
    assert "<main>" in html and "<h1" in html and "Back to Reports" in html
    assert "Printing covers one Year" not in html
    chosen = client.get(url, {"year": o.year_id, "branch": o.branch_id})
    assert chosen.context["title"].endswith(f"· {master['years'][4]} · CSE")


def test_print_drops_a_constant_status_and_an_empty_issue_column_but_excel_keeps_them(client, head, section, semester):
    from apps.batches import services as batches

    o = section["offering"]
    batches.create_batch(section["kumar"], o, 1, [e.pk for e in o.enrollments.all()[:2]], o.enrollments.first().pk)
    client.force_login(head)
    url = reverse("reports:projects", args=[semester.pk])
    page = client.get(url)
    assert "Status" not in page.context["headers"] and "Milestone/TRL issue" not in page.context["headers"]
    assert all(len(r) == len(page.context["headers"]) for r in page.context["rows"])
    assert "Status: Active for every Batch." in page.content.decode()
    import io

    from openpyxl import load_workbook

    sheet = load_workbook(io.BytesIO(client.get(url, {"format": "xlsx"}).content)).active
    header = [c.value for c in sheet[1]]
    assert "Status" in header and "Milestone/TRL issue" in header
    assert "Venue" in header and "Venue" in page.context["headers"]  # Venue shows even when none is set
    assert page.context["rows"][0][page.context["headers"].index("Venue")] == "Not set"


def test_projects_report_shows_each_batchs_venue(client, head, section, semester):
    from apps.batches import services as batches
    from apps.reviews.models import Venue

    o = section["offering"]
    batch = batches.create_batch(
        section["kumar"], o, 1, [e.pk for e in o.enrollments.all()[:2]], o.enrollments.first().pk
    )
    batch.venue = Venue.objects.create(name="Lab 3")
    batch.save(update_fields=["venue"])
    client.force_login(head)
    page = client.get(reverse("reports:projects", args=[semester.pk]))
    headers = page.context["headers"]
    assert headers.index("Venue") == headers.index("Members") + 1
    assert page.context["rows"][0][headers.index("Venue")] == "Lab 3"


def test_review_print_groups_by_section_and_says_release_once(client, review_world):
    from apps.evaluations import services as evaluations
    from conftest import service_marks

    w = review_world
    url = reverse("reports:review", args=[w["r1"].pk])
    client.force_login(w["head"])
    html = client.get(url).content.decode()
    assert "No marks submitted yet for this review." in html and "<tbody>" not in html
    ev = evaluations.get_or_start(w["kumar"], w["r1"], w["b1"], "MENTOR")
    evaluations.submit(w["kumar"], ev, service_marks(ev), [])
    html = client.get(url).content.decode()
    assert 'scope="colgroup" class="bg-light">IV Year · CSE · Section II</th>' in html
    assert "<th>Section</th>" not in html and "<th>Release</th>" not in html
    assert "Results not released yet." in html and html.count("Not released") == 0
    xlsx = client.get(url + "?format=xlsx")
    assert xlsx.status_code == 200  # Excel keeps every column


def test_mentor_list_report_lists_each_mentor_with_their_batches(client, head, section, semester):
    from apps.batches import services as batches

    o = section["offering"]
    batches.create_batch(section["kumar"], o, 1, [e.pk for e in o.enrollments.all()[:2]], o.enrollments.first().pk)
    client.force_login(head)
    assert '<div class="fw-medium">Mentors</div>' in client.get(reverse("reports:index")).content.decode()
    url = reverse("reports:mentors", args=[semester.pk])
    resp = client.get(url)
    rows = {r[1]: r for r in resp.context["rows"]}
    kumar = rows[section["kumar"].full_name]
    assert kumar[0] == "IV Year · CSE · Section II" and kumar[4:7] == [1, "1", 2]
    assert rows[section["menon"].full_name][4:7] == [0, "", 0]  # a Mentor with no Batch yet is still listed
    xlsx = client.get(url + "?format=xlsx")
    assert xlsx.status_code == 200 and xlsx["Content-Disposition"].endswith('.xlsx"')
    client.force_login(section["kumar"])
    assert client.get(url).status_code == 403  # Mentors cannot export
