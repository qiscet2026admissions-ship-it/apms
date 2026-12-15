import datetime

import pytest

from apps.audit.models import AuditLog
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.reviews.models import Venue
from apps.stock import services
from apps.stock.models import Movement, ProjectRoom, StockItem, StockLine


def _room(code):
    return ProjectRoom.objects.get(code=code)


def _item(name="Amplifier"):
    return StockItem.objects.get(name=name)


def _movement(actor, **overrides):
    fields = {
        "item": _item(),
        "quantity": 2,
        "source": _room("C002"),
        "destination": _room("G205"),
        "moved_on": datetime.date(2026, 1, 10),
        "reason": "Review setup",
        "condition": "Working",
        "issued_by": "Kumar",
        "received_by": "Menon",
    }
    return services.save_movement(actor, None, **(fields | overrides))


@pytest.mark.django_db
@pytest.mark.django_db
def test_catalog_is_seeded_and_each_room_is_a_review_venue():
    from apps.reviews.forms_schedule import SessionForm

    assert ProjectRoom.objects.count() == 14
    assert StockItem.objects.count() == 11
    assert list(ProjectRoom.objects.values_list("code", flat=True)[:2]) == ["BP1", "BP2"]
    room = ProjectRoom.objects.get(code="C002")
    venue = Venue.objects.get(project_room=room)
    assert venue.active and venue.name == "C002"
    assert room in [choice.project_room for choice in SessionForm().fields["venue"].queryset]


def test_typed_closing_can_differ_from_the_formula(make_user):
    mentor = make_user("EMP2006", roles=[roles.MENTOR])
    room = _room("G205")
    week = services.open_week(mentor, room, datetime.date(2026, 1, 14))
    amplifier = _item()
    services.save_week(
        mentor,
        week,
        [
            {
                "item_id": amplifier.pk,
                "opening": "1",
                "received": "1",
                "issued": "",
                "transfer_in": "",
                "transfer_out": "",
                "damaged": "",
                "closing": "5",
                "physical_count": "4",
                "remarks": "",
            }
        ],
        "Kumar",
    )
    line = week.lines.get(item=amplifier)
    assert services.formula_closing(line) == 2
    assert services.closing_gap(line) == 3
    assert services.variance(line) == -1
    week.refresh_from_db()
    assert week.signer_name == "Kumar" and week.signed_at is not None
    services.save_week(
        mentor,
        week,
        [{"item_id": amplifier.pk, "opening": "1", "received": "1", "closing": "9", "physical_count": "4"}],
        "Kumar",
    )
    line.refresh_from_db()
    assert line.closing == 9


def test_movement_posts_and_a_later_edit_still_moves_the_quantity(make_user):
    mentor = make_user("EMP2006", roles=[roles.MENTOR])
    movement = _movement(mentor)
    source = StockLine.objects.get(week__room__code="C002", item__name="Amplifier")
    destination = StockLine.objects.get(week__room__code="G205", item__name="Amplifier")
    assert source.week.ending_on == datetime.date(2026, 1, 10)
    assert source.transfer_out == 2
    assert destination.transfer_in == 2

    source.transfer_out = 9
    source.save(update_fields=["transfer_out"])
    services.delete_movement(mentor, movement)
    source.refresh_from_db()
    destination.refresh_from_db()
    assert source.transfer_out == 7
    assert destination.transfer_in == 0
    assert not Movement.objects.exists()
    assert AuditLog.objects.filter(action_code="stock.movement_delete").exists()


def test_changing_the_date_moves_the_quantity_between_weeks(make_user):
    mentor = make_user("EMP2006", roles=[roles.MENTOR])
    movement = _movement(mentor)
    services.save_movement(
        mentor,
        movement,
        item=movement.item,
        quantity=2,
        source=movement.source,
        destination=movement.destination,
        moved_on=datetime.date(2026, 1, 20),
        reason=movement.reason,
        condition=movement.condition,
        issued_by=movement.issued_by_name,
        received_by=movement.received_by_name,
    )
    old = StockLine.objects.get(
        week__room__code="C002", week__ending_on=datetime.date(2026, 1, 10), item=movement.item
    )
    moved = StockLine.objects.get(
        week__room__code="C002", week__ending_on=datetime.date(2026, 1, 20), item=movement.item
    )
    arrived = StockLine.objects.get(
        week__room__code="G205", week__ending_on=datetime.date(2026, 1, 20), item=movement.item
    )
    assert old.transfer_out == 0
    assert moved.transfer_out == 2
    assert arrived.transfer_in == 2


def test_a_movement_lands_in_the_week_that_already_covers_its_date(make_user):
    mentor = make_user("EMP2006", roles=[roles.MENTOR])
    services.open_week(mentor, _room("C002"), datetime.date(2026, 1, 14))
    services.open_week(mentor, _room("G205"), datetime.date(2026, 1, 14))
    _movement(mentor, moved_on=datetime.date(2026, 1, 10))
    line = StockLine.objects.get(
        week__room__code="C002", week__ending_on=datetime.date(2026, 1, 14), item__name="Amplifier"
    )
    assert line.transfer_out == 2
    assert not StockLine.objects.filter(week__room__code="C002", week__ending_on=datetime.date(2026, 1, 10)).exists()


def test_retired_items_and_same_room_are_refused(make_user):
    mentor = make_user("EMP2006", roles=[roles.MENTOR])
    head = make_user("EMP1001", roles=[roles.HEAD])
    item = _item("Fans")
    services.retire_item(head, item)
    with pytest.raises(ActionNotAllowed, match="retired"):
        _movement(mentor, item=item)
    with pytest.raises(ActionNotAllowed, match="two different rooms"):
        _movement(mentor, destination=_room("C002"))
    with pytest.raises(ActionNotAllowed, match="at least 1"):
        _movement(mentor, quantity=0)
    services.open_week(mentor, _room("C002"), datetime.date(2026, 1, 7))
    retired = services.retire_room(head, _room("E101"))
    with pytest.raises(ActionNotAllowed, match="retired"):
        services.open_week(mentor, retired, datetime.date(2026, 2, 1))
    assert not Venue.objects.get(project_room=retired).active
    services.rename_room(head, _room("C002"), "C002A")
    renamed = _room("C002A")
    assert Venue.objects.get(project_room=renamed).name == "C002A"


def test_mentors_cannot_change_the_catalog(make_user):
    mentor = make_user("EMP2006", roles=[roles.MENTOR])
    reviewer = make_user("EMP1102", roles=[roles.REVIEWER])
    student = make_user("22CS041", roles=[roles.STUDENT])
    with pytest.raises(ActionNotAllowed):
        services.add_room(mentor, "Z9")
    with pytest.raises(ActionNotAllowed):
        services.open_week(reviewer, _room("C002"), datetime.date(2026, 1, 7))
    with pytest.raises(ActionNotAllowed):
        services.open_week(student, _room("C002"), datetime.date(2026, 1, 7))
    assert not AuditLog.objects.filter(action_code="stock.room_add").exists()
