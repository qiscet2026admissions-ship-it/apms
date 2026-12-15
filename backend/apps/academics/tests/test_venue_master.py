import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.batches import services as batches
from apps.core import roles
from apps.reviews.models import Venue


@pytest.fixture
def admin(make_user):
    return make_user("EMP0001", roles=[roles.ADMIN])


def test_master_data_lists_venues(client, admin, db):
    Venue.objects.create(name="Lab 3", capacity=60)
    client.force_login(admin)
    html = client.get(reverse("academics:master_data")).content.decode()
    assert "Venues" in html and "Lab 3" in html and reverse("academics:master_add", args=["venue"]) in html


def test_admin_adds_and_edits_a_venue(client, admin, db):
    client.force_login(admin)
    client.post(reverse("academics:master_add", args=["venue"]), {"name": "  Seminar Hall ", "capacity": "120"})
    venue = Venue.objects.get(name="Seminar Hall")
    assert venue.capacity == 120 and venue.active
    client.post(reverse("academics:master_edit", args=["venue", venue.pk]), {"name": "Seminar Hall A", "capacity": ""})
    venue.refresh_from_db()
    assert (venue.name, venue.capacity) == ("Seminar Hall A", None)
    assert AuditLog.objects.filter(action_code="venue.create").exists()
    assert AuditLog.objects.filter(action_code="venue.edit").exists()


@pytest.mark.parametrize(
    "data, message",
    [({"name": "Lab 3"}, "already exists"), ({"name": "Hall", "capacity": "0"}, "greater than or equal to 1")],
)
def test_venue_form_rejects_duplicates_and_zero_seats(client, admin, db, data, message):
    Venue.objects.create(name="Lab 3")
    client.force_login(admin)
    before = Venue.objects.count()
    response = client.post(reverse("academics:master_add", args=["venue"]), data)
    assert message in response.content.decode()
    assert Venue.objects.count() == before


def test_admin_deactivates_and_deletes_an_unused_venue(client, admin, db):
    venue = Venue.objects.create(name="Lab 9")
    client.force_login(admin)
    client.post(reverse("academics:master_toggle", args=["venue", venue.pk]))
    venue.refresh_from_db()
    assert not venue.active
    client.post(reverse("academics:master_delete", args=["venue", venue.pk]))
    assert not Venue.objects.filter(pk=venue.pk).exists()
    assert AuditLog.objects.filter(action_code="venue.delete", entity_id=venue.pk).exists()


def test_a_venue_in_use_is_kept(client, admin, review_world):
    w = review_world
    batches.set_venue(w["head"], w["b1"], w["venue"])
    client.force_login(admin)
    response = client.post(reverse("academics:master_delete", args=["venue", w["venue"].pk]), follow=True)
    assert Venue.objects.filter(pk=w["venue"].pk).exists()
    assert "is in use. Deactivate it instead." in response.content.decode()


def test_branches_cannot_be_deleted(client, admin, master):
    client.force_login(admin)
    assert client.post(reverse("academics:master_delete", args=["branch", master["ece"].pk])).status_code == 404


def test_head_cannot_change_venues(client, make_user, db):
    venue = Venue.objects.create(name="Lab 3")
    client.force_login(make_user(roles=[roles.HEAD]))
    assert client.get(reverse("academics:master_add", args=["venue"])).status_code == 403
    assert client.post(reverse("academics:master_delete", args=["venue", venue.pk])).status_code == 403
    assert Venue.objects.filter(pk=venue.pk).exists()
