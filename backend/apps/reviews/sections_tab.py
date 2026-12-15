"""The Review page's Sections tab: counts per problem, Year / Branch / status filters and pages.

Display only: readiness and its rules come from scheduling.section_readiness (BR-145, BR-146).
"""

from itertools import groupby
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.urls import reverse

from apps.academics.models import branch_choices

from . import scheduling
from .policies import section_ids_for

PER_PAGE = 25
# The normal state of a Section before scheduling: it lacks only sessions or Reviewers, set on this
# review's own pages. The same words (and yellow tone) on the Sessions and Reviewers pages and the dashboard.
SETUP_LABEL = "Needs set-up"  # this page; the panel and other pages name the detail
SETUP_NEEDS = {"sessions_none", "sessions_some", "reviewers_none", "reviewers_some"}
STATUS_CHIPS = [
    ("needs", "Needs action"),
    ("ready", "Ready"),
    ("setup", SETUP_LABEL),
    ("waiting", "Waiting"),
    ("blocked", "Blocked"),
    ("scheduled", "Scheduled or later"),  # includes Evaluation open and Released; the tiles tell them apart
    ("all", "All"),
]
STATES = {state for state, _ in STATUS_CHIPS}

BULK_REVIEWERS = "Assign Reviewers for many Sections"
# Readiness `needs` key → (what the Sections lack, where it is fixed, link label).
NEEDS = {
    "formation": ("Batches are not finalised.", "batches:formation", "View Batches"),
    "mentor": ("A Batch has no active Mentor.", "batches:mentor_assignment", "Assign Mentors"),
    # The bulk pages, named as such: one Section at a time is the row's Set up panel.
    "sessions_none": ("No Batch has a session yet.", "reviews:sessions", "Add sessions for many Sections"),
    "sessions_some": ("Some Batches have no session.", "reviews:sessions", "Add sessions for many Sections"),
    "reviewers_none": ("No Batch has a Reviewer yet.", "reviews:reviewer_assignment", BULK_REVIEWERS),
    "reviewers_some": ("Some Batches have no Reviewer.", "reviews:reviewer_assignment", BULK_REVIEWERS),
}
REVIEW_LINKS = {"reviews:sessions", "reviews:reviewer_assignment"}
# Problems whose row text is word for word the "Still to do" line (the others name the Batches).
SAME_TEXT = {"formation", "sessions_none", "reviewers_none"}


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _state(row, waiting):
    if row["publication"]:
        return "scheduled"
    if row["problems"]:
        # Red only for a real blocker (Batches not final, no Mentor); missing sessions / Reviewers is set-up.
        return "setup" if set(row["needs"]) <= SETUP_NEEDS else "blocked"
    return "waiting" if waiting else "ready"


BLOCKING_NEEDS = {"formation", "mentor"}  # a real blocker (red), not routine set-up
NAME_UP_TO = 3  # blocked Sections named on the "Still to do" line when there are this few


def need_lines(review, rows):
    """One line per distinct problem: how many Sections have it and where to fix it. Real blockers come
    first and are marked; "no session" and "no Reviewer" on the same number of Sections share one line."""
    counts, where = {}, {}
    for row in rows:
        for key in row["needs"]:
            if key in SETUP_NEEDS and row.get("state") == "blocked":
                continue  # a blocked Section is counted (and named) under its blocker, not again as routine set-up
            counts[key] = counts.get(key, 0) + 1
            where.setdefault(key, []).append(row["offering"])
    detail = reverse("reviews:detail", args=[review.pk])
    lines = []
    for key, (text, url_name, label) in NEEDS.items():
        if key in counts:
            url = reverse(url_name) + (f"?review={review.pk}" if url_name in REVIEW_LINKS else "")
            lines.append(
                {
                    "key": key,
                    "count": counts[key],
                    "text": text,
                    "links": [(url, label)],
                    "blocked": key in BLOCKING_NEEDS,
                    # A few blocked Sections are named, each linking to its row; the button still fixes them.
                    "named": [(str(o), f"{detail}?tab=sections&sec={o.pk}#sec-{o.pk}") for o in where[key]]
                    if key in BLOCKING_NEEDS and counts[key] <= NAME_UP_TO
                    else [],
                }
            )
    by_key = {line["key"]: line for line in lines}
    sessions, reviewers = by_key.get("sessions_none"), by_key.get("reviewers_none")
    if sessions and reviewers and sessions["count"] == reviewers["count"]:
        n = sessions["count"]
        sessions["text"] = f"need{'s' if n == 1 else ''} sessions and Reviewers."
        sessions["merged"] = True
        sessions["links"] += reviewers["links"]
        lines.remove(reviewers)
    return lines


def _filtered(rows, keep, may_act):
    """Apply the Year / Branch / status filters to `rows`; `keep` is normalised in place."""
    defaulted = keep["status"] not in STATES
    years = list(dict.fromkeys(r["offering"].year for r in rows))
    if keep["year"] != "all" and keep["year"] not in {str(y.pk) for y in years}:
        # Every Year: the tile grid shows all Sections at once, so there is nothing to page through.
        keep["year"] = "all" if len(years) > 1 else ""
    in_year = [r for r in rows if keep["year"] in ("", "all", str(r["offering"].year_id))]
    branches = branch_choices(r["offering"].branch for r in in_year)
    if keep["branch"] not in {str(b.pk) for b in branches}:
        keep["branch"] = ""
    placed = [r for r in in_year if keep["branch"] in ("", str(r["offering"].branch_id))]
    if defaulted:
        # Start on what needs action, unless that is just Needs set-up plus Blocked (their chips say it).
        keep["status"] = (
            "needs" if may_act and any(r["needs_action"] for r in placed) and not _needs_is_sum(placed) else "all"
        )
    if keep["status"] == "needs":
        shown = [r for r in placed if r["needs_action"]]
    elif keep["status"] == "all":
        shown = placed
    else:
        shown = [r for r in placed if r["state"] == keep["status"]]
    return years, branches, placed, shown


def _needs_is_sum(placed):
    """True when "Needs action" lists exactly the Sections that are Needs set-up or Blocked (a chip that repeats two others)."""
    needs = {r["offering"].pk for r in placed if r["needs_action"]}
    return needs == {r["offering"].pk for r in placed if r["state"] in ("setup", "blocked")}


def _chips(placed, active):
    """((state, label, count) chips, {left-out state: the chip showing the same Sections}).

    The set depends on the Sections, never on the chosen chip, so the row does not change as you click.
    "Needs action" is always there; any other chip that is empty or lists the same Sections as an earlier one is left out."""
    sets = {
        "needs": {r["offering"].pk for r in placed if r["needs_action"]},
        **{s: {r["offering"].pk for r in placed if r["state"] == s} for s in ("ready", "setup", "waiting", "blocked")},
        "scheduled": {r["offering"].pk for r in placed if r["state"] == "scheduled"},
        "all": {r["offering"].pk for r in placed},
    }
    kept, out, alias = [], [], {}
    for state, label in STATUS_CHIPS:
        found = sets[state]
        if state == "needs" and active != "needs" and (not found or _needs_is_sum(placed)):
            continue
        if state != "needs":
            if not found:
                continue
            twin = next((k for k in kept if sets[k] == found), None)
            if twin is None and state != "all" and found == sets["all"]:
                twin = "all"  # "All" is the one chip that names a full set (unless "Needs action" already does)
            if twin is not None:
                alias[state] = twin
                continue
        kept.append(state)
        out.append((state, label, len(found)))
    alias = {s: (a if a in kept else alias.get(a, a)) for s, a in alias.items()}
    if active in STATES and active not in kept and active not in alias:
        out.append((active, dict(STATUS_CHIPS)[active], len(sets[active])))  # an empty chip reached by a link
    return out, alias


def _shared_needs(rows):
    """Problems every Section that still needs something shares; "Still to do" states them once."""
    needing = [r for r in rows if r["needs"]]
    if not needing:
        return set()
    shared = set(needing[0]["needs"])
    for r in needing[1:]:
        shared &= set(r["needs"])
    return shared & SAME_TEXT


def sections_tab(request, review, may_act, waiting):
    """Context for the Sections tab. `waiting`: review-level set-up still blocks every Section."""
    rows = scheduling.section_readiness(review)  # once per page; "ready" is derived from it
    visible = section_ids_for(request.user, review)  # None: every Section (Head, Admin)
    if visible is not None:
        rows = [r for r in rows if r["offering"].pk in visible]
    ready = scheduling.ready_sections(review, rows)
    shared = _shared_needs(rows) if may_act else set()
    for r in rows:
        r["state"] = _state(r, waiting)
        r["review_waiting"] = waiting and r["state"] != "scheduled"
        r["needs_action"] = r["state"] != "scheduled" or bool(r["problems"])
        # The row repeats a problem only when "Still to do" does not already say it for every Section.
        r["own_problems"] = [p for p, key in zip(r["problems"], r["needs"], strict=True) if key not in shared]
    if not may_act:  # a Mentor whose own Batches hold a Section up sees it as theirs to act on (yellow), as on /batches/
        from apps.batches.models import MentorAssignment

        mine = set(
            MentorAssignment.objects.filter(faculty__user=request.user, active=True).values_list("offering_id", flat=True)
        )
        for r in rows:
            r["yours"] = (
                r["state"] == "blocked" and r["offering"].pk in mine and "Batches are not finalised." in r["problems"]
            )

    keep = {k: request.GET.get(k, "") for k in ("year", "branch", "status")}
    focus = next((r for r in rows if r["offering"].pk == _int(request.GET.get("sec"))), None)
    asked = focus is not None  # a link to one Section; a lone Section opens by itself without changing tab or filters
    years, branches, placed, shown = _filtered(rows, keep, may_act)

    if focus is None and len(rows) == 1:  # a single Section has nothing to choose between: it opens
        focus = rows[0]
    if focus is None and not may_act:  # a Mentor or Reviewer with one scheduled Section sees its sessions at once
        scheduled = [r for r in rows if r["state"] == "scheduled"]
        if len(scheduled) == 1:
            focus = scheduled[0]
    paginator = Paginator(shown, PER_PAGE)
    number = request.GET.get("page")
    if focus is not None and focus in shown:
        number = shown.index(focus) // PER_PAGE + 1
    page = paginator.get_page(number)
    base = {"tab": "sections", **{k: v for k, v in keep.items() if v and k != "status"}}
    # A Status or Batch count that is the same on every listed row is said once, not on each row.
    states = {r["state"] for r in shown}
    same_state = shown[0] if len(shown) > 1 and len(states) == 1 else None
    # When one state covers more than 90% of the rows, the Status column shows only the exceptions.
    tally = {}
    for r in shown:
        tally[r["state"]] = tally.get(r["state"], 0) + 1
    top = max(tally, key=tally.get) if tally else None
    common_state = (
        next(r for r in shown if r["state"] == top)
        if top and not same_state and len(shown) > 1 and tally[top] * 10 > len(shown) * 9
        else None
    )
    same_batches = len(shown) > 1 and len({r["batches"] for r in shown}) == 1
    chips, alias = _chips(placed, keep["status"])
    keep["status"] = alias.get(keep["status"], keep["status"])  # a chip left out as a repeat shows as the one kept
    # After scheduling, a Section moves on: Evaluation open once a session date has come, Released once results are out.
    from django.utils import timezone

    released = dict(review.releases.values_list("offering_id", "released_at"))
    started = set(review.sessions.filter(date__lte=timezone.localdate()).values_list("offering_id", flat=True))
    for r in rows:
        pk = r["offering"].pk
        r["released_at"] = released.get(pk) if r["state"] == "scheduled" else None
        r["phase"] = (
            ("released" if pk in released else "evaluating" if pk in started else "scheduled")
            if r["state"] == "scheduled"
            else None
        )
    grid = _grid(rows, shown, focus, may_act)
    lines = need_lines(review, rows) if may_act else []
    tiles = [t for y in grid for b in y["branches"] for t in b["tiles"]]
    return {
        "grid": grid,
        "none_shown": not shown,
        "grid_states": {t["state"] for t in tiles if not t["dim"]},  # the legend names only what is drawn in colour
        "grid_legend": [
            (s, w[:1].upper() + w[1:])
            for s in ("yours", "ready", "waiting", "blocked", "scheduled", "evaluating", "released")  # white "needs set-up" tiles are the default: no key
            for w in [TILE_WORDS[s] if may_act or s != "waiting" else "not scheduled yet"]  # as each tile says
            if s in {t["state"] for t in tiles if not t["dim"]}
        ],
        "grid_dimmed": any(t["dim"] for t in tiles),
        "grid_progress": any(t["pct"] for t in tiles if not t["dim"]),
        "next_url": _next_url(rows, shown, focus, base, keep["status"], _carried(request)) if may_act else "",
        "readiness": page.object_list,
        "page": page,
        "querystring": urlencode({**base, "status": keep["status"]}),
        "chip_query": urlencode(base),
        "chips": chips,
        "filters": keep,
        "years": years,
        "branches": branches,
        "has_sections": bool(rows),
        "own_sections_only": visible is not None,
        "ready": ready,
        "summary": {"total": len(rows)},
        "need_lines": lines,
        # Only real blockers go in the card above the tabs; set-up work is the chips and bulk links of the Sections tab.
        "blocked_lines": [n for n in lines if n["blocked"]],
        "focus": focus["offering"].pk if asked else None,
        "focus_row": focus,
        "same_state": same_state,
        "common_state": common_state,
        "same_batches": same_batches,
    }


def _carried(request):
    """The last session's date, venue, length and next free start, carried to the next Section's form."""
    from .section_row import TYPED

    return {k: request.GET[k] for k in TYPED if request.GET.get(k)}


def _next_url(rows, shown, focus, base, status, carry=None):
    """Link to the next Section after the open one, in grid order, that is in the current filter and not scheduled."""
    if focus is None:
        return ""
    listed = {r["offering"].pk for r in shown}
    later = rows[rows.index(focus) + 1 :]
    nxt = next((r for r in later if r["offering"].pk in listed and r["state"] != "scheduled"), None)
    if nxt is None:
        return ""
    pk = nxt["offering"].pk
    return f"?{urlencode({**base, 'status': status, 'sec': pk, **(carry or {})})}#sec-{pk}"


TILE_WORDS = {
    "scheduled": "scheduled",
    "ready": "ready to schedule",
    "setup": "needs set-up",
    "waiting": "waiting for the review set-up",
    "blocked": "blocked",
    "yours": "needs your confirmation",
    "evaluating": "evaluation open",
    "released": "released",
}


def _grid(rows, shown, focus, may_act):
    """Every Section as a tile, Year -> Branch -> Section, coloured by its state. Tiles outside the status filter are
    dimmed, not removed, so the grid keeps its shape; the chosen Section opens its panel under the grid.
    Whoever cannot set Sections up sees only scheduled or not yet: every unscheduled tile is one grey."""
    matched = {r["offering"].pk for r in shown}
    years = []
    for year, in_year in groupby(rows, key=lambda r: r["offering"].year):
        branches = []
        for branch, in_branch in groupby(in_year, key=lambda r: r["offering"].branch):
            tiles = []
            for r in in_branch:
                o = r["offering"]
                state = r["state"] if may_act or r["state"] == "scheduled" else "yours" if r.get("yours") else "waiting"
                if state == "scheduled":
                    state = r.get("phase") or "scheduled"
                said = (
                    TILE_WORDS[state]
                    if may_act or state in ("scheduled", "evaluating", "released", "yours")
                    else "not scheduled yet"
                )
                if may_act and r["state"] in ("setup", "blocked") and r["batches"]:
                    said += f" · {r['scheduled']}/{r['batches']} sessions · {r['assigned']}/{r['batches']} Reviewers"
                if may_act and r["problems"]:  # what it lacks, in words, so the tile alone tells a screen reader
                    said += " · " + " ".join(r["problems"])
                # How far set-up has come (sessions and Reviewers, each per Batch): drawn as a fill on the tile.
                pct = round(100 * (r["scheduled"] + r["assigned"]) / (2 * r["batches"])) if r["batches"] else 0
                tiles.append(
                    {
                        "pct": pct if may_act and r["state"] == "setup" else 0,
                        "offering": o,
                        "code": o.section.code,
                        "state": state,
                        "label": f"{o}: {said}",
                        "dim": o.pk not in matched,
                        "focus": focus is not None and o.pk == focus["offering"].pk,
                    }
                )
            branches.append({"code": branch.code if branch is not None else "Prime", "tiles": tiles})
        years.append({"year": year, "branches": branches})
    return years
