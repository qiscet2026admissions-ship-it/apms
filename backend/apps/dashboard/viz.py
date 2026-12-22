"""Aggregates behind the dashboard visuals (bars, tracks, meters).

Each function returns plain numbers plus an ``aria`` sentence: the visual's text equivalent, so every
bar or track can be read without seeing its colours. Counting happens in the database; nothing here
loops over every Batch of a semester.
"""

import datetime
import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby

from django.db.models import Count, Exists, OuterRef, Q, Subquery
from django.urls import reverse
from django.utils import timezone

from apps.projects.models import MilestoneDefinition, MilestoneProgress, Project
from apps.reviews.models import Review

COMPLETED = "Completed"


def _plural(n, word, plural=None):
    return f"{n:,} {word if n == 1 else (plural or word + 's')}"


def percent(part, whole, places=0):
    """Share of ``whole`` as a rounded number (0.6, 42); 0 when there is nothing to divide."""
    if not whole:
        return 0
    step = Decimal(1) if places == 0 else Decimal(1).scaleb(-places)
    value = (Decimal(100 * part) / whole).quantize(step, ROUND_HALF_UP)
    return int(value) if places == 0 else float(value)


def _num(value):
    """12044 → "12,044"; 7.5000 → "7.5"; 8.25 → "8.25"."""
    if isinstance(value, int):
        return f"{value:,}"
    rounded = Decimal(str(value)).quantize(Decimal("0.01"), ROUND_HALF_UP).normalize()
    return f"{rounded:,f}"


def meter(value, total, label):
    """A single ratio against its limit: "75 of 12,044 (0.6%)"."""
    share = percent(value, total, 1)
    shown = f"{share:g}"
    value_text, total_text = _num(value), _num(total)
    return {
        "value": value,
        "total": total,
        "percent": share,
        "width": f"{share:.2f}",  # inline width, independent of the locale's decimal sign
        "text": f"{value_text} of {total_text} ({shown}%)",
        "aria": f"{label}: {value_text} of {total_text} ({shown}%)",
        "full": bool(total) and value >= total,
    }


# ------------------------------------------------------------------ Head: where Batches are


def batch_positions(semester, now=None):
    """Batches by current milestone (first one not approved), and how many of each are past its deadline.

    One grouped query: each project's current milestone and its deadline come from correlated subqueries.
    Projects whose milestone records are not created yet count at the first milestone, not overdue
    (their records are made on first view of the project); projects with every milestone approved, or
    marked completed, count as Completed.
    """
    now = now or timezone.now()
    definitions = list(
        MilestoneDefinition.objects.filter(semester=semester, active=True)
        .order_by("sequence_no")
        .values_list("sequence_no", "name", "pk")
    )
    first_pending = MilestoneProgress.objects.filter(
        project=OuterRef("pk"), status=MilestoneProgress.Status.PENDING, definition__active=True
    ).order_by("definition__sequence_no")
    grouped = (
        Project.objects.filter(batch__offering__semester=semester)
        .annotate(
            step=Subquery(first_pending.values("definition__sequence_no")[:1]),
            due=Subquery(first_pending.values("effective_deadline")[:1]),
            has_rows=Exists(MilestoneProgress.objects.filter(project=OuterRef("pk"), definition__active=True)),
        )
        .values("step", "has_rows", "status")
        .annotate(n=Count("pk"), late=Count("pk", filter=Q(due__lt=now)))
    )
    first = definitions[0][0] if definitions else None
    counts = {seq: [0, 0] for seq, _, _ in definitions}
    done = 0
    for row in grouped:
        if row["status"] == Project.Status.COMPLETED or (row["step"] is None and row["has_rows"]):
            done += row["n"]
            continue
        seq = row["step"] if row["step"] is not None else first
        if seq not in counts:  # no active milestones configured yet
            continue
        counts[seq][0] += row["n"]
        counts[seq][1] += row["late"] if row["step"] is not None else 0
    total = done + sum(n for n, _ in counts.values())
    steps = []
    for seq, name, pk in definitions:
        n, late = counts[seq]
        steps.append(_step(f"M{seq}", name, n, late, total) | {"definition": pk})
    steps.append(_step(COMPLETED, "Every milestone approved", done, 0, total))
    overdue = sum(s["overdue"] for s in steps)
    shown = [s for s in steps if s["count"]]
    # One tick over a bar that is nearly all one step reads as a caption for the whole bar: no ticks then.
    ticks = sum(1 for s in shown if s["tick"]) > 1
    aria = f"{_plural(total, 'Batch', 'Batches')}: " + "; ".join(
        f"{s['label']} {s['count']:,}" + (f", {s['overdue']:,} overdue" if s["overdue"] else "") for s in shown
    )
    # When most Batches are past one milestone's deadline the cause is the date, not the Batches: offer the extension.
    late_step = max((s for s in steps if s.get("definition")), key=lambda s: s["overdue"], default=None)
    extend = late_step if late_step and total and late_step["overdue"] * 2 > total else None
    if extend:  # the permission check and the link need the definition itself
        extend = extend | {
            "milestone": MilestoneDefinition.objects.select_related("semester").get(pk=extend["definition"])
        }
    return {
        "steps": steps,
        "shown": shown,
        "total": total,
        "overdue": overdue,
        "ticks": ticks,
        "aria": aria + ".",
        "extend": extend,
        "peak": max((s["count"] for s in steps), default=0) or 1,  # the fullest step sets the pipeline's scale
    }


def _step(label, name, count, overdue, total):
    share = percent(count, total)
    return {
        "label": label,
        "name": name,
        "count": count,
        "overdue": overdue,
        "on_track": count - overdue,
        "completed": label == COMPLETED,
        "share": share,
        # A tick label above the bar only where the segment is wide enough to hold it.
        "tick": share >= (22 if label == COMPLETED else 12),
    }


# ------------------------------------------------------------------ Head: review scheduling


# A Section that only lacks sessions or Reviewers needs the coordinator's action (yellow, the tone the
# review pages use); any other reason (Batches not finalised, no active Mentor) blocks it (red).
NEEDS = {"no sessions", "no Reviewers"}
PARTS = {
    "scheduled": ("Scheduled", "scheduled"),
    "ready": ("Ready to schedule", "ready to schedule"),
    "needs": ("Needs sessions / Reviewers", "need sessions / Reviewers"),
    "blocked": ("Blocked", "blocked"),
    "waiting": ("Waiting for set-up", "waiting for set-up"),
}


def review_scheduling(reviews, sections):
    """Per open review: Sections scheduled / ready / needing sessions or Reviewers / blocked.

    ``sections`` is services._section_blockers() for these reviews; ``scheduled`` counts Sections the
    review is published (scheduled) for. A review still being set up shows its unscheduled Sections as
    waiting. ``reasons`` is printed per review only where reviews differ (see scheduling_summary()).
    """
    rows = []
    for review in reviews:
        blocked, ready, scheduled = sections[review.pk]
        reasons = {}
        for why in blocked.values():
            for reason in why:
                reasons[reason] = reasons.get(reason, 0) + 1
        detail = reverse("reviews:detail", args=[review.pk])
        setting_up = review.status == Review.Status.CONFIGURATION
        needs = sum(1 for why in blocked.values() if set(why) <= NEEDS)
        counts = {"scheduled": scheduled, "ready": len(ready)}
        if setting_up:
            counts["waiting"] = len(blocked)
        else:
            counts.update(needs=needs, blocked=len(blocked) - needs)
        segments = [{"tone": t, "text": PARTS[t][0], "words": PARTS[t][1], "value": n} for t, n in counts.items()]
        # Only what blocks a Section is spelled out; missing sessions / Reviewers are the "needs" count itself.
        why = ", ".join(f"{r} in {_plural(n, 'Section')}" for r, n in reasons.items() if r not in NEEDS)
        said = [f"{s['value']:,} {s['words']}" for s in segments if s["value"]] or ["no Sections"]
        rows.append(
            {
                "review": review,
                "link": detail,
                # The next step, named for what it does: finish the set-up, or open the Sections that need work.
                "setup_link": (detail + "?tab=setup" if setting_up else detail + "?tab=sections&status=needs&year=all")
                if blocked or ready
                else "",
                "setup_text": "Finish set-up"
                if setting_up
                else ("Schedule Sections" if ready and not needs else "Set up Sections"),
                "segments": segments,
                "total": sum(counts.values()),
                "reasons": why,
                "show_reason": bool(why),
                "setting_up": setting_up,
                # "Scheduled" with Sections still unscheduled would mislead: no badge; the counts below say how many.
                "partly_scheduled": review.status == Review.Status.PUBLISHED and scheduled < sum(counts.values()),
                "aria": f"{review}: " + ", ".join(said) + (f" ({why})." if why else "."),
            }
        )
    return rows


def scheduling_summary(rows):
    """One legend for every review row (the tones that occur), and the reason once when all reviews share it."""
    tones = [t for t in PARTS if any(s["tone"] == t and s["value"] for r in rows for s in r["segments"])]
    with_reason = [r for r in rows if r["reasons"]]
    reasons = {r["reasons"] for r in with_reason}
    common = reasons.pop() if len(reasons) == 1 and len(with_reason) > 1 else ""
    if common:
        for r in rows:
            r["show_reason"] = False
    return {"legend": [{"tone": t, "text": PARTS[t][0]} for t in tones], "reasons": common}


# ------------------------------------------------------------------ Mentor: Sections


def _is_overdue(summary):
    return bool(summary and summary["current"] and summary["current"].display == "Overdue")


def section_bars(sections):
    """[(offering, cards)] → rows with on-track/overdue counts, worst Section first."""
    rows = []
    for order, (offering, cards) in enumerate(sections):
        overdue = sum(1 for c in cards if _is_overdue(c["summary"]))
        total = len(cards)
        rows.append(
            {
                "offering": offering,
                "cards": cards,
                "total": total,
                "overdue": overdue,
                "on_track": total - overdue,
                "aria": f"{offering}: {overdue:,} of {_plural(total, 'Batch', 'Batches')} overdue, "
                f"{total - overdue:,} on track.",
                "_key": (-overdue, -Decimal(overdue) / (total or 1), order),
            }
        )
    rows.sort(key=lambda r: r.pop("_key"))
    return rows


def milestone_rows_bulk(projects):
    """{project pk: milestone rows with display state} in one query (records must already exist)."""
    from apps.projects.services import _with_display  # the one shared display rule

    rows = {}
    for r in (
        MilestoneProgress.objects.filter(project__in=projects, definition__active=True)
        .select_related("definition")
        .order_by("project_id", "definition__sequence_no")
    ):
        rows.setdefault(r.project_id, []).append(r)
    return {pk: _with_display(r) for pk, r in rows.items()}


def milestone_aria(rows):
    approved = sum(1 for r in rows if r.is_approved)
    current = next((r for r in rows if r.is_current), None)
    text = f"Milestones: {approved} of {len(rows)} approved"
    if current:
        text += f"; M{current.definition.sequence_no} {current.display.lower()}"
    return text + "."


# ------------------------------------------------------------------ Student


def student_track(rows):
    """M1–M8 as done / current (or overdue) / upcoming, with the current one's due date."""
    current = next((r for r in rows if r.is_current), None)
    steps = []
    for r in rows:
        if r.is_approved:
            state = "done"
        elif r.is_current:
            state = "overdue" if r.display == "Overdue" else "current"
        else:
            state = "upcoming"
        d = r.definition
        steps.append({"label": f"M{d.sequence_no}", "name": d.name, "state": state, "display": r.display})
    approved = sum(1 for r in rows if r.is_approved)
    aria = f"Milestones: {approved} of {len(rows)} approved"
    if current:
        due = timezone.localtime(current.effective_deadline)
        d = current.definition
        aria += f"; M{d.sequence_no} {d.name} is {current.display.lower()}, due {due:%d %b %Y}"
    return {"steps": steps, "current": current, "approved": approved, "total": len(rows), "aria": aria + "."}


def documents(rows):
    """Required documents for a review as uploaded / missing, from evaluations.services.submissions_for()."""
    docs = [{"name": doc.name, "uploaded": current is not None} for doc, _, current in rows if doc.required]
    uploaded = sum(1 for d in docs if d["uploaded"])
    return {
        "items": docs,
        "uploaded": uploaded,
        "missing": len(docs) - uploaded,
        "total": len(docs),
        "aria": f"Documents: {uploaded} of {len(docs)} uploaded"
        + (f"; missing: {', '.join(d['name'] for d in docs if not d['uploaded'])}." if uploaded < len(docs) else "."),
    }


def initials(name):
    """ "Aditi R" → "AR"; titles such as "Dr." are skipped."""
    words = [w for w in str(name).replace(".", ". ").split() if not w.endswith(".") or len(w) > 3]
    letters = [w[0] for w in words if w[0].isalnum()]
    return ((letters[0] + letters[-1]) if len(letters) > 1 else "".join(letters) or "?").upper()


# ------------------------------------------------------------------ Admin


def backup_age(last_backup, now=None):
    """How old the last backup is, with a tone: recent (≤ 1 day), stale (> 7 days) or neutral in between."""
    if last_backup is None:
        return {"tone": "stale", "icon": "alert-triangle", "age": "No backup yet", "state": "Needs a backup"}
    age = (now or timezone.now()) - last_backup
    days = age.days
    if age <= datetime.timedelta(days=1):
        hours = int(age.total_seconds() // 3600)
        text = "Less than an hour ago" if hours < 1 else f"{_plural(hours, 'hour')} ago"
        return {"tone": "recent", "icon": "circle-check", "age": text, "state": "Recent"}
    text = f"{_plural(days, 'day')} ago"
    if age > datetime.timedelta(days=7):
        return {"tone": "stale", "icon": "alert-triangle", "age": text, "state": "Out of date"}
    return {"tone": "neutral", "icon": "clock", "age": text, "state": ""}


# One phrase per frequent audit action when several in a row are grouped; others read "… · 3 times".
GROUPED = {
    "batch.finalise": ("Finalised Batches in", "Section", "Sections"),
    "mentor.assign": ("Assigned", "Mentor", "Mentors"),
    "mentor.remove": ("Removed", "Mentor", "Mentors"),
    "evaluation.submit": ("Submitted", "evaluation", "evaluations"),
    "review.reviewer_assign": ("Assigned", "Reviewer", "Reviewers"),
    "review.session_create": ("Added", "review session", "review sessions"),
    "final.approve": ("Approved", "final submission", "final submissions"),
    "ranking.freeze": ("Froze", "ranking", "rankings"),
    "result.release": ("Released results for", "Section", "Sections"),
    "achievement.verify": ("Verified", "achievement", "achievements"),
}


def group_activity(entries, limit=8):
    """Consecutive entries with the same person and action become one row with a count."""
    from apps.core.templatetags.apms import action_label

    groups = []
    for e in entries:
        last = groups[-1] if groups else None
        if last and last["user_id"] == e.user_id and last["code"] == e.action_code:
            last["count"] += 1
            last["first"] = e.created_at
            continue
        if len(groups) == limit:
            break
        groups.append(
            {
                "user_id": e.user_id,
                "user": e.user,
                "code": e.action_code,
                "count": 1,
                "at": e.created_at,
                "first": e.created_at,
            }
        )
    for g in groups:
        n = g["count"]
        if g["code"] in GROUPED:  # the same wording for one entry and for several
            verb, one, many = GROUPED[g["code"]]
            g["text"] = f"{verb} {n:,} {many if n != 1 else one}"
        elif n == 1:
            g["text"] = action_label(g["code"])
        else:
            g["text"] = f"{action_label(g['code'])} · {n:,} times"
    return groups


# ------------------------------------------------------------------ Head: every Section at a glance

GRID_STATES = {  # worst first; the tile colour, and the words a screen reader hears
    "blocked": "blocked",
    "overdue": "Batches overdue",
    "on": "on track",
    "done": "completed",
    "empty": "no Batches",
}


def section_grid(offerings, batches, late, completed, blocked, selected=None):
    """Year -> Branch -> Section tiles for the Head: each tile's state is its worst one, so 200 Sections read at a
    glance and the exceptions stand out. `batches`, `late`, `completed` are {offering_id: count}."""
    years = []
    for year, in_year in groupby(offerings, key=lambda o: o.year):
        branches = []
        for branch, in_branch in groupby(in_year, key=lambda o: o.branch):
            cells = []
            for o in in_branch:
                n, overdue, done = batches.get(o.pk, 0), late.get(o.pk, 0), completed.get(o.pk, 0)
                if o.pk in blocked:
                    state = "blocked"
                elif overdue:
                    state = "overdue"
                elif n and done >= n:
                    state = "done"
                elif n:
                    state = "on"
                else:
                    state = "empty"
                said = {
                    "blocked": "blocked: Batches not finalised",
                    "overdue": f"{overdue} of {n} Batches overdue",
                    "done": "every Batch completed",
                    "on": f"{n} Batches on track",
                    "empty": "no Batches",
                }[state]
                cells.append(
                    {
                        "offering": o,
                        "code": o.section.code,
                        "state": state,
                        "label": f"{o}: {said}",
                        "selected": selected is not None and o.pk == selected.pk,
                    }
                )
            branches.append({"code": branch.code if branch is not None else "Prime", "cells": cells})
        years.append({"year": year, "branches": branches})
    present = {c["state"] for y in years for b in y["branches"] for c in b["cells"]}
    legend = [{"state": k, "text": v[0].upper() + v[1:]} for k, v in GRID_STATES.items() if k in present]
    counts = {k: sum(1 for y in years for b in y["branches"] for c in b["cells"] if c["state"] == k) for k in present}
    return {"years": years, "legend": legend, "counts": counts}


# ------------------------------------------------------------------ Pies


@dataclass
class PieSlice:
    """One slice of an inline SVG pie in a 100×100 box: its path (none for a full circle) and where its count sits.

    ``outside``: the count sits just beyond the rim, on the card, so it takes the text colour, not the slice's ink.
    """

    label: str
    count: int
    tone: str
    d: str
    x: str
    y: str
    full: bool
    outside: bool = False


def pie(parts, radius=48):
    """[(label, count, tone)] → [PieSlice] from 12 o'clock, clockwise, in the given order; zero counts are skipped.

    A count is printed on every slice: at 0.6 of the radius, or 0.7 on a slice of 0.9 rad or less, where the
    pie is wider. A slice under 0.25 rad (about 14°, one Section in 26 or more) is narrower than its count, so the
    count sits just outside its rim instead; neighbouring thin slices are then still a digit apart while a
    department has 50 Sections or fewer. A lone slice is the whole circle, its count in the middle.
    """
    live = [(label, n, tone) for label, n, tone in parts if n]
    total = sum(n for _, n, _ in live)
    if len(live) == 1:
        label, n, tone = live[0]
        return [PieSlice(label, n, tone, "", "50.00", "50.00", True)]
    out, at = [], -math.pi / 2
    for label, n, tone in live:
        sweep = 2 * math.pi * n / total
        end = at + sweep
        outside = sweep < 0.25
        mid, reach = at + sweep / 2, radius * (1.19 if outside else 0.6 if sweep > 0.9 else 0.7)
        start = f"{50 + radius * math.cos(at):.2f} {50 + radius * math.sin(at):.2f}"
        stop = f"{50 + radius * math.cos(end):.2f} {50 + radius * math.sin(end):.2f}"
        d = f"M50 50 L{start} A{radius} {radius} 0 {int(sweep > math.pi)} 1 {stop} Z"
        x, y = f"{50 + reach * math.cos(mid):.2f}", f"{50 + reach * math.sin(mid):.2f}"
        out.append(PieSlice(label, n, tone, d, x, y, False, outside))
        at = end
    return out
