import datetime

from django.apps import apps
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from apps.core.permissions import require
from apps.reports.excel import respond

from .models import AuditLog


def _model(entity_type):
    try:
        return apps.get_model(entity_type)
    except (LookupError, ValueError):
        return None


# Record types named the way the rest of the app names them.
KIND_LABELS = {"Section offering": "Section"}


def _runs(entries):
    """One row per action per minute: 30 Mentors finalising Batches in the same minute read "Batch: finalise × 30"."""
    runs = {}
    for e in entries:
        minute = e.created_at.replace(second=0, microsecond=0)
        runs.setdefault((e.action_code, minute), []).append(e)
    return [
        {
            "first": run[0],
            "last": run[-1],
            "items": run,
            # More than one person: the User column says how many instead of naming one.
            "user_count": len({e.user_id for e in run}),
        }
        for run in runs.values()
    ]


def _record_name(kind, name, actor):
    """ "Kind: name", without repeating the kind when the name starts with it ("Conversation 8", not
    "Conversation: Conversation 8"), and without a trailing " · <user>" that the User column already shows."""
    if actor is not None and name.endswith(f" · {actor}"):
        name = name[: -len(f" · {actor}")]
    return name if name.lower().startswith(kind.lower()) else f"{kind}: {name}"


def _label_records(entries):
    """Give each entry a readable record name ("Section: IV Year · CSE · Section II").

    One query per record type on the page; a deleted row keeps its type and number.
    """
    wanted = {}
    for e in entries:
        if e.entity_id is not None:
            wanted.setdefault(e.entity_type, set()).add(e.entity_id)
    found = {}
    for entity_type, ids in wanted.items():
        model = _model(entity_type)
        if model is not None:
            found[entity_type] = model._default_manager.in_bulk(ids)
    for e in entries:
        model = _model(e.entity_type)
        kind = model._meta.verbose_name.capitalize() if model else e.entity_type.replace("_", " ").capitalize()
        kind = KIND_LABELS.get(kind, kind)
        obj = found.get(e.entity_type, {}).get(e.entity_id)
        if obj is not None:
            e.record_label = _record_name(kind, str(obj), e.user)
        elif e.entity_id is not None:
            e.record_label = f"{kind} #{e.entity_id}"
        else:
            e.record_label = kind
        e.before = _pairs(e.old_value)
        e.after = _pairs(e.new_value)
    return entries


def _text(value):
    if isinstance(value, (list, tuple)):
        return ", ".join(_text(v) for v in value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if value in (None, ""):
        return "none"
    return str(value)


def _pairs(value):
    """A stored dict as (label, value) pairs; anything else as one unlabelled value."""
    if not value:
        return []
    if isinstance(value, dict):
        return [(k.replace("_", " ").capitalize(), _text(v)) for k, v in value.items()]
    return [("", _text(value))]


@login_required
def audit_log(request):
    """Admin searches major actions (BR-301..BR-304)."""
    require(request.user, "audit.view")
    f = request.GET
    qs = AuditLog.objects.select_related("user")
    if f.get("q"):
        qs = qs.filter(Q(user__full_name__icontains=f["q"]) | Q(user__login_id__icontains=f["q"]))
    if f.get("action"):
        qs = qs.filter(action_code__startswith=f["action"])
    for key, lookup in (("from", "created_at__date__gte"), ("to", "created_at__date__lte")):
        try:
            qs = qs.filter(**{lookup: datetime.date.fromisoformat(f.get(key, ""))})
        except ValueError:
            pass
    if f.get("format"):
        rows = [
            (
                e.created_at.strftime("%Y-%m-%d %H:%M"),
                e.user.full_name if e.user else "System",
                e.action_code,
                e.entity_type,
                e.entity_id,
                str(e.old_value or ""),
                str(e.new_value or ""),
            )
            for e in qs[:20000]
        ]
        return respond(
            request,
            "Audit log",
            ["When", "User", "Action", "Record type", "Record", "Before", "After"],
            rows,
            "audit-log",
        )
    modules = sorted({code.split(".")[0] for code in AuditLog.objects.values_list("action_code", flat=True).distinct()})
    params = f.copy()
    params.pop("page", None)
    page = Paginator(qs, 50).get_page(f.get("page"))
    page.object_list = _label_records(list(page.object_list))
    return render(
        request,
        "audit/log.html",
        {
            "page": page,
            "runs": _runs(page.object_list),
            "filters": f,
            "modules": modules,
            "querystring": params.urlencode(),
        },
    )
