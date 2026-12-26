"""The Chairman's Projects: every project as a list to search (BR-346)."""

import re

import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.core import roles
from apps.dashboard import chairman_projects as listed
from apps.dashboard.tests.chairman_fixtures import (  # noqa: F401  (fixtures)
    NOW,
    at,
    chairman,
    college,
    finish,
    main,
    prime_world,
    principal,
    run,
    stop_the_clock,
    submit_marks,
)
from apps.dashboard.tests.test_chairman import chosen, show  # noqa: F401  (chosen is a fixture)
from apps.projects.models import Project
from apps.years.models import SemesterProject

pytestmark = pytest.mark.usefixtures("file_root")

ADVANCED = ["Blood Bank Finder", "Smart Irrigation", "Soil Sensor", "attendance Kiosk"]
UNTITLED = ["Untitled project"] * 2  # P3, then B


def titles(of, /, **params):
    return [row["title"] for row in listed.projects_page(of, params)["rows"]]


# ------------------------------------------------------------------ the list


def test_the_list_has_every_project_in_three_orders_those_without_a_title_last(college, semester):  # noqa: F811
    assert titles(semester) == ADVANCED + UNTITLED
    assert titles(semester, order="moved") == [
        "Smart Irrigation",
        "Soil Sensor",
        "Blood Bank Finder",
        "attendance Kiosk",
        *UNTITLED,
    ]
    assert titles(semester, order="title") == [
        "attendance Kiosk",
        "Blood Bank Finder",
        "Smart Irrigation",
        "Soil Sensor",
        *UNTITLED,
    ]


def test_with_the_same_stage_more_milestones_come_first(college, semester):  # noqa: F811
    Project.objects.filter(title__in=["Smart Irrigation", "Soil Sensor"]).update(current_trl=6)
    finish(college["project"]["P2"], at(9, 1), at(9, 2), at(9, 3))
    assert titles(semester)[1:3] == ["Soil Sensor", "Smart Irrigation"]


def test_the_list_shows_these_words_and_nothing_else(client, college, chairman):  # noqa: F811
    """A golden page from the tabs on: names, labels and numbers, and none of the Batches' own sentences."""
    text = main(show(client, chairman, roles.CHAIRMAN, reverse("dashboard:chairman_projects")))
    assert text.split(" Search ")[1] == " ".join(
        [
            "All 6 Ideas 3 Prototypes 2 Finished products 1 Achievements 3 Without a title 2",
            "Stage Project Field Branch Year Milestones Achievements",
            "Finished product Blood Bank Finder Web CSE, ECE, ME IV Year 3 of 3 Paper, UGC-CARE",
            "Prototype Smart Irrigation IoT CSE IV Year 2 of 3 Patent published",
            "Prototype Soil Sensor IoT ECE IV Year 1 of 3 Winner, National",
            "Idea attendance Kiosk Other ECE II Year 0 of 3",
            "Idea Untitled project Prime I · Batch 3 ME IV Year 0 of 3",
            "Idea Untitled project Section II · Batch 2 CSE IV Year 0 of 3",
        ]
    )


def test_each_filter_keeps_its_projects_and_the_tabs_count_the_rest(college, semester, master):  # noqa: F811
    def found(**params):
        ctx = listed.projects_page(semester, {key: str(value) for key, value in params.items()})
        return [c["title"] for c in ctx["rows"]], [tab["n"] for tab in ctx["tabs"]]

    iot, untitled = college["project"]["A"].domain_id, UNTITLED[:1]
    assert found() == (ADVANCED + UNTITLED, [6, 3, 2, 1, 3, 2])
    # A Prime Batch is found under each branch its students are from
    assert found(branch=master["ece"].pk) == (
        ["Blood Bank Finder", "Soil Sensor", "attendance Kiosk"],
        [3, 1, 1, 1, 2],
    )
    assert found(branch=master["me"].pk) == (["Blood Bank Finder", *untitled], [2, 1, 0, 1, 1, 1])
    assert found(year=master["years"][2].pk) == (["attendance Kiosk"], [1, 1, 0, 0, 0])
    assert found(field=iot) == (["Smart Irrigation", "Soil Sensor"], [2, 0, 2, 0, 2])
    # A tab changes the rows and leaves the numbers of all tabs alone
    assert found(stage="idea") == (["attendance Kiosk", *UNTITLED], [6, 3, 2, 1, 3, 2])
    assert found(stage="prototype") == (["Smart Irrigation", "Soil Sensor"], [6, 3, 2, 1, 3, 2])
    assert found(stage="finished", branch=master["cse"].pk) == (["Blood Bank Finder"], [3, 1, 1, 1, 2, 1])
    assert found(stage="earned", year=master["years"][4].pk) == (ADVANCED[:3], [5, 2, 2, 1, 3, 2])


def test_projects_without_a_title_have_a_tab_and_a_page_too(client, college, chairman, semester):  # noqa: F811
    url = reverse("dashboard:chairman_projects")
    text = main(show(client, chairman, roles.CHAIRMAN, f"{url}?stage=untitled"))
    assert text.split("Achievements ")[-1] == " ".join(
        [
            "Idea Untitled project Prime I · Batch 3 ME IV Year 0 of 3",
            "Idea Untitled project Section II · Batch 2 CSE IV Year 0 of 3",
        ]
    )
    b = reverse("dashboard:chairman_project", args=[college["project"]["B"].pk])
    text = main(show(client, chairman, roles.CHAIRMAN, f"{b}?stage=untitled"))
    assert text.startswith("‹ Projects Untitled project Computer Science · IV Year · Section II · Batch 2")
    assert text.endswith("Previous Untitled project Prime I · Batch 3")


def test_the_tab_for_projects_without_a_title_goes_once_there_are_none(client, college, chairman):  # noqa: F811
    url = reverse("dashboard:chairman_projects")
    assert f'href="{url}?stage=untitled"' in show(client, chairman, roles.CHAIRMAN, url)
    Project.objects.filter(title="").update(title="Another")
    assert "stage=untitled" not in show(client, chairman, roles.CHAIRMAN, url)


def test_an_earlier_semester_of_the_year_can_be_chosen(client, college, chairman, semester):  # noqa: F811
    url, a = reverse("dashboard:chairman_projects"), college["project"]["A"]
    assert 'name="semester"' not in show(client, chairman, roles.CHAIRMAN, url)  # there is one so far
    SemesterProject.objects.filter(pk=semester.pk).update(status=SemesterProject.Status.COMPLETED)
    SemesterProject.objects.update_or_create(
        academic_year=semester.academic_year,
        semester_no=2,
        defaults={"project_no": 2, "status": SemesterProject.Status.ACTIVE},
    )
    html = show(client, chairman, roles.CHAIRMAN, url)
    assert "No projects found" in html and f'<option value="{semester.pk}">Semester I</option>' in html
    html = show(client, chairman, roles.CHAIRMAN, f"{url}?semester={semester.pk}")
    page = f"{reverse('dashboard:chairman_project', args=[a.pk])}?semester={semester.pk}"
    assert "Smart Irrigation" in html and f'href="{page}"' in html
    html = show(client, chairman, roles.CHAIRMAN, page)
    assert f'<a href="{url}?semester={semester.pk}">‹ Projects</a>' in html and "Blood Bank Finder" in html


def test_a_search_finds_words_in_the_title_or_the_problem_and_never_a_person(college, semester):  # noqa: F811
    assert titles(semester, q="SOIL") == ["Smart Irrigation", "Soil Sensor"]  # "when the soil is dry"
    assert titles(semester, q=" guesswork   irrigation ") == ["Smart Irrigation"]
    assert titles(semester, q="hospital") == ["Blood Bank Finder"]
    student = User.objects.get(login_id="22CS001")
    for person in (student.login_id, student.full_name, college["kumar"].full_name, student.phone):
        assert titles(semester, q=person) == []


def test_made_up_choices_are_ignored(college, semester):  # noqa: F811
    huge = "9" * 30
    for value in ("abc", "-1", "0", huge, "<script>", "1; DROP", "\x00"):
        params = dict.fromkeys(("semester", "branch", "year", "field", "stage", "order", "page"), value)
        assert titles(semester, **params) == ADVANCED + UNTITLED, value
    assert titles(semester, q="\x00soil") == ["Smart Irrigation", "Soil Sensor"]
    assert titles(semester, q="soil " * 500) == ["Smart Irrigation", "Soil Sensor"]


def test_fifteen_projects_a_page_and_the_links_keep_the_choices(client, college, chairman, monkeypatch):  # noqa: F811
    assert listed.ROWS == 15
    monkeypatch.setattr(listed, "ROWS", 3)
    url, year = reverse("dashboard:chairman_projects"), college["master"]["years"][4].pk
    html = show(client, chairman, roles.CHAIRMAN, f"{url}?order=title")
    assert "1–3 of 6" in html and f'href="{url}?order=title&amp;page=2"' in html and ">Previous<" not in html
    html = show(client, chairman, roles.CHAIRMAN, f"{url}?order=title&page=99")
    assert "4–6 of 6" in html and f'href="{url}?order=title"' in html and ">Next<" not in html
    html = show(client, chairman, roles.CHAIRMAN, f"{url}?year={year}&q=soil&branch=abc")
    a = reverse("dashboard:chairman_project", args=[college["project"]["A"].pk])
    assert f'href="{a}?q=soil&amp;year={year}"' in html
    assert f'href="{url}?q=soil&amp;year={year}&amp;stage=prototype"' in html
    assert "1–2 of 2" not in html  # one page needs no page numbers


def test_the_filters_offer_what_the_semesters_projects_have(college, semester, master):  # noqa: F811
    selects = {s["name"]: s for s in listed.projects_page(semester, {"field": "", "order": "title"})["selects"]}
    # The code first: a narrow box shows only the start, and several branches begin with the same words
    assert [words for _, words in selects["branch"]["options"]] == [
        "CSE · Computer Science",
        "ECE · Electronics",
        "ME · Mechanical Engineering",
    ]
    assert [words for _, words in selects["year"]["options"]] == ["II Year", "IV Year"]
    assert [words for _, words in selects["field"]["options"]] == ["IoT", "Web", "Other"]
    assert selects["order"]["chosen"] == "title" and selects["branch"]["chosen"] == ""


def test_an_empty_list_says_so_and_leads_to_all_projects(client, college, chairman):  # noqa: F811
    url = reverse("dashboard:chairman_projects")
    html = show(client, chairman, roles.CHAIRMAN, f"{url}?q=zebra")
    assert "No projects found" in main(html) and "Without a title" not in main(html)
    assert re.search(rf'href="{url}">All projects</a>', html)


def test_with_no_title_or_no_semester_the_list_still_opens(client, college, chairman, semester):  # noqa: F811
    url = reverse("dashboard:chairman_projects")
    Project.objects.update(title="")
    text = main(show(client, chairman, roles.CHAIRMAN, url))
    assert text.count("Untitled project") == 6 and "All 6" in text and "Without a title 6" in text
    SemesterProject.objects.update(status=SemesterProject.Status.CONFIGURATION)
    assert main(show(client, chairman, roles.CHAIRMAN, url)) == "Projects No active semester"


def test_the_list_names_nobody(client, college, chairman):  # noqa: F811
    html = show(client, chairman, roles.CHAIRMAN, reverse("dashboard:chairman_projects"))
    for user in User.objects.exclude(pk=chairman.pk).exclude(phone=""):
        assert user.phone not in html and user.login_id not in html and f"{user.full_name}<" not in html


def test_who_may_open_projects(client, college, chairman, principal):  # noqa: F811
    urls = [
        reverse("dashboard:chairman_projects"),
        reverse("dashboard:chairman_project", args=[college["project"]["A"].pk]),
    ]
    for url in urls:
        for user, role in (
            (college["head"], roles.HEAD),
            (principal, roles.PRINCIPAL),
            (college["admin"], roles.ADMIN),
        ):
            assert "Smart Irrigation" in show(client, user, role, url)
        for user in (college["kumar"], college["hod_a"].user, User.objects.get(login_id="22CS001")):
            client.force_login(user)
            assert client.get(url).status_code == 403
        client.force_login(chairman)
        assert client.post(url).status_code == 405
