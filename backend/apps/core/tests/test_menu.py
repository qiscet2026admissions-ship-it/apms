"""The menu: a strip of areas, each opening its pages (docs/superpowers/specs/2026-12-24-sidebar-design.md)."""

import re

import pytest
from django.contrib.staticfiles import finders
from django.template import Context, Template

from apps.core import navigation, roles
from apps.core.navigation import behind_more, menu_areas, menu_for

AREAS = {
    roles.ADMIN: {
        "Home": ["Dashboard"],
        "Batches": ["Batches", "Projects", "Issues", "Mentors", "Coordinators"],
        "Reviews": ["Reviews & Rubrics", "Sessions", "Reviewers", "Results", "Rankings"],
        "People": [
            "Students",
            "Faculty",
            "Heads of Department",
            "Principal and Chairman",
            "All Users",
            "Student Photos",
            "Import Users",
        ],
        "Setup": ["Academic Years", "Semester Setup", "Academic Master Data", "Promote Students"],
        "Reports": ["Reports", "Project Reports", "Project Titles", "Achievements", "Saved Projects"],
        "Notices": ["Announcements", "Questions", "Resources"],
        "System": ["Audit Log", "Backups", "Emergency lockdown", "Ask Settings", "Project rooms"],
        "Help": ["Help", "Feedback"],
    },
    roles.HEAD: {
        "Home": ["Dashboard"],
        "Batches": ["Batches", "Issues", "Mentors", "Coordinators", "Heads of Department"],
        "Reviews": ["Reviews & Rubrics", "Sessions", "Reviewers", "Results", "Rankings"],
        "Setup": ["Academic Year", "Semester Setup"],
        "Reports": [
            "Reports",
            "Project Reports",
            "Project Titles",
            "Achievements",
            "Saved Projects",
            "Chairman's page",
        ],
        "Notices": ["Announcements", "Questions", "Resources", "Project rooms"],
        "Help": ["Help", "Feedback"],
    },
    roles.HOD: {
        "Home": ["Dashboard"],
        "Reports": ["Project Reports"],
        "Events": ["Register events"],
        "Saved": ["Saved Projects"],
        "Notices": ["Announcements"],
        "Search": ["Search"],
        "Help": ["Help", "Feedback"],
    },
    roles.PRINCIPAL: {
        "Home": ["Dashboard"],
        "Projects": ["Project Reports", "Project Titles", "Rankings", "Chairman's page"],
        "Saved": ["Saved Projects"],
        "Notices": ["Announcements"],
        "Search": ["Search"],
        "Help": ["Help", "Feedback"],
    },
    roles.CHAIRMAN: {"Home": ["Student projects"], "Projects": ["Projects"]},
    roles.MENTOR: {
        "Home": ["Dashboard"],
        "Batches": [
            "My Batches",
            "Form Batches",
            "Pending approvals",
            "Deliverables",
            "Issues",
            "Reset student password",
        ],
        "Reviews": ["Evaluations", "Reviews"],
        "Projects": ["Project Titles", "Project Reports", "Rankings", "Achievements", "Saved Projects"],
        "Notices": ["Announcements", "Questions", "Resources", "Project rooms"],
        "Help": ["Help", "Feedback"],
    },
    roles.REVIEWER: {
        "Home": ["Dashboard"],
        "Reviews": ["Evaluations", "Assigned Reviews", "Assigned Batches", "Issues"],
        "Projects": ["Project Titles", "Project Reports", "Rankings", "Saved Projects"],
        "Notices": ["Announcements", "Questions"],
        "Help": ["Help", "Feedback"],
    },
    roles.STUDENT: {
        "Home": ["Dashboard"],
        "My Project": ["My Project"],
        "Projects": ["Project Titles", "Saved Projects", "Rankings", "Achievements"],
        "Notices": ["Announcements", "Questions", "Resources"],
        "Help": ["Help", "Feedback"],
    },
}


@pytest.fixture(autouse=True)
def every_page_switched_on(settings, tmp_path):
    settings.APMS_FEEDBACK_ENABLED = True
    settings.APMS_LOCKDOWN_ROOT = str(tmp_path)


@pytest.mark.parametrize("role", roles.ALL_ROLES)
def test_each_role_finds_its_pages_under_the_agreed_areas(role):
    areas = menu_areas(menu_for(role, "/"))
    assert {area["label"]: [page["label"] for page in area["pages"]] for area in areas} == AREAS[role]
    assert [area["label"] for area in areas] == list(AREAS[role])
    assert all(page["available"] for area in areas for page in area["pages"])


def test_panels_hold_two_to_seven_pages():
    """The panel's grid (.menu-pages in app.css) has a layout for these numbers and leaves no empty corner."""
    for role in roles.ALL_ROLES:
        areas = menu_areas(menu_for(role, "/"))
        assert all(len(area["pages"]) <= 7 for area in areas) and len(behind_more(areas)) in (0, 2, 3, 4, 5, 6, 7)
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert '.menu-pages[data-count="5"] > li:nth-child(-n + 2)' in css  # rows of 2 and 3
    assert '.menu-pages[data-count="7"] > li:nth-child(-n + 4)' in css  # rows of 2, 2 and 3


@pytest.mark.parametrize(
    "role, behind",
    [
        (roles.ADMIN, ["Setup", "Reports", "Notices", "System", "Help"]),
        (roles.HEAD, ["Reports", "Notices", "Help"]),
        (roles.HOD, ["Notices", "Search", "Help"]),
        (roles.PRINCIPAL, ["Search", "Help"]),
        (roles.CHAIRMAN, []),
        (roles.MENTOR, ["Notices", "Help"]),
        (roles.REVIEWER, []),
        (roles.STUDENT, []),
    ],
)
def test_a_phone_shows_five_buttons_at_most(role, behind):
    assert [area["label"] for area in behind_more(menu_areas(menu_for(role, "/")))] == behind


def test_an_inner_page_marks_its_area():
    areas = menu_areas(menu_for(roles.REVIEWER, "/evaluations/1/43/reviewer/"))
    assert [a["label"] for a in areas if a["active"]] == ["Reviews"]
    assert not any(a["active"] for a in menu_areas(menu_for(roles.REVIEWER, "/not-a-menu-page/")))


@pytest.mark.parametrize(
    "role, path, page",
    [
        (roles.ADMIN, "/semesters/1/milestones/", "Semester Setup"),
        (roles.HEAD, "/semesters/1/closure/", "Semester Setup"),
        (roles.HEAD, "/evaluations/review/3/", "Results"),
        (roles.HEAD, "/dashboard/batches/", "Dashboard"),
        (roles.MENTOR, "/milestones/review/7/", "Pending approvals"),
        (roles.HOD, "/hod/sections/2/", "Dashboard"),
        (roles.PRINCIPAL, "/hod/sections/2/", "Dashboard"),
        (roles.PRINCIPAL, "/projects/9/", "Dashboard"),
        (roles.PRINCIPAL, "/chairman/projects/9/", "Chairman's page"),
        (roles.HEAD, "/chairman/projects/", "Chairman's page"),
        (roles.CHAIRMAN, "/chairman/", "Student projects"),
        (roles.CHAIRMAN, "/chairman/projects/9/", "Projects"),
        (roles.STUDENT, "/projects/9/", "My Project"),
    ],
)
def test_a_page_at_another_address_keeps_the_link_it_opens_from(role, path, page):
    assert [(e["label"], e["current"]) for e in menu_for(role, path) if e["active"]] == [(page, "true")]


def test_every_icon_is_drawn():
    names = set(navigation.AREA_ICONS.values()) | {item.icon for items in navigation.NAV.values() for item in items}
    for name in names:
        html = Template("{% load apms %}{% menu_icon name %}{% menu_icon name solid=True %}").render(
            Context({"name": name})
        )
        assert html.count('class="menu-icon"') == html.count('class="menu-pin"') == 2
        assert html.count("<svg") == html.count('aria-hidden="true"') == 4


def _nav(client, make_user, role, url="/"):
    client.force_login(make_user(roles=[role], must_change_password=False))
    html = client.get(url).content.decode()
    return html, html.split('<nav class="menu', 1)[1].split("</nav>", 1)[0]


def test_an_area_opens_its_pages_and_a_single_page_is_a_link(client, make_user):
    _, nav = _nav(client, make_user, roles.ADMIN)
    assert nav.count("<details") == 9  # seven areas with several pages, Help, and More
    assert re.search(r'<li class="is-here is-lit">\s*<a class="menu-button" href="/" aria-current="page">', nav)
    people = nav.split("<span>People</span></summary>", 1)[1].split("</details>", 1)[0]
    assert 'href="/students/"' in people and "<span>Import Users</span>" in people


def test_the_current_page_and_its_area_are_marked_once(client, make_user):
    _, nav = _nav(client, make_user, roles.ADMIN, "/audit/")
    assert nav.count('aria-current="page"') == 1
    assert '<a class="menu-cell is-lit" href="/audit/" aria-current="page">' in nav
    here = re.findall(r'<li class="[^"]*is-here is-lit[^"]*">.*?class="menu-button".*?<span>([^<]+)</span>', nav, re.S)
    assert here == ["More", "System"]  # More on a phone, where System is behind it


def test_bars_at_the_bottom_of_a_page_stay_above_the_phone_menu():
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    bars = (".ms-foot.is-ready", ".rv-actions", ".req-foot", ".pick-foot", ".eval-completion", ".pd-bar")
    for bar in bars:
        rules = re.findall(r"(?:^|[,}\s])" + re.escape(bar) + r"\s*\{([^}]*)\}", css)
        places = [place for rule in rules for place in re.findall(r"(?<![-\w])bottom:([^;]*)", rule)]
        assert places and all("var(--menu-bar)" in place for place in places), (bar, places)  # phone rules included
    assert "inset: auto .75rem calc(.75rem + var(--menu-bar))" in css  # Move a student, on a phone
    assert "--menu-bar: 0px" in css and "--menu-bar: calc(4rem + env(safe-area-inset-bottom))" in css


def test_an_older_browser_still_shows_the_menu(client, make_user):
    """Chrome 109 is the last one for Windows 7 and has no oklch(): without a plain colour the strip is white on white.
    Firefox 115 has no :has(): the phone bar must not need it for its height."""
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    menu = css[css.index("/* Menu (") : css.index("/* Page header")]
    plain = re.sub(r"@supports \(color: oklch\(from red l c h\)\) \{.*?\n\}", "", menu, flags=re.S)
    assert plain != menu and "oklch(" not in plain and re.search(r"--menu-cloth: #\w{6};", plain)
    assert not re.search(r":has\([^{]*\{[^}]*--menu-bar:", menu)
    html, nav = _nav(client, make_user, roles.ADMIN)
    assert '<div class="page has-menu' in html and "oklch(" not in nav


def test_the_menu_does_not_wait_for_the_big_library(client, make_user):
    """An area opened before menu.js runs has its panel at the top of the screen, so the script comes first."""
    html, _ = _nav(client, make_user, roles.ADMIN)
    assert html.index("/js/menu.") < html.index("/js/tabler.min.")
