import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.core.permissions import ActionNotAllowed, can, require

from . import services
from .models import Movement, ProjectRoom, StockItem, StockWeek

LINE_FIELDS = services.LINE_FIELDS


def _date(raw, empty):
    text = (raw or "").strip()
    if not text:
        raise ActionNotAllowed(empty)
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise ActionNotAllowed("Enter a date as YYYY-MM-DD.") from None


def _rooms(active=None):
    rooms = ProjectRoom.objects.all()
    if active is not None:
        rooms = rooms.filter(active=active)
    return rooms


@login_required
@require_safe
def dashboard(request):
    require(request.user, "stock.view")
    context = services.dashboard_rows()
    context["may_manage"] = can(request.user, "stock.manage")
    return render(request, "stock/dashboard.html", context)


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def week_new(request):
    require(request.user, "stock.edit")
    rooms = list(_rooms(active=True))
    form = {"room": request.GET.get("room", ""), "ending_on": request.GET.get("ending_on", "")}
    if request.method == "POST":
        form = {"room": request.POST.get("room", ""), "ending_on": request.POST.get("ending_on", "")}
        try:
            room = get_object_or_404(_rooms(active=True), pk=form["room"])
            week = services.open_week(request.user, room, _date(form["ending_on"], "Enter the week-ending date."))
        except (ActionNotAllowed, ValueError) as exc:
            messages.error(request, getattr(exc, "reason", "Choose a room and a week-ending date."))
        else:
            return redirect("stock:week", room.pk, week.pk)
    return render(request, "stock/week_new.html", {"form": form, "rooms": rooms})


def _rows(post, lines):
    rows = []
    for line in lines:
        rows.append(
            {
                "item_id": line.item_id,
                "remarks": post.get(f"remarks-{line.item_id}", ""),
                **{field: post.get(f"{field}-{line.item_id}", "") for field in LINE_FIELDS},
            }
        )
    return rows


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def week_edit(request, room_id, week_id):
    require(request.user, "stock.edit")
    week = get_object_or_404(StockWeek.objects.select_related("room"), pk=week_id, room_id=room_id)
    if request.method == "POST":
        lines = services.week_lines(week)
        try:
            services.save_week(request.user, week, _rows(request.POST, lines), request.POST.get("signer_name", ""))
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        else:
            messages.success(request, "Week saved.")
            return redirect("stock:week", room_id, week_id)
    lines = services.week_lines(week)
    return render(request, "stock/week.html", {"week": week, "lines": lines})


@login_required
@require_safe
def movement_list(request):
    require(request.user, "stock.view")
    movements = Movement.objects.select_related("item", "source", "destination", "created_by")
    return render(request, "stock/movements.html", {"movements": movements})


def _movement_form(request, movement):
    data = request.POST if request.method == "POST" else None
    if data is None and movement is not None:
        initial = {
            "item": str(movement.item_id),
            "quantity": str(movement.quantity),
            "source": str(movement.source_id),
            "destination": str(movement.destination_id),
            "moved_on": movement.moved_on.isoformat(),
            "reason": movement.reason,
            "condition": movement.condition,
            "issued_by_name": movement.issued_by_name,
            "received_by_name": movement.received_by_name,
        }
    else:
        initial = {
            "item": (data or {}).get("item", ""),
            "quantity": (data or {}).get("quantity", ""),
            "source": (data or {}).get("source", ""),
            "destination": (data or {}).get("destination", ""),
            "moved_on": (data or {}).get("moved_on", ""),
            "reason": (data or {}).get("reason", ""),
            "condition": (data or {}).get("condition", ""),
            "issued_by_name": (data or {}).get("issued_by_name", ""),
            "received_by_name": (data or {}).get("received_by_name", ""),
        }
    items = StockItem.objects.all()
    if movement is None:
        items = items.filter(active=True)
    return {
        "movement": movement,
        "form": initial,
        "items": items,
        "rooms": _rooms() if movement is not None else _rooms(active=True),
    }


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def movement_edit(request, pk=None):
    require(request.user, "stock.edit")
    movement = None
    if pk is not None:
        movement = get_object_or_404(
            Movement.objects.select_related("item", "source", "destination"),
            pk=pk,
        )
    if request.method == "POST":
        try:
            item = get_object_or_404(StockItem, pk=request.POST.get("item"))
            source = get_object_or_404(ProjectRoom, pk=request.POST.get("source"))
            destination = get_object_or_404(ProjectRoom, pk=request.POST.get("destination"))
            quantity = services._integer(request.POST.get("quantity"), "the quantity")
            if quantity is None:
                raise ActionNotAllowed("Enter a quantity of at least 1.")
            services.save_movement(
                request.user,
                movement,
                item=item,
                quantity=quantity,
                source=source,
                destination=destination,
                moved_on=_date(request.POST.get("moved_on"), "Enter the date."),
                reason=request.POST.get("reason", ""),
                condition=request.POST.get("condition", ""),
                issued_by=request.POST.get("issued_by_name", ""),
                received_by=request.POST.get("received_by_name", ""),
            )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        else:
            messages.success(request, "Movement saved.")
            return redirect("stock:movements")
        movement = movement or None
        context = _movement_form(request, movement)
        if movement is None:
            context["form"] = {key: request.POST.get(key, "") for key in context["form"]}
        return render(request, "stock/movement_form.html", context)
    return render(request, "stock/movement_form.html", _movement_form(request, movement))


@login_required
@require_POST
def movement_delete(request, pk):
    movement = get_object_or_404(Movement.objects.select_related("item", "source", "destination"), pk=pk)
    services.delete_movement(request.user, movement)
    messages.success(request, "Movement deleted.")
    return redirect("stock:movements")


@login_required
@require_safe
def catalog(request):
    require(request.user, "stock.manage")
    return render(
        request,
        "stock/catalog.html",
        {"rooms": ProjectRoom.objects.all(), "items": StockItem.objects.all()},
    )


def _catalog_error(request, exc):
    messages.error(request, exc.reason)
    return redirect("stock:catalog")


@login_required
@require_POST
def add_room(request):
    try:
        services.add_room(request.user, request.POST.get("code", ""))
    except ActionNotAllowed as exc:
        return _catalog_error(request, exc)
    messages.success(request, "Room added.")
    return redirect("stock:catalog")


@login_required
@require_POST
def rename_room(request, pk):
    room = get_object_or_404(ProjectRoom, pk=pk)
    try:
        services.rename_room(request.user, room, request.POST.get("code", ""))
    except ActionNotAllowed as exc:
        return _catalog_error(request, exc)
    messages.success(request, "Room renamed.")
    return redirect("stock:catalog")


@login_required
@require_POST
def retire_room(request, pk):
    room = get_object_or_404(ProjectRoom, pk=pk)
    try:
        services.retire_room(request.user, room)
    except ActionNotAllowed as exc:
        return _catalog_error(request, exc)
    messages.success(request, "Room retired.")
    return redirect("stock:catalog")


@login_required
@require_POST
def add_item(request):
    try:
        services.add_item(request.user, request.POST.get("name", ""))
    except ActionNotAllowed as exc:
        return _catalog_error(request, exc)
    messages.success(request, "Item added.")
    return redirect("stock:catalog")


@login_required
@require_POST
def rename_item(request, pk):
    item = get_object_or_404(StockItem, pk=pk)
    try:
        services.rename_item(request.user, item, request.POST.get("name", ""))
    except ActionNotAllowed as exc:
        return _catalog_error(request, exc)
    messages.success(request, "Item renamed.")
    return redirect("stock:catalog")


@login_required
@require_POST
def retire_item(request, pk):
    item = get_object_or_404(StockItem, pk=pk)
    try:
        services.retire_item(request.user, item)
    except ActionNotAllowed as exc:
        return _catalog_error(request, exc)
    messages.success(request, "Item retired.")
    return redirect("stock:catalog")
