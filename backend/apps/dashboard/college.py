"""The blocks of Admin's dashboard below the task lists: who holds each post, and where the college stands."""

import datetime
from collections import Counter, defaultdict
from itertools import groupby

from django.db.models import Count, Q
from django.template.defaultfilters import pluralize
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Branch, Faculty, Student, prime_numeral
from apps.academics.services import FACULTY_LACKS, STUDENT_LACKS
from apps.accounts.models import HodBranchAssignment, User
from apps.batches import workspace
from apps.batches.models import YearCoordinator
from apps.core import roles
from apps.reviews.models import Review, ReviewSession

from . import overview, tasks, viz

# ------------------------------------------------------------------ who holds each post


def coordinators():
    """{Year pk: [duty]} of the coordinators who are still on the faculty."""
    held = {}
    for duty in (
        YearCoordinator.objects.filter(
            active=True, faculty__status=Faculty.Status.ACTIVE, faculty__user__is_active=True
        )
        .select_related("faculty__user")
        .order_by("faculty__user__full_name")
    ):
        held.setdefault(duty.year_id, []).append(duty)
    return held


def vacant_branches():
    return Branch.objects.filter(active=True).exclude(pk__in=HodBranchAssignment.objects.values("branch"))


def offices(offerings, now):
    """The Head, the HoDs and each Year's coordinators, with the link that fills an empty post."""
    heads = User.objects.filter(is_active=True, roles__code=roles.HEAD).order_by("full_name")
    rows = [
        {
            "post": "Head of Projects",
            "people": [_person(user, user, now) for user in heads],
            "url": reverse("accounts:user_list"),
            "action": "Choose",
        },
        {"post": "HoD", "people": _hods(now), "vacant": _to_appoint()},
    ]
    held, page = coordinators(), reverse("batches:coordinators")
    for year in dict.fromkeys(o.year for o in offerings):
        users = [duty.faculty.user for duty in held.get(year.pk, [])]
        rows.append(
            {
                "post": f"{year} coordinator",
                "people": [_person(user, user, now) for user in users],
                "url": f"{page}#year-{year.pk}",
                "action": "Assign",
            }
        )
    return rows


def _person(user, account, now, note="", url=""):
    """`account` is the login they use for the post: an HoD has one of its own."""
    return {
        "name": user.full_name,
        "note": note,
        "phone": user.phone,
        "seen": viz.signed_in(account, now),
        "url": url,
    }


def _hods(now):
    held = {}
    for duty in (
        HodBranchAssignment.objects.filter(branch__active=True)
        .select_related("branch", "appointment__user", "appointment__faculty__user")
        .order_by("branch__code")
    ):
        held.setdefault(duty.appointment, []).append(duty.branch.code)
    return [
        _person(hod.faculty.user, hod.user, now, ", ".join(codes), reverse("accounts:hod_edit", args=[hod.pk]))
        for hod, codes in held.items()
    ]


def _to_appoint():
    page = reverse("accounts:hod_appoint")
    return [{"code": branch.code, "url": f"{page}?branch={branch.pk}"} for branch in vacant_branches().order_by("code")]


# ------------------------------------------------------------------ missing from records

DETAILS = {"phone": "Phone number", "email": "Email address", "photo": "Photo", "section": "Year or Section"}


def missing():
    """What the records of active students and faculty lack: a cell for each, whose number opens the list of them."""
    students = _lacking(Student, STUDENT_LACKS, reverse("academics:student_list") + "?year=&status=ACTIVE")
    faculty = _lacking(Faculty, FACULTY_LACKS, reverse("academics:faculty_list") + "?status=ACTIVE")
    rows = [{"what": what, "cells": (students[key], faculty.get(key))} for key, what in DETAILS.items()]
    return [row for row in rows if any(cell and cell["n"] for cell in row["cells"])]


def _lacking(model, lacks, page):
    counts = model.objects.filter(status=model.Status.ACTIVE).aggregate(
        **{key: Count("pk", filter=without) for key, (_, without) in lacks.items()}
    )
    return {key: {"n": n, "url": f"{page}&missing={key}" if n else ""} for key, n in counts.items()}


# ------------------------------------------------------------------ Sections

# Where a Section stands: its colour, and its words in the legend.
STATES = {
    "finalised": ("good", "finalised"),
    "awaiting": ("wait", "awaiting confirmation"),
    "unassigned": ("bad", "with unassigned students"),
    "setup": ("bad", "not set up"),
}
# A Batch on its milestone, in the same colours.
PARTS = (
    ("good", (overview.ON_TRACK, overview.DUE_SOON)),
    ("wait", (overview.AWAITING,)),
    ("bad", (overview.OVERDUE, overview.CHANGES, overview.BLOCKED)),
)


def sections(offerings, states, now):
    """Every Section as a tile by Year and branch, and what the Batches and students there have reached."""
    batches = defaultdict(list)
    for state in states:
        batches[state.batch.offering_id].append(state)
    reviews, people = _next_sessions(offerings, now), _signed_in_by_branch()
    years = []
    for year, in_year in groupby(offerings, key=lambda o: o.year):
        rows = []
        for code, group in groupby(in_year, key=workspace.branch_name):
            here = list(group)
            branch = here[0].branch_id
            rows.append(
                {
                    "code": code,
                    "cells": [_cell(o, batches[o.pk], reviews.get(o.pk), now) for o in here],
                    "url": f"{reverse('dashboard:head_batches')}?year={year.pk}&branch={branch or 0}",
                    "signed": people.get((year.pk, branch)),
                    **_standing([state for o in here for state in batches[o.pk]]),
                }
            )
        years.append({"year": str(year), "branches": rows})
    counts = Counter(o.tile.key for o in offerings)
    legend = [
        {"n": counts[key], "text": text, "tone": tone, "url": tasks.sections(key)}
        for key, (tone, text) in STATES.items()
        if counts[key]
    ]
    return {"years": years, "legend": legend}


def _standing(states):
    """The titles of these Batches, and where the ones still going stand on their milestone, in words and as a bar."""
    going = [s for s in states if s.state != overview.CLOSED]
    counts = Counter(s.state for s in going)
    by_milestone = defaultdict(Counter)
    for s in going:
        by_milestone[s.milestone.definition.sequence_no if s.milestone else None][s.state] += 1
    words = []
    for number in sorted(by_milestone, key=lambda n: (n is None, n)):
        found = by_milestone[number]
        told = [f"{found[key]} {label[0].lower()}{label[1:]}" for key, label in overview.LABELS.items() if found[key]]
        words.append(f"M{number}: {', '.join(told)}" if number else f"{found.total()} past every milestone")
    return {
        "batches": len(states),
        "titles": sum(s.titled for s in states),
        "milestones": "; ".join(words),
        "parts": [{"tone": tone, "n": n} for tone, keys in PARTS if (n := sum(counts[key] for key in keys))],
    }


def _cell(offering, states, session, now):
    tile = offering.tile
    waits = {
        "finalised": "finalised",
        "awaiting": f"waiting for {tile.count} Mentor{pluralize(tile.count)}",
        "unassigned": f"{tile.count} student{pluralize(tile.count)} without a Batch",
        "setup": tile.reason[:1].lower() + tile.reason[1:],
    }
    tip = [waits[tile.key]]
    if states:
        here = _standing(states)
        tip.append(f"{here['titles']} of {here['batches']} Batch{pluralize(here['batches'], 'es')} titled")
        tip += [here["milestones"]] if here["milestones"] else []
    if session:
        start = timezone.make_aware(datetime.datetime.combine(session.date, session.start_time))
        day = viz.day(start, now)
        tip.append(f"{session.review} {day}" if day == "today" else f"{session.review} on {day}")
    return {
        "label": prime_numeral(offering.section.code) or offering.section.code,
        "tone": STATES[tile.key][0],
        "tip": tip,
        "name": str(offering),
        "url": workspace.section_url(offering),
    }


def _next_sessions(offerings, now):
    """{Section pk: its next review session}"""
    ahead = (
        ReviewSession.objects.filter(
            offering__in=[o.pk for o in offerings if o.pk],
            status=ReviewSession.Status.SCHEDULED,
            date__gte=timezone.localdate(now),
        )
        .exclude(review__status=Review.Status.COMPLETED)
        .select_related("review")
        .order_by("date", "start_time")
    )
    found = {}
    for session in ahead:
        found.setdefault(session.offering_id, session)
    return found


def _signed_in_by_branch():
    """{(Year pk, branch pk): who has signed in}, as the Students list counts them: Prime students in their branch."""
    page = reverse("academics:student_list")
    rows = (
        Student.objects.filter(status=Student.Status.ACTIVE)
        .order_by()
        .values_list("current_year", "branch")
        .annotate(total=Count("pk"), n=Count("pk", filter=Q(user__last_login__isnull=False)))
    )
    return {
        (year, branch): {
            "n": n,
            "total": total,
            "share": viz.percent(n, total),
            "url": f"{page}?year={year}&branch={branch}&status=ACTIVE&signin=never" if n < total else "",
        }
        for year, branch, total, n in rows
    }


# ------------------------------------------------------------------ Mentors


def mentors(semester, offerings, states, owed, now):
    """Each Mentor of the semester: Sections, Batches, what waits for them (stuck.on_mentors), and what moves it on.

    First whoever holds Batches and has never signed in, then by the days the oldest has waited, then by how many wait.
    """
    rows = {}
    for offering in offerings:
        for duty in offering.active_mentors:
            row = rows.setdefault(
                duty.faculty_id, {"user": duty.faculty.user, "sections": 0, "batches": 0, "since": []}
            )
            row["sections"] += 1
    if not rows:
        return []
    decisions, titles = Counter(), Counter()
    for state in states:
        duty = state.batch.mentor_assignment
        if not duty.active:
            continue
        rows[duty.faculty_id]["batches"] += 1
        if state.state == overview.AWAITING:
            decisions[duty.faculty_id] += 1
            rows[duty.faculty_id]["since"].append(state.since)
    for proposal in owed.titles:
        duty = proposal.project.batch.mentor_assignment
        if duty.active:
            titles[duty.faculty_id] += 1
            rows[duty.faculty_id]["since"].append(proposal.submitted_at)

    page, change = reverse("dashboard:head_batches"), reverse("batches:mentor_assignment")
    found = []
    for pk, row in rows.items():
        user, since = row["user"], min(row["since"], default=None)
        days = (now - since).days if since else -1
        counted = ((decisions[pk], "decision", "awaiting"), (titles[pk], "title", "title"))
        found.append(
            {
                "pk": pk,
                "name": user.full_name,
                "phone": user.phone,
                "seen": viz.signed_in(user, now),
                "never": user.last_login is None and row["batches"] > 0,
                "sections": row["sections"],
                "batches": {"n": row["batches"], "url": f"{page}?mentor={pk}"},
                "waiting": [
                    {"n": n, "text": f"{word}{pluralize(n)}", "url": f"{page}?state={state}&mentor={pk}"}
                    for n, word, state in counted
                    if n
                ],
                "since": f"since {viz.day(since, now)}" if since else "",
                "remind": tasks.reminder(
                    [(user.pk, key) for key in owed.due.get(user, ())],
                    reverse("dashboard:remind_mentors"),
                    now=now,
                    told=owed.told,
                ),
                "replace": f"{change}?semester={semester.pk}&year=all&mentor={pk}",
                "order": (user.last_login is not None or not row["batches"], -days, -decisions[pk] - titles[pk]),
            }
        )
    return sorted(found, key=lambda row: (*row.pop("order"), row["name"]))
