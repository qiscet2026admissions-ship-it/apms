"""Results: every Section of an HoD's scope inside each figure, or every branch for the Principal, with no clicks.

An HoD's six cards cover the same permitted Batches and Sections as their tiles (hod.batches, hod.section_groups).
A banded card's pie counts the Sections in each fixed band and prints each count on its slice; under it, every
Section's own figure takes its slice's colour. The Principal's figures cover every branch: the whole college's, then
the one each branch's HoD sees, in the colours of the same bands. A running semester shows its figures so far. Queries
are fixed in number: nothing here queries per branch, per Section or per Batch.

Marks are released marks only, as on the HoD project page: a review counts for a Section once its results are
released there, and only submitted evaluations are read. Students are the scope's own (the branch intersection), so
a Prime Section counts only this HoD's students in marks and achievements. A Prime Batch shared by branches counts in
each of them, and once in the college's figure.
"""

import datetime
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, Prefetch, Q
from django.utils import timezone

from apps.academics.models import Branch, Student, roman
from apps.achievements.models import Achievement
from apps.batches.models import Batch, BatchMember
from apps.evaluations.models import Evaluation
from apps.evaluations.services import student_scores
from apps.projects.models import MilestoneDefinition, MilestoneProgress, Project
from apps.results.models import ResultRelease
from apps.reviews.models import Review

from . import viz

GOOD, MID, LOW, NONE = "good", "mid", "low", "none"
NONE_YET = "None yet"
TYPE_NOT_SET = "Type not set"
OPENED = (Review.Status.EVALUATION_OPEN, Review.Status.EVALUATION_CLOSED, Review.Status.COMPLETED)

# key, title, band names (best first), the lowest value of each band but the last, the unit after a value
MEASURES = (
    ("projects", "Projects completed", ("All completed", "Some not completed"), (100,), "%"),
    ("milestones", "Milestones completed", ("90% or more", "75–89%", "Below 75%"), (90, 75), "%"),
    ("marks", "Average marks", ("70 or more", "60–69", "Below 60"), (70, 60), ""),
    ("trl", "Target TRL reached", ("All projects", "Half or more", "Under half"), (100, 50), "%"),
    ("achievements", "Achievements", ("5 or more", "1–4", "None"), (5, 1), ""),
)
# The Principal's first three, which show who has started. Every other figure follows from them.
STARTED = (
    ("signed_in", "Students signed in"),
    ("titled", "Projects with a title"),
    ("first_milestone", "First milestone completed"),
)
STARTED_LIMITS = (90, 50)


def share(part, whole):
    """Whole-number percentage, half-up, that never reads 100 short of all nor 0 once there is any."""
    value = viz.percent(part, whole)
    if value == 100 and part < whole:
        return 99
    if value == 0 and part > 0:
        return 1
    return value


@dataclass
class Value:
    """One Section's figure in a card: its numeral, the figure ("–" with nothing to count), tone and hover text."""

    numeral: str
    text: str
    tone: str
    title: str


@dataclass
class Line:
    """The Sections of one Year and branch, as on the tiles."""

    label: str
    values: list


@dataclass
class Card:
    key: str
    title: str
    figure: str = ""
    legend: list = field(default_factory=list)  # [(label, tone)]
    slices: list = field(default_factory=list)  # [viz.PieSlice]
    lines: list = field(default_factory=list)  # [Line]
    aria: str = ""

    @property
    def empty(self):
        return not self.slices


@dataclass
class Cell:
    """One branch's own figure, "–" while it has none, in the colour of its band."""

    branch: Branch
    text: str
    tone: str


@dataclass
class Figure:
    """One of the Principal's figures: the whole college's, then each branch's."""

    key: str
    title: str
    figure: str = ""  # empty while no branch has one
    tone: str = ""  # the band the college's own falls in; empty for a plain count, or while it is too early to judge
    cells: list = field(default_factory=list)  # [Cell], the same branches in every figure; none while it is empty


@dataclass
class _Context:
    scope: object
    groups: dict  # permitted Batch id -> ids of the Sections (always one) or branches it counts in
    projects: list  # {"batch_id", "title", "status", "current_trl", "project_type"}
    now: datetime.datetime
    by_branch: bool = False
    _students: dict | None = None

    @property
    def batch_ids(self):
        return list(self.groups)

    def group_of(self, batch_id, branch_id):
        """Where a student of this branch counts through this Batch: its Section, or their branch if it counts there."""
        groups = self.groups[batch_id]
        if self.by_branch:
            return branch_id if branch_id in groups else None
        return groups[0]

    def students(self):
        """{student id: the Section or branch they count in} for the scope's permitted students, loaded once."""
        if self._students is None:
            rows = self.scope.members_queryset().values_list(
                "enrollment__student_id", "batch_id", "enrollment__student__branch_id"
            )
            self._students = {student: self.group_of(batch, branch) for student, batch, branch in rows}
        return self._students


def _context(scope, groups, now, by_branch=False):
    fields = ("batch_id", "title", "status", "current_trl", "project_type")
    projects = list(Project.objects.filter(batch_id__in=groups).values(*fields))
    return _Context(scope, groups, projects, now or timezone.now(), by_branch)


def cards(scope, rows, groups, now=None):
    """The six cards for the HoD home, in their agreed order; none at all without a permitted Batch."""
    if not rows:
        return []
    ctx = _context(scope, {r.batch.pk: (r.batch.offering_id,) for r in rows}, now)
    lines = _lines(groups)
    measures = (_completed, _milestones, _marks, _trl, _achievements)
    out = [_banded(spec, *measure(ctx), lines) for spec, measure in zip(MEASURES, measures, strict=True)]
    out.append(_types(ctx))
    return out


def by_branch(scope, rows, now=None):
    """The Principal's figures over the scope's branches, in their agreed order, and the projects by type. A branch
    without any figure is left out."""
    ctx = _context(scope, {r.batch.pk: tuple(b.pk for b in r.participation.branches) for r in rows}, now, True)
    specs = [(key, title, STARTED_LIMITS, "%") for key, title in STARTED]
    specs += [(key, title, limits, unit) for key, title, _, limits, unit in MEASURES]
    measures = (_signed_in, _titled, _first_milestone, _completed, _milestones, _marks, _trl, _achievements)
    found = [measure(ctx) for measure in measures]
    branches = [b for b in scope.selected_branches if any(b.pk in values for values, _ in found)]
    deadline = scope.semester.final_submission_deadline
    running = not scope.is_historical_semester and (deadline is None or ctx.now < deadline)
    figures = [
        _across(spec, *measured, branches, early=running and spec[0] == "projects")
        for spec, measured in zip(specs, found, strict=True)
    ]
    types = sorted(((label, n) for label, n, _ in _type_counts(ctx)), key=lambda t: (t[0] == TYPE_NOT_SET, -t[1]))
    return figures, types


def _across(spec, values, college, branches, early=False):
    """`early`: before the final submission is due, an unfinished project is no alarm."""
    key, title, limits, unit = spec
    found, tones = Figure(key, title), (GOOD, NONE) if early else _tones(limits)
    a_count = key == "achievements"
    if not values or ((a_count or early) and not college):
        return found
    found.figure = f"{college}{unit}"
    tone = tones[_band(limits, college)]
    if tone != NONE and not a_count:  # the bands of a count are for one branch, not for the whole college
        found.tone = tone
    for b in branches:
        value = values.get(b.pk)
        text, tone = ("–", NONE) if value is None else (f"{value}{unit}", tones[_band(limits, value)])
        found.cells.append(Cell(b, text, tone))
    return found


def _tones(limits):
    return (GOOD, MID, LOW) if len(limits) == 2 else (GOOD, LOW)


def _band(limits, value):
    """The band a figure falls in, counted from the best."""
    return next((i for i, limit in enumerate(limits) if value >= limit), len(limits))


def _lines(groups):
    """[(label, [(Section id, numeral, full name)])]: "IV CSE", "IV Prime", in the tiles' order."""
    out = []
    for group in groups:
        for line in group["lines"]:
            o = line["tiles"][0].offering
            branch = o.branch.code if o.branch_id else "Prime"
            names = [(tile.offering.pk, tile.numeral, str(tile.offering)) for tile in line["tiles"]]
            out.append((f"{roman(group['year'].year_number)} {branch}", names))
    return out


def _banded(spec, values, figure, lines):
    """A card whose pie counts the Sections per band; a Section without a figure is grey, and counted as such."""
    key, title, labels, limits, unit = spec
    tones = _tones(limits)
    counts, missing, out = [0] * len(labels), 0, []
    for label, names in lines:
        row = []
        for pk, short, name in names:
            value = values.get(pk)
            if value is None:
                missing += 1
                row.append(Value(short, "–", NONE, f"{name}: none yet"))
                continue
            band = _band(limits, value)
            counts[band] += 1
            row.append(Value(short, str(value), tones[band], f"{name}: {value}{unit}"))
        out.append(Line(label, row))
    card = Card(key, title)
    if not any(counts):
        return card  # nothing to count anywhere yet
    parts = list(zip(labels, counts, tones, strict=True))
    if missing:
        parts.append((NONE_YET, missing, NONE))
    card.figure, card.lines = f"{figure}{unit}", out
    card.legend = [(label, tone) for label, _, tone in parts]
    card.slices = viz.pie(parts)
    card.aria = f"{title} by Section: " + ", ".join(f"{label} {n}" for label, n, _ in parts) + "."
    return card


# --------------------------------------------- measures: ({Section or branch id: figure}, the figure of all together)


def _share_of_projects(ctx, done, each=1):
    """The share of the projects that are `done`, or of the `each` things every project has to do."""
    if not ctx.projects:
        return {}, None
    found, total = Counter(), Counter()
    for project in ctx.projects:
        for group in ctx.groups[project["batch_id"]]:
            found[group] += done(project)
            total[group] += each
    values = {group: share(found[group], n) for group, n in total.items()}
    return values, share(sum(done(p) for p in ctx.projects), len(ctx.projects) * each)


def _signed_in(ctx):
    """Active students of every Year, in a Batch or not, as the Students list counts them."""
    counts = {
        branch: (n, total)
        for branch, total, n in Student.objects.filter(
            status=Student.Status.ACTIVE, branch__in=ctx.scope.selected_branch_ids
        )
        .order_by()
        .values_list("branch")
        .annotate(total=Count("pk"), n=Count("pk", filter=Q(user__last_login__isnull=False)))
    }
    everyone = share(sum(n for n, _ in counts.values()), sum(total for _, total in counts.values()))
    return {branch: share(n, total) for branch, (n, total) in counts.items()}, everyone


def _titled(ctx):
    return _share_of_projects(ctx, lambda p: bool(p["title"]))


def _completed(ctx):
    return _share_of_projects(ctx, lambda p: p["status"] == Project.Status.COMPLETED)


def _approved(ctx, **which):
    """{Batch id: its approved milestones}; progress rows are made lazily, so a project may have none."""
    return dict(
        MilestoneProgress.objects.filter(
            project__batch_id__in=ctx.batch_ids, status=MilestoneProgress.Status.APPROVED, **which
        )
        .order_by()
        .values_list("project__batch_id")
        .annotate(n=Count("pk"))
    )


def _first_milestone(ctx):
    milestones = MilestoneDefinition.objects.filter(semester=ctx.scope.semester, active=True)
    first = milestones.order_by("sequence_no").first()
    if first is None:
        return {}, None
    approved = _approved(ctx, definition=first)
    return _share_of_projects(ctx, lambda p: p["batch_id"] in approved)


def _milestones(ctx):
    """Approved milestones over every milestone each project has."""
    milestones = MilestoneDefinition.objects.filter(semester=ctx.scope.semester, active=True).count()
    if not milestones:
        return {}, None
    approved = _approved(ctx, definition__active=True)
    return _share_of_projects(ctx, lambda p: approved.get(p["batch_id"], 0), each=milestones)


def _whole(value):
    return int(Decimal(value).quantize(Decimal(1), ROUND_HALF_UP))


def _marks(ctx):
    """Each student's released marks as a share of their maximum; a Section's or branch's figure is its students' mean.

    Loaded as rankings load them: every evaluation with its rubric, marks, absences and roster, each reusing
    its Batch's prefetched students, so scoring does not query per evaluation.
    """
    released = set(
        ResultRelease.objects.filter(review__semester=ctx.scope.semester).values_list("review_id", "offering_id")
    )
    batches = {
        b.pk: b
        for b in Batch.objects.filter(
            pk__in=ctx.batch_ids, offering_id__in={section for _, section in released}
        ).prefetch_related(
            Prefetch("members", queryset=BatchMember.objects.select_related("enrollment__student__user"))
        )
    }
    if not batches:
        return {}, None
    evaluations = (
        Evaluation.objects.filter(
            batch_id__in=batches, review_id__in={r for r, _ in released}, status=Evaluation.Status.SUBMITTED
        )
        .select_related("rubric", "review")
        .prefetch_related(
            "rubric__sections__criteria",
            "marks",
            "absences",
            "roster__enrollment__student__user",
            "review__seats__member__enrollment__student__user",
        )
    )
    permitted = ctx.students()
    # (Section or branch, Section marked in, student) -> [scored, out of]; None stands for all of them together
    sums = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for ev in evaluations:
        ev.batch = batches[ev.batch_id]
        if (ev.review_id, ev.batch.offering_id) not in released:
            continue
        for score in student_scores(ev):
            student = score.member.enrollment.student
            if student.pk not in permitted:
                continue
            groups = {None, ctx.group_of(ev.batch_id, student.branch_id)}
            if ctx.by_branch:  # their HoD sees them only while they are in a Batch of the branch
                groups &= {None, permitted[student.pk]}
            for group in groups:
                pair = sums[(group, ev.batch.offering_id, student.pk)]
                pair[0] += score.scaled
                pair[1] += ev.scale_max
    shares = defaultdict(list)
    for (group, _, _), (scored, out_of) in sums.items():
        if out_of:
            shares[group].append(scored * 100 / out_of)
    means = {group: _whole(sum(s) / len(s)) for group, s in shares.items()}
    everyone = means.pop(None, None)
    return means, everyone


def _trl(ctx):
    """Projects at or past the expected TRL of the latest review, among those whose evaluation has opened."""
    target = (
        ctx.scope.semester.reviews.filter(expected_trl__isnull=False, status__in=OPENED)
        .order_by("-number")
        .values_list("expected_trl", flat=True)
        .first()
    )
    if target is None:
        return {}, None
    return _share_of_projects(ctx, lambda p: p["current_trl"] >= target)


def _achievements(ctx):
    """Verified achievements: through the projects, and the students' personal ones dated in the semester.

    Achievements belong to an academic year, so a personal one counts in the semester it falls in: from the
    semester's start to its completion, or today. A Section or branch with Batches and none has 0, not a blank.
    """
    verified = Achievement.objects.filter(status=Achievement.Status.VERIFIED)
    found = defaultdict(set)
    for pk, batch_id in verified.filter(project__batch_id__in=ctx.batch_ids).values_list("pk", "project__batch_id"):
        for group in (None, *ctx.groups[batch_id]):
            found[group].add(pk)
    semester = ctx.scope.semester
    if semester.activated_at is not None:
        students = ctx.students()
        dates = (timezone.localdate(semester.activated_at), timezone.localdate(semester.completed_at or ctx.now))
        for pk, student in Achievement.students.through.objects.filter(
            achievement__status=Achievement.Status.VERIFIED,
            achievement__scope=Achievement.Scope.PERSONAL,
            achievement__achieved_on__range=dates,
            student_id__in=students,
        ).values_list("achievement_id", "student_id"):
            for group in {None, students[student]}:
                found[group].add(pk)
    values = {group: len(found[group]) for groups in ctx.groups.values() for group in groups}
    return values, len(found[None])


def _type_counts(ctx):
    """[(type, its projects, tone)] in the types' own order; colour follows the type."""
    counts = Counter(p["project_type"] or "" for p in ctx.projects)
    parts = [
        (label, counts[value], f"t{n}")
        for n, (value, label) in enumerate(Project.ProjectType.choices, 1)
        if counts[value]
    ]
    if counts[""]:
        parts.append((TYPE_NOT_SET, counts[""], NONE))
    return parts


def _types(ctx):
    """One pie of the department's projects by type."""
    card = Card("types", "Project types")
    parts = _type_counts(ctx)
    if not parts:
        return card
    card.figure = str(len(ctx.projects))
    card.legend = [(label, tone) for label, _, tone in parts]
    card.slices = viz.pie(parts)
    card.aria = "Project types: " + ", ".join(f"{label} {n}" for label, n, _ in parts) + "."
    return card
