import pytest
from django.urls import reverse

from apps.core import roles
from apps.core.navigation import menu_for
from apps.saved.models import Shortlist


@pytest.mark.parametrize("role", roles.EXCEPT_CHAIRMAN)
def test_every_role_has_saved_projects_in_the_sidebar(role, db):
    item = next(i for i in menu_for(role, "/saved/following/") if i["label"] == "Saved Projects")
    assert item["href"] == "/saved/" and item["active"]


@pytest.mark.parametrize("name", ["bookmarks", "following", "shortlists"])
def test_signed_out_is_sent_to_sign_in(client, db, name):
    response = client.get(reverse(f"saved:{name}"))
    assert response.status_code == 302 and "/login/" in response["Location"]


def test_student_has_no_shortlists_tab_until_one_is_shared(signed_in, people):
    client = signed_in(people.cse_student)
    tab = f'href="{reverse("saved:shortlists")}"'
    assert tab not in client.get(reverse("saved:bookmarks")).content.decode()
    Shortlist.objects.create(owner=people.owner, name="Best", sharing="INSTITUTION", students=True)
    assert tab in client.get(reverse("saved:bookmarks")).content.decode()


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("bookmarks", "No bookmarks yet. Use the bookmark button on any project."),
        ("following", "You are not following any projects."),
        ("shortlists", "No shortlists yet."),
    ],
)
def test_empty_tabs_say_so(signed_in, people, name, text):
    assert text in signed_in(people.owner).get(reverse(f"saved:{name}")).content.decode()
