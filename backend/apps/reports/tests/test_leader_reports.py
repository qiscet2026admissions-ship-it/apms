"""Reports for the Principal and the Chairman: every project in one data grid (BR-347). The six projects are counted by
hand in chairman_fixtures."""

import re
from html import unescape

import pytest
from django.urls import reverse

from apps.batches.models import Batch
from apps.core import roles
from apps.dashboard.tests.chairman_fixtures import (  # noqa: F401  (fixtures)
    chairman,
    college,
    main,
    prime_world,
    principal,
    run,
)
from apps.dashboard.tests.test_chairman import show
from apps.projects.models import Project
from apps.reports import leader_reports, project_services
from apps.reports.project_catalogue import REPORTS_BY_SLUG

pytestmark = pytest.mark.usefixtures("file_root")
BASE = "/reports/project/"
UNTITLED = "Untitled project"
# By TRL, the highest first: 8, 5, 4, 2, then the two at 1 by title
EVERY = ["Blood Bank Finder", "Smart Irrigation", "Soil Sensor", UNTITLED, "attendance Kiosk", UNTITLED]


@pytest.fixture(params=roles.LEADERS)
def leader(request, chairman, principal):  # noqa: F811
    return {roles.CHAIRMAN: chairman, roles.PRINCIPAL: principal}[request.param], request.param


def words(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def column(html, name):
    table = html[html.index("<table") : html.index("</table>")]
    head, *rows = [
        [words(cell) for cell in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)]
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)
    ]
    return [row[head.index(name)] for row in rows]


def test_every_project_stands_in_one_grid_the_most_advanced_first(client, college, leader):  # noqa: F811
    html = show(client, *leader, BASE)
    assert column(html, "Project") == EVERY
    assert column(html, "TRL") == ["8", "5", "4", "2", "1", "1"]
    assert column(html, "Milestones") == ["3/3", "2/3", "1/3", "0/3", "0/3", "0/3"]
    assert column(html, "Achievements") == ["1", "2", "1", "0", "0", "0"]
    assert "1–6 of 6" in main(html)


def test_the_page_has_no_categories(client, college, leader):  # noqa: F811
    text = main(show(client, *leader, BASE))
    for name in ("Finished", "Prototype", "Idea", "Compare", "Branches", "Mentors", "Technologies", "Project types"):
        assert name not in text, name


def test_every_title_opens_its_project_and_leads_back_to_the_same_grid(client, college, leader):  # noqa: F811
    user, role = leader
    name = "projects:detail" if role == roles.PRINCIPAL else "dashboard:chairman_project"
    a, p2 = college["project"]["A"], college["project"]["P2"]
    html = show(client, user, role, f"{BASE}?q=s&domain={a.domain_id}&sort=title")
    opened = [unescape(url) for url in re.findall(r'<th scope="row"[^>]*><a href="([^"]*)"', html)]
    query = f"domain={a.domain_id}&q=s&sort=title"
    assert opened == [f"{reverse(name, args=[p.pk])}?list=reports&{query}" for p in (a, p2)]
    page = unescape(show(client, user, role, opened[0]))
    assert f'<a href="{BASE}?{query}">‹ Reports</a>' in page
    assert opened[1] in page and "Previous" not in main(page)  # the next project of the grid


def test_a_heading_sorts_and_a_second_click_turns_the_order_round(client, college, leader):  # noqa: F811
    html = show(client, *leader, f"{BASE}?sort=milestones")
    assert column(html, "Milestones") == ["0/3", "0/3", "0/3", "1/3", "2/3", "3/3"]
    assert re.findall(r'aria-sort="(\w+)"', html) == ["ascending"]
    assert f'href="{BASE}?sort=-milestones"' in html
    html = show(client, *leader, f"{BASE}?sort=-milestones")
    assert column(html, "Milestones") == ["3/3", "2/3", "1/3", "0/3", "0/3", "0/3"]
    assert re.findall(r'aria-sort="(\w+)"', html) == ["descending"]
    assert column(show(client, *leader, f"{BASE}?sort=nonsense"), "Project") == EVERY


def test_what_is_not_known_comes_last_in_both_directions(client, college, leader):  # noqa: F811
    for order, first in (("title", "attendance Kiosk"), ("-title", "Soil Sensor")):
        titles = column(show(client, *leader, f"{BASE}?sort={order}"), "Project")
        assert titles[0] == first and titles[-2:] == [UNTITLED, UNTITLED]


@pytest.mark.parametrize("key", [column.key for column in leader_reports.COLUMNS])
def test_every_column_sorts(client, college, leader, key):  # noqa: F811
    for order in (key, f"-{key}"):
        assert sorted(column(show(client, *leader, f"{BASE}?sort={order}"), "Project")) == sorted(EVERY)


def test_the_search_finds_a_title_or_a_mentor(client, college, leader):  # noqa: F811
    assert column(show(client, *leader, f"{BASE}?q=SOIL"), "Project") == ["Soil Sensor"]
    mentor = college["project"]["A"].batch.mentor_assignment.faculty.user.full_name
    assert set(column(show(client, *leader, f"{BASE}?q={mentor}"), "Mentor")) == {mentor}
    assert "No projects found Clear filters" in main(show(client, *leader, f"{BASE}?q=zzzz"))


def test_the_filters_narrow_the_grid_and_stay_when_it_is_sorted(client, college, leader):  # noqa: F811
    a = college["project"]["A"]
    branch = a.batch.offering.branch_id
    html = show(client, *leader, f"{BASE}?branch={branch}&domain={a.domain_id}")
    assert column(html, "Project") == ["Smart Irrigation"]
    assert f'href="{BASE}?branch={branch}&domain={a.domain_id}&sort=title"' in unescape(html)
    year = college["project"]["Y2"].batch.offering.year_id
    assert column(show(client, *leader, f"{BASE}?year={year}"), "Project") == ["attendance Kiosk"]
    assert column(show(client, *leader, f"{BASE}?year=999&domain=999"), "Project") == EVERY


def test_the_principals_old_addresses_open_the_grid_and_others_none(client, college, principal):  # noqa: F811
    for slug in REPORTS_BY_SLUG:
        assert column(show(client, principal, roles.PRINCIPAL, f"{BASE}{slug}/?status=ACTIVE"), "Project") == EVERY
    assert client.get(f"{BASE}finished/").status_code == 403


def test_a_long_grid_has_pages(client, college, leader, monkeypatch):  # noqa: F811
    monkeypatch.setattr(leader_reports, "ROWS", 4)
    html = show(client, *leader, f"{BASE}?sort=title")
    assert "1–4 of 6" in main(html) and len(column(html, "Project")) == 4
    assert f'href="{BASE}?sort=title&amp;page=2"' in html
    assert "5–6 of 6" in main(show(client, *leader, f"{BASE}?sort=title&page=2"))


def test_an_earlier_semester_can_be_chosen(client, college, leader):  # noqa: F811
    now = college["semester"]
    assert 'name="semester"' not in show(client, *leader, BASE)
    type(now).objects.filter(pk=now.pk).update(status="COMPLETED")
    type(now).objects.update_or_create(
        academic_year=now.academic_year, semester_no=2, defaults={"project_no": 2, "status": "ACTIVE"}
    )
    html = show(client, *leader, BASE)
    assert "No projects found" in main(html) and f'<option value="{now.pk}">{now.label}</option>' in html
    html = show(client, *leader, f"{BASE}?semester={now.pk}")
    assert column(html, "Project") == EVERY and f'<option value="{now.pk}" selected>' in html
    assert f'href="{BASE}?semester={now.pk}&sort=title"' in unescape(html)


def test_no_projects_and_no_semester(client, college, leader, monkeypatch):  # noqa: F811
    monkeypatch.setattr(project_services, "_base_batches_for_role", lambda *a, **k: (Batch.objects.none(), False))
    html = show(client, *leader, BASE)
    assert "No projects found" in main(html) and "<table" not in html
    college["semester"].__class__.objects.update(status="CONFIGURATION")
    assert "No active semester" in main(show(client, *leader, BASE))


def test_no_download(client, college, leader):  # noqa: F811
    html = show(client, *leader, BASE)
    assert "xlsx" not in html and "format=print" not in html


def test_the_other_roles_keep_their_reports(client, college, head):  # noqa: F811
    assert 'class="project-report-nav"' in show(client, head, roles.HEAD, BASE)


def test_the_number_of_queries_does_not_grow_with_the_projects(client, college, leader, django_assert_num_queries):  # noqa: F811
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    show(client, *leader, BASE)
    with CaptureQueriesContext(
        connection,
    ) as few:
        assert client.get(f"{BASE}?q=soil").status_code == 200
    Project.objects.filter(title="").update(title="Soil two")
    with django_assert_num_queries(len(few)):
        client.get(f"{BASE}?q=soil")
