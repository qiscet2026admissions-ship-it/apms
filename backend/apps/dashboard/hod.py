"""What a Head of Department sees on the Sections pages: read-only, always inside a resolved HodScope.

Every function takes the scope from apps.batches.hod_scope and only ever reads the Batches and
students it permits. Status rules come from overview.py, attendance from the progress entries.
Marks, rankings, progress-entry text, discussions and files are never loaded here: the project
page shows them, under its own permissions.
"""

import datetime
from dataclasses import dataclass, field

from django.db.models import Count, Q
from django.utils import timezone

from apps.academics.models import offering_sort_key, prime_numeral, roman
from apps.accounts.models import HodBranchAssignment
from apps.batches.models import SectionOffering
from apps.projects.models import ProgressAttendance

from . import overview

ATTENTION_DAYS = 3  # HoD list only; the Head's seven-day follow-up is unchanged

BLOCKED, OVERDUE, LATE_MARKS, AWAITING = "blocked", "overdue", "late_marks", "awaiting"
REASON_LABELS = {
    BLOCKED: "Blocked",
    OVERDUE: "Overdue student submission",
    LATE_MARKS: "Overdue Mentor evaluation",
    AWAITING: "Awaiting Mentor decision",
}


@dataclass
class Reason:
    code: str
    detail: str = ""
    since: datetime.datetime | None = None
    deadline: datetime.datetime | None = None

    @property
    def label(self):
        return REASON_LABELS[self.code]


@dataclass
class HodBatch:
    """One permitted Batch with its single status and every attention reason that applies."""

    state: overview.BatchState
    participation: object
    reasons: list = field(default_factory=list)
    now: datetime.datetime | None = None

    @property
    def batch(self):
        return self.state.batch

    @property
    def mentor(self):
        """The responsible Mentor's Faculty record, or None."""
        assignment = self.batch.mentor_assignment
        return assignment.faculty if assignment and assignment.active else None

    @property
    def wait_days(self):
        since = next((r.since for r in self.reasons if r.since), None)
        return (self.now - since).days if since else None

    @property
    def deadline(self):
        return next((r.deadline for r in self.reasons if r.deadline), None) or self.state.deadline

    @property
    def needs_attention(self):
        return bool(self.reasons)

    def has(self, code):
        return any(r.code == code for r in self.reasons)


def _active_days(since, now):
    return (now - since) / datetime.timedelta(days=1)


def batches(scope, now=None, only=None):
    """[HodBatch] for every permitted Batch in the selected semester and branches, each Batch once."""
    now = now or timezone.now()
    if not scope.access_allowed or scope.semester is None:
        return []
    participation = scope.participation_map(only)
    ids = list(participation)
    if not ids:
        return []
    states = overview.batch_states(scope.semester, now, batch_ids=ids)
    historical = scope.is_historical_semester  # completed work is not current follow-up: no reasons at all
    late = {}
    if not historical:
        for batch, review, evaluation in overview.overdue_evaluations(scope.semester, now, batch_ids=ids):
            late.setdefault(batch.pk, []).append((review, evaluation))
    out = []
    for state in states:
        reasons = []
        flags = None if historical else state.extra.get("flags")
        if flags:
            for text in flags["blocked"]:
                reasons.append(Reason(BLOCKED, text))
            if flags["overdue"]:
                due = state.milestone.effective_deadline if state.milestone else state.deadline
                reasons.append(Reason(OVERDUE, _milestone_name(state), deadline=due))
            since = flags["awaiting_since"]
            if since is not None and _active_days(since, now) >= ATTENTION_DAYS:
                reasons.append(Reason(AWAITING, _awaiting_detail(state), since=since))
        if state.state != overview.CLOSED:
            for review, evaluation in late.get(state.batch.pk, []):
                due = (
                    evaluation.reopened_until
                    if evaluation and evaluation.status == "REOPENED"
                    else review.evaluation_deadline
                )
                reasons.append(Reason(LATE_MARKS, review.name, deadline=due))
        out.append(HodBatch(state, participation[state.batch.pk], reasons, now))
    return out


def _milestone_name(state):
    milestone = state.milestone
    return f"M{milestone.definition.sequence_no} {milestone.definition.name}" if milestone else ""


def _awaiting_detail(state):
    """The milestone; a milestone with nothing to submit waits for the Mentor's progress check instead."""
    name = _milestone_name(state)
    return name if state.extra.get("submission") or not name else f"{name} progress check"


def attention(rows):
    """Batches needing attention: blocked first, then the longest-waiting and earliest deadline."""
    order = {BLOCKED: 0, OVERDUE: 1, LATE_MARKS: 2, AWAITING: 3}
    far = datetime.datetime.max.replace(tzinfo=datetime.UTC)

    def key(r):
        return (min(order[x.code] for x in r.reasons), r.deadline or far, r.batch.number)

    return sorted((r for r in rows if r.needs_attention), key=key)


def counts(rows):
    active = [r for r in rows if r.state.state != overview.CLOSED]
    return {
        "batches": len(rows),
        "active": len(active),
        "closed": len(rows) - len(active),
        "attention": sum(1 for r in rows if r.needs_attention),
        BLOCKED: sum(1 for r in rows if r.has(BLOCKED)),
        OVERDUE: sum(1 for r in rows if r.has(OVERDUE)),
        LATE_MARKS: sum(1 for r in rows if r.has(LATE_MARKS)),
        AWAITING: sum(1 for r in rows if r.has(AWAITING)),
    }


def attendance(scope, student_ids):
    """{student id: (present, recorded)} over the selected semester's project hours, withdrawn entries excluded."""
    if not student_ids or scope.semester is None:
        return {}
    return {
        row["student_id"]: (row["present"], row["total"])
        for row in ProgressAttendance.objects.filter(
            log__project__batch__offering__semester=scope.semester,
            log__withdrawn_at__isnull=True,
            student_id__in=student_ids,
        )
        .values("student_id")
        .annotate(present=Count("pk", filter=Q(present=True)), total=Count("pk"))
    }


def student_rows(scope, batches=None):
    """Permitted students (intersection of assigned and selected branches) with their Batch and attendance."""
    members = list(
        scope.members_queryset(batches).select_related(
            "batch__offering__year", "batch__offering__branch", "batch__offering__section"
        )
    )
    counts_ = attendance(scope, [m.enrollment.student_id for m in members])
    out = []
    for m in members:
        present, total = counts_.get(m.enrollment.student_id, (0, 0))
        out.append(
            {
                "student": m.enrollment.student,
                "batch": m.batch,
                "is_leader": m.batch.leader_id == m.enrollment.student_id,
                "present": present,
                "recorded": total,
            }
        )
    out.sort(key=lambda row: (row["batch"].offering_id, row["batch"].number, row["student"].roll_number))
    return out


# ------------------------------------------------------------------ Sections home


def of_branches(branches):
    """{branch id: its HoD}, as the teacher whose name and phone number the college knows."""
    posts = HodBranchAssignment.objects.filter(branch__in=branches).select_related("appointment__faculty__user")
    return {post.branch_id: post.appointment.faculty.user for post in posts}


def with_attention(name, count):
    """What a tile says aloud: its Section or branch, and how many Batches there need attention."""
    if not count:
        return str(name)
    need = "Batch needs" if count == 1 else "Batches need"
    return f"{name}, {count} {need} attention"


@dataclass
class SectionTile:
    """One Section on the home: its numeral, and how many of its permitted Batches need attention."""

    offering: object
    batches: int = 0
    attention: int = 0

    @property
    def numeral(self):
        code = self.offering.section.code
        return prime_numeral(code) or code  # a Prime line already says Prime

    @property
    def aria(self):
        return with_attention(self.offering, self.attention)


def section_groups(scope, rows):
    """[{"year", "lines": [{"label", "tiles"}]}]: by Year, then branch (Prime last), Sections in numeric order.

    Every Section of the selected branches has a tile, with Batches or not. A Prime Section has one only when
    one of its Batches has a student from those branches, and counts only those Batches (`rows`).
    """
    if not scope.access_allowed or scope.semester is None:
        return []
    offerings = {
        o.pk: o
        for o in SectionOffering.objects.filter(
            semester=scope.semester, branch_id__in=scope.selected_branch_ids
        ).select_related("year", "branch", "section")
    }
    for r in rows:
        offerings.setdefault(r.batch.offering_id, r.batch.offering)
    tiles = {pk: SectionTile(o) for pk, o in offerings.items()}
    for r in rows:
        tile = tiles[r.batch.offering_id]
        tile.batches += 1
        tile.attention += r.needs_attention
    one_branch = len(scope.selected_branches) == 1
    groups = []
    for tile in sorted(tiles.values(), key=lambda t: offering_sort_key(t.offering)):
        o = tile.offering
        if not groups or groups[-1]["year"].pk != o.year_id:
            groups.append({"year": o.year, "lines": []})
        lines = groups[-1]["lines"]
        if not lines or lines[-1]["branch_id"] != o.branch_id:
            label = "Prime" if o.branch_id is None else ("" if one_branch else o.branch.code)
            lines.append({"branch_id": o.branch_id, "label": label, "tiles": []})
        lines[-1]["tiles"].append(tile)
    return groups


# ------------------------------------------------------------------ one Section


def section_page(scope, offering):
    """A Section's permitted Batches under their Mentors, with each Batch's permitted students.

    Mentors with Batches needing attention come first, then by name; Batches without an active Mentor gather
    last. Within a Mentor: Batches needing attention (as `attention` orders them), then the rest by number.
    Refused (ActionNotAllowed) unless the Section is in the HoD's branches or holds a permitted Prime Batch.
    """
    from apps.core.permissions import ActionNotAllowed

    permitted = list(
        scope.batches_queryset()
        .filter(offering=offering)
        .select_related("offering__year", "offering__branch", "offering__section")
    )
    own_branch = offering.branch_id is not None and offering.branch_id in scope.selected_branch_ids
    if not own_branch and not permitted:
        raise ActionNotAllowed("You do not have access to this Section.")
    rows = batches(scope, only=permitted) if permitted else []
    students = {}
    for row in student_rows(scope, permitted) if permitted else []:
        row["low"] = bool(row["recorded"]) and row["present"] * 4 < row["recorded"] * 3  # below 75%
        students.setdefault(row["batch"].pk, []).append(row)
    groups = {}
    for r in rows:
        r.students = students.get(r.batch.pk, [])
        mentor = r.mentor
        groups.setdefault(mentor.pk if mentor else None, {"mentor": mentor, "rows": []})["rows"].append(r)
    for group in groups.values():
        first = attention(group["rows"])
        group["attention"] = len(first)
        rest = sorted((r for r in group["rows"] if not r.needs_attention), key=lambda r: r.batch.number)
        group["rows"] = first + rest
    named = sorted(
        (g for key, g in groups.items() if key is not None),
        key=lambda g: (not g["attention"], g["mentor"].user.full_name, g["mentor"].employee_id),
    )
    return {
        "groups": named + ([groups[None]] if None in groups else []),
        "students": students,
        "batch_count": len(rows),
        "students_count": sum(len(rows_) for rows_ in students.values()),
        "attention": sum(1 for r in rows if r.needs_attention),
    }


# ------------------------------------------------------------------ Mentors


def mentor_tiles(scope, rows):
    """[{"faculty", "attention", "tiles"}]: each Mentor of a permitted Batch, with a tile for every Section where
    they mentor one. Most Batches needing attention first, then by name. Only permitted Batches count."""
    one_branch = len(scope.selected_branches) == 1
    people = {}
    for r in rows:
        faculty = r.mentor
        if faculty is None:
            continue
        person = people.setdefault(faculty.pk, {"faculty": faculty, "attention": 0, "tiles": {}})
        tile = person["tiles"].setdefault(r.batch.offering_id, SectionTile(r.batch.offering))
        tile.batches += 1
        tile.attention += r.needs_attention
        person["attention"] += r.needs_attention
    for person in people.values():
        person["tiles"] = sorted(person["tiles"].values(), key=lambda t: offering_sort_key(t.offering))
        for tile in person["tiles"]:
            tile.label = _tile_label(tile.offering, one_branch)
    return sorted(
        people.values(), key=lambda p: (-p["attention"], p["faculty"].user.full_name, p["faculty"].employee_id)
    )


def _tile_label(offering, one_branch):
    """ "II CSE X", "IV Prime I"; a one-branch HoD needs no branch: "II · X", "IV · Prime I"."""
    year, section = roman(offering.year.year_number), offering.section.label
    if one_branch:
        return f"{year} · {section}"
    return f"{year} {section}" if offering.branch_id is None else f"{year} {offering.branch.code} {section}"


# ------------------------------------------------------------------ search

SEARCH_LIMIT = 25


def search(scope, text, limit=SEARCH_LIMIT):
    """The HoD's own students (roll number or name), Batches (number or title) and Mentors (name or employee ID)
    in the selected semester, each kind capped at `limit`, with the full count beside it.

    As in the project finder, a short number ("3", "Batch 3") is a Batch number, not part of a roll number.
    """
    from django.db.models import Q

    from apps.academics.models import section_order_case

    found = {"students": [], "batches": [], "mentors": [], "counts": {"students": 0, "batches": 0, "mentors": 0}}
    text = (text or "").strip()[:100]
    if not text or not scope.access_allowed or scope.semester is None:
        return found
    words = text.lower().removeprefix("batch").strip()
    number = int(words) if words.isascii() and words.isdigit() and len(words) <= 3 else None
    batches_qs = (
        scope.batches_queryset()
        .filter(Q(number=number) if number is not None else Q(project__title__icontains=text))
        .select_related("project", "offering__year", "offering__branch", "offering__section")
        .order_by(
            "offering__year__year_number",
            "offering__branch__code",
            section_order_case("offering__section__code"),
            "number",
        )
    )
    queries = {"batches": batches_qs}
    if number is None:
        queries["students"] = (
            scope.members_queryset()
            .filter(
                Q(enrollment__student__roll_number__icontains=text)
                | Q(enrollment__student__user__full_name__icontains=text)
            )
            .select_related("batch__offering__year", "batch__offering__branch", "batch__offering__section")
            .order_by("enrollment__student__roll_number")
        )
        queries["mentors"] = scope.mentors_queryset().filter(
            Q(user__full_name__icontains=text) | Q(employee_id__icontains=text)
        )
    for kind, qs in queries.items():
        found[kind] = list(qs[:limit])
        found["counts"][kind] = len(found[kind]) if len(found[kind]) < limit else qs.count()
    return found
