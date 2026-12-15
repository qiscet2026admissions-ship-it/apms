"""Weekly project-room stock and the movements that post into those weeks."""

import re

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.audit.services import record
from apps.core.permissions import ActionNotAllowed, require

from .catalog import ITEMS, ROOMS
from .models import Movement, ProjectRoom, StockItem, StockLine, StockWeek

LINE_FIELDS = (
    "opening",
    "received",
    "issued",
    "transfer_in",
    "transfer_out",
    "damaged",
    "closing",
    "physical_count",
)
_INTEGER = re.compile(r"-?\d+")


def seed_catalog():
    for code in ROOMS:
        room, _created = ProjectRoom.objects.get_or_create(code=code)
        sync_review_venue(room)
    for position, name in enumerate(ITEMS, start=1):
        StockItem.objects.get_or_create(name=name, defaults={"position": position})


def sync_review_venue(room, previous_code=None):
    """A project room can be chosen as a review venue. Retiring the room hides it from new sessions."""
    from apps.reviews.models import Venue

    venue = Venue.objects.filter(project_room=room).first()
    if venue is None and previous_code:
        venue = Venue.objects.filter(name=previous_code, project_room__isnull=True).first()
    if venue is None:
        venue = Venue.objects.filter(name=room.code, project_room__isnull=True).first()
    if venue is not None and venue.project_room_id not in (None, room.pk):
        raise ActionNotAllowed(f"{room.code} is already a review venue.")
    if venue is None:
        return Venue.objects.create(name=room.code, active=room.active, project_room=room)
    venue.name = room.code
    venue.active = room.active
    venue.project_room = room
    venue.save(update_fields=["name", "active", "project_room"])
    return venue


def align_room_with_venue(venue):
    """A rename or active switch on the review venue follows back to the project room."""
    room = venue.project_room
    if room is None:
        return
    if ProjectRoom.objects.filter(code__iexact=venue.name).exclude(pk=room.pk).exists():
        raise ActionNotAllowed(f"{venue.name} is already a project room.")
    room.code = venue.name
    room.active = venue.active
    room.retired_at = None if venue.active else (room.retired_at or timezone.now())
    room.save(update_fields=["code", "active", "retired_at"])


def formula_closing(line):
    """Blank quantities count as zero here only."""

    def zero(name):
        value = getattr(line, name)
        return 0 if value is None else value

    return (
        zero("opening")
        + zero("received")
        + zero("transfer_in")
        - zero("issued")
        - zero("transfer_out")
        - zero("damaged")
    )


def closing_gap(line):
    """Typed closing minus the formula. Blank closing has no gap yet."""
    if line.closing is None:
        return None
    return line.closing - formula_closing(line)


def variance(line):
    if line.physical_count is None:
        return None
    closing = 0 if line.closing is None else line.closing
    return line.physical_count - closing


def annotate_line(line):
    line.formula = formula_closing(line)
    line.gap = closing_gap(line)
    line.variance = variance(line)
    return line


def _integer(raw, label):
    text = ("" if raw is None else str(raw)).strip()
    if not text:
        return None
    if not _INTEGER.fullmatch(text):
        raise ActionNotAllowed(f"Enter a whole number for {label}, or leave it blank.")
    return int(text)


def _text(raw, limit, label):
    text = " ".join((raw or "").split())
    if len(text) > limit:
        raise ActionNotAllowed(f"{label} can be {limit} characters at most.")
    return text


def ensure_lines(week):
    """Active items appear on the week. Lines already saved for a retired item stay."""
    present = set(week.lines.values_list("item_id", flat=True))
    missing = [item for item in StockItem.objects.filter(active=True) if item.pk not in present]
    StockLine.objects.bulk_create([StockLine(week=week, item=item) for item in missing])


def week_lines(week):
    ensure_lines(week)
    return [annotate_line(line) for line in week.lines.select_related("item")]


@transaction.atomic
def open_week(actor, room, ending_on):
    require(actor, "stock.edit")
    if not room.active:
        raise ActionNotAllowed("That room is retired.")
    week, _created = StockWeek.objects.get_or_create(room=room, ending_on=ending_on)
    ensure_lines(week)
    return week


@transaction.atomic
def save_week(actor, week, rows, signer_name):
    """Save typed cells. A signature records a name and a time and does not lock the week."""
    require(actor, "stock.edit")
    ensure_lines(week)
    by_item = {row["item_id"]: row for row in rows}
    for line in week.lines.select_for_update().select_related("item"):
        row = by_item.get(line.item_id)
        if row is None:
            continue
        for field in LINE_FIELDS:
            setattr(line, field, _integer(row.get(field), line.item.name))
        line.remarks = _text(row.get("remarks"), 500, "Remarks")
        line.save()
    name = _text(signer_name, 200, "The in-charge name")
    if name != week.signer_name:
        week.signer_name = name
        week.signed_at = timezone.now() if name else None
        week.signed_by = actor if name else None
        week.save(update_fields=["signer_name", "signed_at", "signed_by"])
    return week


def _line(week, item):
    line, _created = StockLine.objects.get_or_create(week=week, item=item)
    return StockLine.objects.select_for_update().get(pk=line.pk)


def _adjust(week, item, field, delta):
    line = _line(week, item)
    current = getattr(line, field)
    setattr(line, field, (0 if current is None else current) + delta)
    line.save(update_fields=[field])


def week_covering(room, day):
    """The earliest week of this room that ends on or after `day`, created when none exists."""
    week = StockWeek.objects.select_for_update().filter(room=room, ending_on__gte=day).order_by("ending_on").first()
    if week is None:
        week, _created = StockWeek.objects.get_or_create(room=room, ending_on=day)
        week = StockWeek.objects.select_for_update().get(pk=week.pk)
    ensure_lines(week)
    return week


def _snapshot(movement):
    return {
        "item": movement.item.name,
        "quantity": movement.quantity,
        "source": movement.source.code,
        "destination": movement.destination.code,
        "moved_on": movement.moved_on.isoformat(),
        "reason": movement.reason,
        "condition": movement.condition,
        "issued_by_name": movement.issued_by_name,
        "received_by_name": movement.received_by_name,
    }


def _usable_room(room, previous_id):
    if room.active or room.pk == previous_id:
        return
    raise ActionNotAllowed("That room is retired.")


def _usable_item(item, previous_id):
    if item.active or item.pk == previous_id:
        return
    raise ActionNotAllowed("That item is retired.")


def _checked(movement, *, item, quantity, source, destination, moved_on, reason, condition, issued_by, received_by):
    if quantity < 1:
        raise ActionNotAllowed("Enter a quantity of at least 1.")
    if source.pk == destination.pk:
        raise ActionNotAllowed("Choose two different rooms.")
    previous_source = movement.source_id if movement is not None else None
    previous_destination = movement.destination_id if movement is not None else None
    previous_item = movement.item_id if movement is not None else None
    _usable_room(source, previous_source)
    _usable_room(destination, previous_destination)
    _usable_item(item, previous_item)
    if moved_on is None:
        raise ActionNotAllowed("Enter the date.")
    return {
        "item": item,
        "quantity": quantity,
        "source": source,
        "destination": destination,
        "moved_on": moved_on,
        "reason": _text(reason, 500, "The reason"),
        "condition": _text(condition, 200, "The condition"),
        "issued_by_name": _text(issued_by, 200, "Issued by"),
        "received_by_name": _text(received_by, 200, "Received by"),
    }


def _reverse(movement):
    if not movement.posted_quantity:
        return
    pairs = (
        (movement.posted_source_week, "transfer_out"),
        (movement.posted_destination_week, "transfer_in"),
    )
    for week, field in sorted(pairs, key=lambda pair: (pair[0].room_id, pair[0].pk)):
        _adjust(week, movement.item, field, -movement.posted_quantity)


def _post(movement):
    source_week = week_covering(movement.source, movement.moved_on)
    destination_week = week_covering(movement.destination, movement.moved_on)
    ordered = sorted(
        ((source_week, "transfer_out"), (destination_week, "transfer_in")),
        key=lambda pair: (pair[0].room_id, pair[0].pk),
    )
    for week, field in ordered:
        _adjust(week, movement.item, field, movement.quantity)
    movement.posted_source_week = source_week
    movement.posted_destination_week = destination_week
    movement.posted_quantity = movement.quantity


@transaction.atomic
def save_movement(actor, movement, **fields):
    require(actor, "stock.edit")
    checked = _checked(movement, **fields)
    if movement is None:
        movement = Movement(created_by=actor, **checked)
        _post(movement)
        movement.save()
        record(actor, "stock.movement_create", movement, new=_snapshot(movement))
        return movement
    before = _snapshot(movement)
    _reverse(movement)
    for name, value in checked.items():
        setattr(movement, name, value)
    _post(movement)
    movement.save()
    record(actor, "stock.movement_edit", movement, old=before, new=_snapshot(movement))
    return movement


@transaction.atomic
def delete_movement(actor, movement):
    require(actor, "stock.edit")
    record(actor, "stock.movement_delete", movement, old=_snapshot(movement))
    _reverse(movement)
    movement.delete()


def _room_code(raw):
    code = " ".join((raw or "").split())
    if not code:
        raise ActionNotAllowed("Enter a room code.")
    if len(code) > 20:
        raise ActionNotAllowed("A room code can be 20 characters at most.")
    return code


def _item_name(raw):
    name = _text(raw, 80, "The item name")
    if not name:
        raise ActionNotAllowed("Enter an item name.")
    return name


@transaction.atomic
def add_room(actor, code):
    require(actor, "stock.manage")
    code = _room_code(code)
    if ProjectRoom.objects.filter(code__iexact=code).exists():
        raise ActionNotAllowed("That room already exists.")
    room = ProjectRoom.objects.create(code=code)
    sync_review_venue(room)
    record(actor, "stock.room_add", room, new={"code": room.code})
    return room


@transaction.atomic
def rename_room(actor, room, code):
    require(actor, "stock.manage")
    code = _room_code(code)
    if ProjectRoom.objects.filter(code__iexact=code).exclude(pk=room.pk).exists():
        raise ActionNotAllowed("That room already exists.")
    previous = room.code
    if code == previous:
        return room
    room.code = code
    room.save(update_fields=["code"])
    sync_review_venue(room, previous_code=previous)
    record(actor, "stock.room_rename", room, old={"code": previous}, new={"code": code})
    return room


@transaction.atomic
def retire_room(actor, room):
    require(actor, "stock.manage")
    if not room.active:
        return room
    room.active = False
    room.retired_at = timezone.now()
    room.save(update_fields=["active", "retired_at"])
    sync_review_venue(room)
    record(actor, "stock.room_retire", room, old={"code": room.code})
    return room


@transaction.atomic
def add_item(actor, name):
    require(actor, "stock.manage")
    name = _item_name(name)
    if StockItem.objects.filter(name__iexact=name).exists():
        raise ActionNotAllowed("That item already exists.")
    position = (StockItem.objects.aggregate(last=Max("position"))["last"] or 0) + 1
    item = StockItem.objects.create(name=name, position=position)
    record(actor, "stock.item_add", item, new={"name": item.name})
    return item


@transaction.atomic
def rename_item(actor, item, name):
    require(actor, "stock.manage")
    name = _item_name(name)
    if StockItem.objects.filter(name__iexact=name).exclude(pk=item.pk).exists():
        raise ActionNotAllowed("That item already exists.")
    previous = item.name
    if name == previous:
        return item
    item.name = name
    item.save(update_fields=["name"])
    record(actor, "stock.item_rename", item, old={"name": previous}, new={"name": name})
    return item


@transaction.atomic
def retire_item(actor, item):
    require(actor, "stock.manage")
    if not item.active:
        return item
    item.active = False
    item.retired_at = timezone.now()
    item.save(update_fields=["active", "retired_at"])
    record(actor, "stock.item_retire", item, old={"name": item.name})
    return item


def dashboard_rows():
    """Latest typed closing for every room, with a total that treats a blank as zero."""
    items = list(StockItem.objects.filter(active=True))
    rooms = list(ProjectRoom.objects.all())
    latest = {}
    for week in StockWeek.objects.order_by("room_id", "-ending_on", "-id").prefetch_related("lines"):
        latest.setdefault(week.room_id, week)
    rows = []
    totals = {item.pk: 0 for item in items}
    for room in rooms:
        week = latest.get(room.pk)
        closings = {}
        if week is not None:
            closings = {line.item_id: line.closing for line in week.lines.all()}
        cells = []
        for item in items:
            value = closings.get(item.pk)
            cells.append(value)
            totals[item.pk] += 0 if value is None else value
        rows.append({"room": room, "week": week, "cells": cells})
    return {"items": items, "rows": rows, "totals": [totals[item.pk] for item in items]}
