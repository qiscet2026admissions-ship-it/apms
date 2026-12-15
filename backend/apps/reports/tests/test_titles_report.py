import re
from io import BytesIO

import pytest
from django.urls import reverse
from openpyxl import load_workbook

from apps.batches import services as batches
from apps.core import roles
from apps.reviews.tests.test_section_visibility import other_section  # noqa: F401

NOT_SET = "Not set"
EMPTY = "No Batches match these filters."


@pytest.fixture
def world(review_world, other_section):  # noqa: F811
    """b1: Lab 3 and "Smart Irrigation"; b2 and the IV CSE I Batch have neither."""
    w = review_world
    batches.set_venue(w["head"], w["b1"], w["venue"])
    project = w["b1"].project
    project.title = "Smart Irrigation"
    project.save()
    return w


COLUMNS = ["Year", "Branch", "Section", "Batch", "Venue", "Title", "Domain", "Type", "Technologies", "TRL", "Mentor"]


def _rows(html):
    """Rows in COLUMNS order, whatever the column order on the page.

    Type and Technologies missing from HTML are filled with NOT_SET. Year, Branch and
    Section come from the group header row above.
    """
    found = re.search(r"<tbody>(.*?)</tbody>", html, re.S)
    if not found:
        return []
    head = re.search(r"<thead>(.*?)</thead>", html, re.S).group(1)
    headers = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<th[^>]*>(.*?)</th>", head, re.S)]
    out, group = [], {}
    for attrs, row in re.findall(r"<tr([^>]*)>(.*?)</tr>", found.group(1), re.S):
        marker = re.search(r'data-group="([^"]*)"', attrs)
        if marker:  # Year · Branch · Section header row for the rows below it
            group = dict(zip(["Year", "Branch", "Section"], marker.group(1).split("|"), strict=True))
            continue
        if "<td" not in row:
            continue
        row = re.sub(r'<div class="[^"]*d-md-none[^"]*">.*?</div>', "", row, flags=re.S)  # phone-only summary line
        cells = dict(
            zip(
                headers,
                [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)],
                strict=True,
            )
        )
        out.append([cells.get(c, group.get(c, NOT_SET)) for c in COLUMNS])
    return out


def _get(client, user, query=""):
    client.force_login(user)
    return client.get(reverse("reports:titles") + query)


def _sections(rows):
    return sorted((r[2], r[3]) for r in rows)


@pytest.fixture
def admin(make_user):
    return make_user(roles=[roles.ADMIN])


@pytest.mark.parametrize("who", ["head", "kumar", "shah", "student", "admin"])
def test_every_role_opens_the_report_and_sees_every_batch(client, world, admin, who):
    user = {
        "head": world["head"],
        "kumar": world["kumar"],
        "shah": world["shah"].user,
        "student": world["students"][0].user,
        "admin": admin,
    }[who]
    resp = _get(client, user, "?year=&branch=&section=")  # "All": students otherwise open on their own Section
    assert resp.status_code == 200
    assert _sections(_rows(resp.content.decode())) == [("I", "1"), ("II", "1"), ("II", "2")]


def test_a_student_opens_on_their_own_section(client, world):
    student = world["students"][0].user
    resp = _get(client, student)
    assert resp.context["defaulted"]
    assert _sections(_rows(resp.content.decode())) == [("II", "1"), ("II", "2")]
    query = resp.context["all_sections_query"]
    assert "Show all sections" in resp.content.decode()
    all_sections = _get(client, student, f"?{query}")
    assert _sections(_rows(all_sections.content.decode())) == [("I", "1"), ("II", "1"), ("II", "2")]


def test_staff_open_on_the_first_year_and_all_stays_all(client, world):
    resp = _get(client, world["head"])
    first = resp.context["year_levels"][0]
    assert resp.context["chosen"]["year"] == first.pk and not resp.context["defaulted"]
    assert f'<option value="{first.pk}" selected>' in resp.content.decode()
    every = _get(client, world["head"], "?year=")
    assert "year" not in every.context["chosen"] and "year=" in every.context["query"]  # page links keep "All"


def test_batch_comes_first_and_the_venue_column_always_shows(client, world):
    html = _get(client, world["head"]).content.decode()
    assert (
        re.search(
            r'<thead><tr><th class="w-1">Batch</th><th>Title</th><th[^>]*>Domain</th>'
            r"<th[^>]*>TRL</th><th[^>]*>Mentor</th>",
            html,
        )
        and ">Venue</th>" in html
    )
    html = _get(client, world["head"], "?venue=none").content.decode()
    assert ">Venue</th>" in html


def test_the_venue_filter_offers_an_inactive_venue_still_in_use(client, world):
    world["venue"].active = False
    world["venue"].save()
    resp = _get(client, world["head"], f"?venue={world['venue'].pk}")
    assert world["venue"] in resp.context["venues"] and "(inactive)" in resp.content.decode()
    assert _sections(_rows(resp.content.decode())) == [("II", "1")]


def test_the_page_shows_50_rows_but_excel_and_print_have_them_all(client, world):
    from apps.batches.models import Batch, SectionOffering

    offering = SectionOffering.objects.get(section__code="I")
    for n in range(2, 60):
        Batch.objects.create(offering=offering, number=n, mentor_assignment=world["b2"].mentor_assignment)
    page = _get(client, world["head"])
    assert len(_rows(page.content.decode())) == 50 and page.context["count"] == 61
    assert len(_rows(_get(client, world["head"], "?page=2").content.decode())) == 11
    assert len(_rows(_get(client, world["head"], "?format=print").content.decode())) == 61
    sheet = load_workbook(BytesIO(_get(client, world["head"], "?format=xlsx").content)).active
    assert sheet.max_row == 62


def _mentor(world, batch="b1"):
    return world[batch].mentor_assignment.faculty.user.full_name


def test_rows_show_year_branch_section_batch_venue_title_trl_mentor(client, world):
    world["b1"].project.current_trl = 4
    world["b1"].project.save()
    rows = _rows(_get(client, world["head"]).content.decode())
    assert [
        "IV Year",
        "CSE",
        "II",
        "1",
        "Lab 3",
        "Smart Irrigation",
        NOT_SET,
        NOT_SET,
        NOT_SET,
        "4",
        _mentor(world),
    ] in rows
    printed = _rows(_get(client, world["head"], "?format=print").content.decode())
    assert [
        "IV Year",
        "CSE",
        "II",
        "1",
        "Lab 3",
        "Smart Irrigation",
        NOT_SET,
        NOT_SET,
        "",
        "4",
        _mentor(world),
    ] in printed


def test_missing_venue_and_title_show_not_set(client, world):
    world["b2"].project.title = "  "
    world["b2"].project.save()
    rows = _rows(_get(client, world["head"]).content.decode())
    row = next(r for r in rows if r[2:4] == ["II", "2"])
    assert row[4:6] == [NOT_SET, NOT_SET]


@pytest.mark.parametrize(
    "query, expected",
    [
        ("year", [("I", "1"), ("II", "1"), ("II", "2")]),
        ("other_year", [("I", "1"), ("II", "1"), ("II", "2")]),  # not an option: ignored
        ("branch", [("I", "1"), ("II", "1"), ("II", "2")]),
        ("other_branch", [("I", "1"), ("II", "1"), ("II", "2")]),  # not an option: ignored
        ("section", [("II", "1"), ("II", "2")]),
        ("batch=2", [("II", "2")]),
        ("venue", [("II", "1")]),
        ("venue=none", [("I", "1"), ("II", "2")]),
        ("q=irrig", [("II", "1")]),
    ],
)
def test_each_filter_narrows_the_rows(client, world, master, query, expected):
    o = world["o"]
    values = {
        "year": f"year={o.year_id}",
        "other_year": f"year={master['years'][1].pk}",
        "branch": f"branch={o.branch_id}",
        "other_branch": f"branch={master['ece'].pk}",
        "section": f"section={o.section_id}",
        "venue": f"venue={world['venue'].pk}",
    }
    resp = _get(client, world["head"], "?" + values.get(query, query))
    assert _sections(_rows(resp.content.decode())) == expected


def test_invalid_filter_values_are_ignored(client, world):
    resp = _get(client, world["head"], "?batch=abc&venue=x&year=y&q=%20%20")
    assert resp.status_code == 200
    assert len(_rows(resp.content.decode())) == 3


def test_excel_has_the_title_headers(client, world):
    resp = _get(client, world["head"], "?format=xlsx")
    assert resp["Content-Type"].startswith("application/vnd.openxmlformats")
    assert "project-titles-2026-27-sem1" in resp["Content-Disposition"]
    sheet = load_workbook(BytesIO(resp.content)).active
    assert [c.value for c in sheet[1]] == [
        "Year",
        "Branch",
        "Section",
        "Batch",
        "Venue",
        "Title",
        "Domain",
        "Type",
        "Technologies",
        "TRL",
        "Mentor",
    ]
    assert ["IV Year", "CSE", "II", 1, "Lab 3", "Smart Irrigation", NOT_SET, NOT_SET, None, 1, _mentor(world)] in [
        [c.value for c in r] for r in sheet.iter_rows(min_row=2)
    ]


def test_print_view_uses_the_same_filters(client, world):
    html = _get(client, world["head"], "?format=print&venue=none").content.decode()
    assert "Print / Save as PDF" in html
    assert _sections(_rows(html)) == [("I", "1"), ("II", "2")]


def test_no_semester_shows_the_empty_state(client, make_student):
    student = make_student("22CS041")
    resp = _get(client, student.user)
    assert resp.status_code == 200
    assert "No semester available." in resp.content.decode()


def test_empty_filter_result_shows_the_empty_state(client, world):
    assert EMPTY in _get(client, world["head"], "?q=zzzz").content.decode()


def _query_count(client, user):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    client.force_login(user)
    with CaptureQueriesContext(connection) as ctx:
        assert client.get(reverse("reports:titles")).status_code == 200
    return len(ctx)


def test_report_takes_a_fixed_number_of_queries(client, world):
    """The count does not grow with the number of Batches (the base page alone is above 15 queries)."""
    from apps.batches.models import Batch, SectionOffering
    from apps.projects.models import Project

    head = world["head"]
    _query_count(client, head)  # warm-up: the first request caches things that later ones reuse
    few = _query_count(client, head)
    offering = SectionOffering.objects.get(section__code="I")
    template = world["b2"]
    for n in range(2, 8):
        extra = Batch.objects.create(offering=offering, number=n, mentor_assignment=template.mentor_assignment)
        Project.objects.filter(batch=extra).update(title=f"Project {n}")
    assert Batch.objects.filter(offering__semester=world["semester"]).count() == 9
    many = _query_count(client, head)
    assert many == few


@pytest.mark.parametrize("who", ["head", "kumar", "shah", "student", "admin"])
def test_every_role_has_the_nav_item(client, world, admin, who):
    user = {
        "head": world["head"],
        "kumar": world["kumar"],
        "shah": world["shah"].user,
        "student": world["students"][0].user,
        "admin": admin,
    }[who]
    client.force_login(user)
    assert reverse("reports:titles") in client.get(reverse("dashboard:home")).content.decode()


@pytest.mark.parametrize(
    "query",
    [
        "batch=²",
        "year=²",
        "branch=²",
        "section=²",
        "venue=²",
        "batch=99999999999999999999",
        "year=99999999999999999999",
    ],
)
def test_unicode_digits_and_overlong_numbers_are_ignored(client, world, query):
    resp = _get(client, world["head"], "?" + query)
    assert resp.status_code == 200
    assert len(_rows(resp.content.decode())) == 3


def test_print_title_names_the_semester(client, world):
    html = _get(client, world["head"], "?format=print").content.decode()
    assert f"Project Titles — {world['semester']}" in html


def test_print_title_names_the_chosen_filters(client, world):
    o = world["o"]
    query = f"?format=print&year={o.year_id}&branch={o.branch_id}&section={o.section_id}"
    html = _get(client, world["head"], query).content.decode()
    assert f"Project Titles — {world['semester']} · {o.year} · {o.branch.code} · {o.section}" in html


@pytest.mark.parametrize("query", ["year=²&branch=²&section=²", "section=99999999999999999999&year=y"])
def test_print_and_excel_survive_junk_filters(client, world, query):
    for fmt in ("print", "xlsx"):
        assert _get(client, world["head"], f"?format={fmt}&{query}").status_code == 200


def test_filter_not_among_the_options_is_ignored(client, world):
    resp = _get(client, world["head"], "?section=999999")
    assert resp.status_code == 200
    assert len(_rows(resp.content.decode())) == 3
    assert resp.context["chosen"] == {}


def test_trl_filter_narrows_the_rows(client, world):
    world["b1"].project.current_trl = 4
    world["b1"].project.save()
    assert _sections(_rows(_get(client, world["head"], "?trl=4").content.decode())) == [("II", "1")]
    assert _sections(_rows(_get(client, world["head"], "?trl=1").content.decode())) == [("I", "1"), ("II", "2")]


def test_mentor_filter_narrows_the_rows(client, world):
    from apps.batches.models import Batch

    faculty = world["b1"].mentor_assignment.faculty
    expected = sorted(
        (b.offering.section.code, str(b.number))
        for b in Batch.objects.filter(offering__semester=world["semester"], mentor_assignment__faculty=faculty)
    )
    resp = _get(client, world["head"], f"?mentor={faculty.pk}")
    assert faculty in resp.context["mentors"]
    rows = _rows(resp.content.decode())
    assert _sections(rows) == expected and {r[-1] for r in rows} == {faculty.user.full_name}


@pytest.mark.parametrize(
    "query", ["trl=0", "trl=10", "trl=x", "mentor=999999", "mentor=²", "domain=999999", "type=unknown"]
)
def test_trl_and_mentor_values_not_among_the_options_are_ignored(client, world, query):
    resp = _get(client, world["head"], "?" + query)
    assert resp.status_code == 200
    assert len(_rows(resp.content.decode())) == 3
    assert not {"trl", "mentor"} & resp.context["chosen"].keys()


def test_print_title_names_the_mentor_and_trl(client, world):
    faculty = world["b1"].mentor_assignment.faculty
    html = _get(client, world["head"], f"?format=print&mentor={faculty.pk}&trl=1").content.decode()
    assert f"Mentor {faculty.user.full_name} · TRL 1" in html


def test_mentor_options_name_the_department(client, world):
    faculty = world["b1"].mentor_assignment.faculty
    html = _get(client, world["head"]).content.decode()
    assert f"{faculty.user.full_name} · {faculty.department.code}</option>" in html


@pytest.mark.parametrize("fmt", ["", "print", "xlsx"])
def test_domain_and_type_filters_and_export_columns(client, world, fmt):
    from apps.academics.models import ProjectDomain

    domain = ProjectDomain.objects.create(code="TESTD1", name="Test domain", active=False)
    project = world["b1"].project
    project.domain, project.project_type, project.technologies = domain, "RESEARCH", "Django, React"
    project.save()
    query = f"?year=&domain={domain.pk}&type=RESEARCH&format={fmt}"
    response = _get(client, world["head"], query)
    if fmt == "xlsx":
        sheet = load_workbook(BytesIO(response.content)).active
        assert sheet.max_column == 11 and sheet.max_row == 2
        assert [c.value for c in sheet[2]][6:9] == ["Test domain", "Research", "Django, React"]
    else:
        rows = _rows(response.content.decode())
        assert _sections(rows) == [("II", "1")]
        assert rows[0][6:9] == (
            ["Test domain", "Research", "Django, React"] if fmt else ["Test domain", NOT_SET, NOT_SET]
        )
        if fmt:
            assert "Domain Test domain · Research" in response.content.decode()
        else:
            assert domain in response.context["domains"] and "(inactive)" in response.content.decode()
    assert EMPTY in _get(client, world["head"], f"?domain={domain.pk}&type=HARDWARE").content.decode()


def test_unused_inactive_domain_filter_is_ignored(client, world):
    from apps.academics.models import ProjectDomain

    domain = ProjectDomain.objects.create(code="TESTD1", name="Unused", active=False)
    response = _get(client, world["head"], f"?domain={domain.pk}")
    assert domain not in response.context["domains"]
    assert "domain" not in response.context["chosen"]
    assert len(_rows(response.content.decode())) == 3


@pytest.mark.parametrize("key", ["domain", "type"])
@pytest.mark.parametrize("fmt", ["", "print", "xlsx"])
def test_not_set_profile_filters_work_in_every_output(client, world, key, fmt):
    from apps.academics.models import ProjectDomain

    project = world["b1"].project
    project.domain = ProjectDomain.objects.get(code="WEB")
    project.project_type = "APPLICATION"
    project.save()
    response = _get(client, world["head"], f"?year=&{key}=none&format={fmt}")
    if fmt == "xlsx":
        sheet = load_workbook(BytesIO(response.content)).active
        assert sheet.max_row == 3
        assert all(row[5] != "Smart Irrigation" for row in sheet.iter_rows(min_row=2, values_only=True))
    else:
        assert _sections(_rows(response.content.decode())) == [("I", "1"), ("II", "2")]
        if fmt:
            assert ("Domain not set" if key == "domain" else "Type not set") in response.content.decode()
        else:
            assert response.context["chosen"][key] == "none" and f"{key}=none" in response.context["query"]
            assert '<option value="none" selected>Not set</option>' in response.content.decode()
