import datetime

from django.urls import reverse
from pytest_django.asserts import assertContains, assertRedirects

from apps.core import roles
from apps.core.navigation import menu_for
from apps.stock.models import ProjectRoom, StockItem, StockLine


def test_project_rooms_menu_is_only_for_writers():
    url = reverse("stock:dashboard")
    groups = {roles.ADMIN: "System", roles.HEAD: "Share", roles.MENTOR: "Explore"}
    for role, group in groups.items():
        entry = next(entry for entry in menu_for(role, url) if entry["href"] == url)
        assert entry["label"] == "Project rooms"
        assert entry["group"] == group and entry["quiet"] and entry["current"] == "page"
    for role in (roles.REVIEWER, roles.STUDENT):
        assert all(entry["href"] != url for entry in menu_for(role, "/"))


def test_reviewer_and_student_cannot_open_the_register(client, make_user):
    client.force_login(make_user("EMP1102", roles=[roles.REVIEWER]))
    assert client.get(reverse("stock:dashboard")).status_code == 403
    client.force_login(make_user("22CS041", roles=[roles.STUDENT]))
    assert client.get(reverse("stock:dashboard")).status_code == 403


def test_week_page_shows_the_gap_and_stays_editable(client, make_user):
    mentor = make_user("EMP2006", roles=[roles.MENTOR], full_name="K. Menon")
    client.force_login(mentor)
    room = ProjectRoom.objects.get(code="G205")
    opened = client.post(reverse("stock:week_new"), {"room": room.pk, "ending_on": "2026-01-14"})
    week_url = opened.url
    assertRedirects(opened, week_url)
    amplifier = StockItem.objects.get(name="Amplifier")
    saved = client.post(
        week_url,
        {
            f"opening-{amplifier.pk}": "1",
            f"received-{amplifier.pk}": "1",
            f"closing-{amplifier.pk}": "5",
            f"physical_count-{amplifier.pk}": "4",
            "signer_name": "Menon",
        },
    )
    assertRedirects(saved, week_url)
    body = client.get(week_url).content.decode()
    assert "Formula closing 2." in body
    assert "Difference 3." in body
    assert "Variance -1." in body
    assert "Menon" in body
    again = client.post(week_url, {f"closing-{amplifier.pk}": "8", "signer_name": "Menon"})
    assertRedirects(again, week_url)
    assert StockLine.objects.get(week__room=room, item=amplifier).closing == 8


def test_movement_page_fills_both_weeks(client, make_user):
    mentor = make_user("EMP2006", roles=[roles.MENTOR])
    client.force_login(mentor)
    source = ProjectRoom.objects.get(code="C002")
    destination = ProjectRoom.objects.get(code="G205")
    item = StockItem.objects.get(name="Hand Mic")
    saved = client.post(
        reverse("stock:movement_new"),
        {
            "moved_on": "2026-03-02",
            "item": item.pk,
            "quantity": "3",
            "source": source.pk,
            "destination": destination.pk,
            "reason": "Borrowed for the demo",
            "issued_by_name": "Menon",
            "received_by_name": "Iyer",
        },
    )
    assertRedirects(saved, reverse("stock:movements"))
    assertContains(client.get(reverse("stock:movements")), "Hand Mic")
    assert StockLine.objects.get(week__room=source, item=item).transfer_out == 3
    assert StockLine.objects.get(week__room=destination, item=item).transfer_in == 3
    assert StockLine.objects.get(week__room=source, item=item).week.ending_on == datetime.date(2026, 3, 2)


def test_mentor_cannot_open_the_catalog_and_the_head_can_add_a_room(client, make_user):
    client.force_login(make_user("EMP2006", roles=[roles.MENTOR]))
    assert client.get(reverse("stock:catalog")).status_code == 403
    client.force_login(make_user("EMP1001", roles=[roles.HEAD]))
    assertContains(client.get(reverse("stock:dashboard")), reverse("stock:catalog"))
    added = client.post(reverse("stock:add_room"), {"code": "Z9"})
    assertRedirects(added, reverse("stock:catalog"))
    assert ProjectRoom.objects.filter(code="Z9").exists()
