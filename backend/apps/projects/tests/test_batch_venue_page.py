"""The Venue line on the project page and the Mentor/Head form that sets it."""

import pytest
from django.urls import reverse


def _url(batch):
    return reverse("projects:detail", args=[batch.project.pk])


def test_page_shows_not_set_until_a_venue_is_chosen(client, review_world):
    w = review_world
    client.force_login(w["kumar"])
    html = client.get(_url(w["b1"])).content.decode()
    assert "Batch lab / room" in html and "Not set" in html


def test_own_mentor_sees_the_venue_form_and_saves_it(client, review_world):
    w = review_world
    b1, lab3 = w["b1"], w["venue"]
    client.force_login(w["kumar"])
    assert 'name="action" value="venue"' in client.get(_url(b1)).content.decode()
    resp = client.post(_url(b1), {"action": "venue", "venue": lab3.pk}, follow=True)
    assert "Lab 3" in resp.content.decode()
    b1.refresh_from_db()
    assert b1.venue == lab3


def test_other_roles_see_the_venue_but_no_form(client, review_world):
    w = review_world
    b1 = w["b1"]
    b1.venue = w["venue"]
    b1.save()
    for user in (w["shah"].user, w["students"][0].user):
        client.force_login(user)
        resp = client.get(_url(b1))
        if resp.status_code != 200:
            continue
        html = resp.content.decode()
        assert "Lab 3" in html
        assert 'value="venue"' not in html


def test_empty_choice_clears_the_venue(client, review_world):
    w = review_world
    b1 = w["b1"]
    b1.venue = w["venue"]
    b1.save()
    client.force_login(w["kumar"])
    client.post(_url(b1), {"action": "venue", "venue": ""})
    b1.refresh_from_db()
    assert b1.venue is None


def test_non_numeric_choice_does_not_crash(client, review_world):
    w = review_world
    client.force_login(w["kumar"])
    assert client.post(_url(w["b1"]), {"action": "venue", "venue": "abc"}).status_code == 302


def test_inactive_current_venue_stays_selected(client, review_world):
    w = review_world
    b1, lab3 = w["b1"], w["venue"]
    b1.venue = lab3
    b1.save()
    lab3.active = False
    lab3.save()
    client.force_login(w["kumar"])
    html = client.get(_url(b1)).content.decode()
    assert f'value="{lab3.pk}" selected' in html


@pytest.mark.parametrize("value", ["abc", "999999"])
def test_unresolved_choice_leaves_the_venue_and_shows_the_error(client, review_world, value):
    w = review_world
    b1 = w["b1"]
    b1.venue = w["venue"]
    b1.save()
    client.force_login(w["kumar"])
    resp = client.post(_url(b1), {"action": "venue", "venue": value}, follow=True)
    b1.refresh_from_db()
    assert b1.venue == w["venue"]
    html = resp.content.decode()
    assert "Choose an active venue." in html
    assert "Venue saved." not in html
