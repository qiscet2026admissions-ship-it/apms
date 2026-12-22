"""Set a room for one Batch or a whole Section from the project page."""

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.batches.models import Batch, MentorAssignment, SectionOffering
from apps.core import roles
from apps.projects.models import Project
from apps.reviews.models import Venue


def _url(batch):
    return reverse("projects:detail", args=[batch.project.pk])


def test_page_shows_not_set_until_a_venue_is_chosen(client, review_world):
    w = review_world
    client.force_login(w["kumar"])
    html = client.get(_url(w["b1"])).content.decode()
    assert "Batch room" in html and "Not set" in html


def test_own_mentor_sees_the_venue_form_and_saves_it(client, review_world):
    w = review_world
    b1, lab3 = w["b1"], w["venue"]
    client.force_login(w["kumar"])
    assert 'name="action" value="venue"' in client.get(_url(b1)).content.decode()
    resp = client.post(_url(b1), {"action": "venue", "venue": lab3.pk}, follow=True)
    assert "Lab 3" in resp.content.decode()
    b1.refresh_from_db()
    assert b1.venue == lab3
    w["b2"].refresh_from_db()
    assert w["b2"].venue is None


def test_head_saves_one_room_for_the_entire_section(client, review_world, master):
    w = review_world
    lab4 = Venue.objects.create(name="Lab 4")
    w["o"].batches.filter(pk=w["b2"].pk).update(venue=lab4)
    other_offering = SectionOffering.objects.create(
        semester=w["semester"], year=w["o"].year, branch=master["ece"], section=w["o"].section
    )
    assignment = MentorAssignment.objects.create(offering=other_offering, faculty=w["b1"].mentor, assigned_by=w["head"])
    other_batch = Batch.objects.create(offering=other_offering, mentor_assignment=assignment, number=1, venue=lab4)

    client.force_login(w["head"])
    url = _url(w["b1"])
    assert "Save for section" in client.get(url).content.decode()
    data = {"action": "venue", "scope": "section", "venue": w["venue"].pk}
    response = client.post(url, data, follow=True)
    assert "Venue saved for all batches in this section." in response.content.decode()
    assert list(w["o"].batches.values_list("venue_id", flat=True)) == [w["venue"].pk] * 2
    assert f'value="{w["venue"].pk}" selected' in client.get(_url(w["b2"])).content.decode()
    other_batch.refresh_from_db()
    assert other_batch.venue == lab4

    client.post(url, data)
    logs = AuditLog.objects.filter(action_code="batch.set_venue")
    assert dict(logs.values_list("entity_id", "old_value")) == {w["b1"].pk: "", w["b2"].pk: "Lab 4"}
    assert logs.count() == 2


def test_mentor_can_clear_the_section_room_when_all_batches_are_theirs(client, review_world):
    w = review_world
    w["o"].batches.update(mentor_assignment=w["b1"].mentor_assignment, venue=w["venue"])
    client.force_login(w["kumar"])
    url = _url(w["b1"])
    assert "Save for section" in client.get(url).content.decode()

    client.post(url, {"action": "venue", "scope": "section", "venue": ""})
    assert not w["o"].batches.filter(venue__isnull=False).exists()


def test_either_section_mentor_can_set_or_change_the_shared_room(client, review_world):
    w = review_world
    lab4 = Venue.objects.create(name="Lab 4")
    url = _url(w["b1"])

    client.force_login(w["kumar"])
    html = client.get(url).content.decode()
    assert "Save for section" in html
    assert "Save for this batch" in html
    client.post(url, {"action": "venue", "scope": "section", "venue": w["venue"].pk})
    assert set(w["o"].batches.values_list("venue_id", flat=True)) == {w["venue"].pk}

    client.force_login(w["menon"])
    html = client.get(url).content.decode()
    assert "Save for section" in html
    assert "Save for this batch" not in html
    response = client.post(url, {"action": "venue", "venue": lab4.pk}, follow=True)
    assert "You can change only your own Batches." in response.content.decode()
    assert set(w["o"].batches.values_list("venue_id", flat=True)) == {w["venue"].pk}

    response = client.post(url, {"action": "venue", "scope": "section", "venue": lab4.pk}, follow=True)
    assert "Venue saved for all batches in this section." in response.content.decode()
    assert set(w["o"].batches.values_list("venue_id", flat=True)) == {lab4.pk}
    assert AuditLog.objects.filter(action_code="batch.set_venue", user=w["menon"]).count() == 2


def test_section_mentor_can_set_the_room_if_the_only_batch_belongs_to_their_colleague(client, section, batch):
    venue = Venue.objects.create(name="Lab 3")
    client.force_login(section["menon"])
    url = _url(batch)
    assert "Save for section" in client.get(url).content.decode()

    client.post(url, {"action": "venue", "scope": "section", "venue": venue.pk})
    batch.refresh_from_db()
    assert batch.venue == venue


def test_section_save_requires_an_active_mentor_assignment_in_that_section(client, review_world, master):
    w = review_world
    reviewer = w["shah"]
    reviewer.user.grant_role(roles.MENTOR)
    MentorAssignment.objects.create(offering=w["o"], faculty=reviewer, assigned_by=w["head"], active=False)
    other_offering = SectionOffering.objects.create(
        semester=w["semester"], year=w["o"].year, branch=master["ece"], section=w["o"].section
    )
    MentorAssignment.objects.create(offering=other_offering, faculty=reviewer, assigned_by=w["head"])

    client.force_login(reviewer.user)
    url = _url(w["b1"])
    response = client.get(url)
    assert response.status_code == 200
    assert "Save for section" not in response.content.decode()

    response = client.post(url, {"action": "venue", "scope": "section", "venue": w["venue"].pk}, follow=True)
    assert "You are not a Mentor of this Section." in response.content.decode()
    assert not w["o"].batches.filter(venue__isnull=False).exists()
    assert not AuditLog.objects.filter(action_code="batch.set_venue").exists()


def test_section_save_checks_for_projects_closed_since_the_page_loaded(client, review_world):
    w = review_world
    client.force_login(w["kumar"])
    url = _url(w["b1"])
    assert "Save for section" in client.get(url).content.decode()
    Project.objects.filter(batch=w["b2"]).update(status=Project.Status.COMPLETED)

    response = client.post(url, {"action": "venue", "scope": "section", "venue": w["venue"].pk}, follow=True)
    assert "A project in this Section is closed and locked." in response.content.decode()
    assert "Save for section" not in response.content.decode()
    assert not w["o"].batches.filter(venue__isnull=False).exists()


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
