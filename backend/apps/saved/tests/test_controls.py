import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.batches.models import Batch
from apps.projects.models import Project
from apps.saved import controls, services
from apps.saved.models import Bookmark


@pytest.fixture
def many(project):
    """Thirty more Batches of the same Mentor and Section."""

    def _make(n):
        b = project.batch
        for number in range(b.number + 1, b.number + 1 + n):
            Batch.objects.create(offering=b.offering, mentor_assignment=b.mentor_assignment, number=number)
        return list(Project.objects.order_by("batch__number"))

    return _make


def queries(run):
    with CaptureQueriesContext(
        connection,
    ) as captured:
        run()
    return len(captured)


def test_states_use_the_same_number_of_queries_for_5_and_30_projects(people, many):
    projects = many(30)
    for name in ("owner", "cse_hod", "cse_student", "admin"):
        user = getattr(people, name)
        user.role_codes()
        counts = {queries(lambda n=n: controls.states(user, projects[:n])) for n in (5, 30)}  # noqa: B023
        assert len(counts) == 1, name


def test_bookmarks_page_uses_the_same_number_of_queries_as_it_grows(signed_in, people, many):
    projects = many(29)
    client = signed_in(people.owner)
    url = reverse("saved:bookmarks")
    for p in projects[:5]:
        services.set_bookmark(people.owner, p, True)
    client.get(url)
    few = queries(lambda: client.get(url))
    for p in projects[5:]:
        services.set_bookmark(people.owner, p, True)
    assert queries(lambda: client.get(url)) == few


def test_search_appears_after_30_bookmarks(signed_in, people, many):
    client, url = signed_in(people.owner), reverse("saved:bookmarks")
    rows = [Bookmark(user=people.owner, project=p) for p in many(30)]
    Bookmark.objects.bulk_create(rows[:30])
    assert 'id="saved-q"' not in client.get(url).content.decode()
    Bookmark.objects.bulk_create(rows[30:])
    html = client.get(url).content.decode()
    assert 'id="saved-q"' in html and "1–30 of 31" in html


@pytest.mark.parametrize("where", ["list", "titles", "hod_section", "detail"])
def test_each_page_has_a_bookmark_button(signed_in, people, project, where):
    user = people.cse_hod if where == "hod_section" else people.owner
    url = {
        "list": reverse("projects:list"),
        "titles": reverse("reports:titles"),
        "hod_section": reverse("dashboard:hod_section", args=[project.batch.offering_id]),
        "detail": reverse("projects:detail", args=[project.pk]),
    }[where]
    client, button = signed_in(user), f'formaction="{reverse("saved:bookmark", args=[project.pk])}"'
    html = client.get(url).content.decode()
    assert button in html and html.count('id="saved-form"') == 1 and 'aria-pressed="false"' in html
    services.set_bookmark(user, project, True)
    assert 'aria-pressed="true"' in client.get(url).content.decode()


@pytest.mark.parametrize("fmt", ["print", "xlsx"])
def test_titles_exports_have_no_buttons(signed_in, people, project, fmt):
    response = signed_in(people.owner).get(reverse("reports:titles"), {"format": fmt})
    assert response.status_code == 200 and b"saved-form" not in response.content


def test_following_and_shortlist_tabs_use_the_same_queries_as_they_grow(signed_in, people, many):
    projects = many(29)
    client = signed_in(people.owner)
    for name, add in (
        ("following", lambda p: services.set_follow(people.owner, p, True)),
        (
            "shortlists",
            lambda p: services.save_shortlist(people.owner, None, name=f"List {p.pk}", sharing="INSTITUTION"),
        ),
    ):
        url = reverse(f"saved:{name}")
        for p in projects[:5]:
            add(p)
        client.get(url)
        few = queries(lambda url=url: client.get(url))
        for p in projects[5:]:
            add(p)
        assert queries(lambda url=url: client.get(url)) == few, name
