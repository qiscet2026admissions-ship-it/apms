"""The Principal's Projects: the list and the whole page of each project, at APMS's own addresses (BR-346)."""

import re
from html import unescape

import pytest
from django.urls import resolve, reverse

from apps.batches.models import Batch
from apps.core import roles
from apps.dashboard import chairman_project as page
from apps.dashboard import chairman_projects as listed
from apps.dashboard.tests.chairman_fixtures import (  # noqa: F401  (fixtures)
    chairman,
    college,
    main,
    prime_world,
    principal,
    run,
)
from apps.dashboard.tests.test_chairman import show
from apps.dashboard.tests.test_chairman_project import full  # noqa: F401  (fixture)
from apps.projects.models import Project
from apps.saved.models import Bookmark

pytestmark = pytest.mark.usefixtures("file_root")
LIST = "/projects/"
TITLES = ("/reports/project/", "/reports/project/trl/", "/reports/project/achievements/", "/reports/titles/?year=")


def body(html):
    """The words of the page below its title and its buttons."""
    return main("<main" + html[html.index('class="adm ch"') :])


def links(html):
    """{address: words} of the links on the page itself, without the header and the menu."""
    found = re.findall(r'<a [^>]*href="(/[^"]*)"[^>]*>(.*?)</a>', html[html.index("<main") : html.index("</main>")])
    return {unescape(url): " ".join(unescape(re.sub(r"<[^>]+>", " ", words)).split()) for url, words in found}


def opened(client, user, project, query=""):
    html = show(client, user, roles.PRINCIPAL, f"{LIST}{project.pk}/{query}")
    return html, links(html)


def test_the_list_is_the_chairmans_and_every_project_opens_from_it(client, college, chairman, principal):  # noqa: F811
    html = show(client, principal, roles.PRINCIPAL, LIST)
    words = main(html)
    assert words == main(show(client, chairman, roles.CHAIRMAN, reverse("dashboard:chairman_projects")))
    named = {url: title for url, title in links(html).items() if resolve(url.partition("?")[0]).url_name == "detail"}
    assert named == {f"{LIST}{p.pk}/": p.title or listed.UNTITLED for p in Project.objects.all()}
    client.force_login(principal)
    assert {client.get(url).status_code for url in named} == {200}


def test_a_projects_page_has_all_the_chairman_sees_of_it(client, full, chairman, principal):  # noqa: F811
    for project in full["project"].values():
        chairmans = show(client, chairman, roles.CHAIRMAN, reverse("dashboard:chairman_project", args=[project.pk]))
        assert body(opened(client, principal, project)[0]) == body(chairmans)


def test_no_link_of_the_principals_pages_leads_to_the_chairmans(client, full, principal):  # noqa: F811
    a = full["project"]["A"]
    around = opened(client, principal, a, "?order=title")[1]
    lists = {url for url in around if url.startswith((LIST, "/chairman/"))}
    assert lists == {
        f"{LIST}?order=title",
        f"{LIST}?branch={a.batch.offering.branch_id}",
        f"{LIST}?field={a.domain_id}",
        f"{LIST}{full['project']['P1'].pk}/?order=title",
        f"{LIST}{full['project']['P2'].pk}/?order=title",
    }
    found = links(show(client, principal, roles.PRINCIPAL, f"{LIST}?tab=earned&order=title"))
    assert not [url for url in found if url.startswith("/chairman/")]
    assert f"{LIST}{a.pk}/?tab=earned&order=title" in found


def test_a_project_opened_from_its_section_leads_back_there_and_to_the_next_batch(client, college, principal):  # noqa: F811
    first, second = college["b1"], college["b2"]

    def back(batch):
        return f"/hod/sections/{batch.offering_id}/?batch={batch.pk}#batch-{batch.pk}"

    section = links(show(client, principal, roles.PRINCIPAL, f"/hod/sections/{first.offering_id}/"))
    assert section[f"{LIST}{first.project.pk}/?list=section"].startswith("Open project")

    html, around = opened(client, principal, first.project, "?list=section")
    assert around[back(first)] == "‹ Section II" and html.count(f'href="{back(first)}"') == 1
    assert around[f"{LIST}{second.project.pk}/?list=section"].startswith("Next")
    around = opened(client, principal, second.project, "?list=section")[1]
    assert around[f"{LIST}{first.project.pk}/?list=section"].startswith("Previous")
    # From anywhere else the Section is one click away too
    assert opened(client, principal, first.project)[1][back(first)] == "IV Year · Section II · Batch 1"


def test_only_the_principal_gets_the_way_to_the_section(client, college, chairman):  # noqa: F811
    url = reverse("dashboard:chairman_project", args=[college["project"]["A"].pk])
    for query in ("", "?list=section"):
        found = links(show(client, chairman, roles.CHAIRMAN, url + query))
        assert not [link for link in found if link.startswith("/hod/")]
        assert found[reverse("dashboard:chairman_projects")] == "‹ Projects"


def test_a_link_to_a_tab_leads_to_that_part_of_the_page(client, full, principal):  # noqa: F811
    a = full["project"]["A"]
    html = opened(client, principal, a)[0]
    for tab in ("problem", "milestones", "final", "trl", "reviews", "results", "progress", "discussion"):
        response = client.get(f"{LIST}{a.pk}/?tab={tab}")
        assert response.status_code == 302, tab
        url, _, part = response["Location"].partition("#")
        assert url == f"{LIST}{a.pk}/" and html.count(f'id="{part}"') == 1, tab
    for tab in ("overview", "achievements", "x"):  # the top of the page
        assert client.get(f"{LIST}{a.pk}/?tab={tab}").status_code == 200, tab


def test_the_principal_saves_a_project_and_the_chairmans_page_has_no_such_button(
    client,
    college,  # noqa: F811
    chairman,  # noqa: F811
    principal,  # noqa: F811
):
    a = college["project"]["A"]
    html = opened(client, principal, a)[0]
    for name in ("bookmark", "follow", "add_to_shortlist"):
        assert reverse(f"saved:{name}", args=[a.pk]) in html
    client.post(reverse("saved:bookmark", args=[a.pk]), {"on": "1", "next": f"{LIST}{a.pk}/"})
    assert Bookmark.objects.filter(user=principal, project=a).exists()
    assert "Bookmarked" in opened(client, principal, a)[0]
    html = show(client, chairman, roles.CHAIRMAN, reverse("dashboard:chairman_project", args=[a.pk]))
    assert "/saved/" not in html and "Bookmark" not in html


def test_every_title_in_project_titles_opens_its_project(client, college, principal):  # noqa: F811
    found = links(show(client, principal, roles.PRINCIPAL, "/reports/titles/?year="))
    assert {f"{LIST}{p.pk}/": p.title or "Not set" for p in Project.objects.all()}.items() <= found.items()


def test_every_title_in_the_reports_opens_its_project(client, college, principal):  # noqa: F811
    found = links(show(client, principal, roles.PRINCIPAL, "/reports/project/"))
    titles = {f"{LIST}{p.pk}/?list=reports": p.title or listed.UNTITLED for p in Project.objects.all()}
    assert titles.items() <= found.items()


@pytest.mark.parametrize("path", TITLES)
def test_the_reports_of_the_other_roles_stay_as_they_are(client, college, head, make_user, path):  # noqa: F811
    for role, user in ((roles.HEAD, head), (roles.ADMIN, make_user("ADM_T", roles=[roles.ADMIN]))):
        html = show(client, user, role, path)
        assert "Smart Irrigation" in html
        assert not [url for url in links(html) if re.fullmatch(r"/projects/\d+/", url)], role


def test_a_title_found_by_the_search_opens_the_project(client, college, principal):  # noqa: F811
    a = college["project"]["A"]
    found = links(show(client, principal, roles.PRINCIPAL, "/hod/search/?q=irrigation"))
    assert "Smart Irrigation" in found[f"{LIST}{a.pk}/"]


def test_a_project_of_a_semester_that_has_not_started_stays_closed(client, college, principal, semester):  # noqa: F811
    client.force_login(principal)
    assert client.get(f"{LIST}999999/").status_code == 404
    type(semester).objects.filter(pk=semester.pk).update(status=type(semester).Status.CONFIGURATION)
    assert client.get(f"{LIST}{college['project']['A'].pk}/").status_code == 403


def test_the_way_to_a_section_needs_no_more_than_its_batches(college, principal):  # noqa: F811
    """A Section's list holds its own Batches only, by number."""
    b1 = Batch.objects.get(pk=college["b1"].pk)
    ctx = page.project_page(
        principal, page.projects().get(pk=b1.project.pk), {"list": "section"}, pages=listed.PRINCIPALS
    )
    assert ctx["previous"] is None and ctx["next"]["url"] == f"{LIST}{college['b2'].project.pk}/?list=section"
