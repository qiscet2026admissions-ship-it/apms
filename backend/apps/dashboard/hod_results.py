"""The HoD home's result cards: every Section of the scope inside each figure, with no clicks.

Six cards over the same permitted Batches and Sections as the tiles (hod.batches, hod.section_groups). A banded
card's pie counts the Sections in each fixed band and prints each count on its slice; under it, every Section's
own figure takes its slice's colour. A running semester shows its figures so far. Queries are fixed in number:
nothing here queries per Section or per Batch.

Marks are released marks only, as on the HoD project page: a review counts for a Section once its results are
released there, and only submitted evaluations are read. Students are the scope's own (the branch intersection), so
a Prime Section counts only this HoD's students in marks and achievements.
"""

import datetime
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, Prefetch
from django.utils import timezone

from apps.academics.models import roman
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
class _Context:
    scope: object
    sections: dict  # permitted Batch id -> its Section (offering) id
    projects: list  # {"batch__offering_id", "status", "current_trl", "project_type"}
    now: datetime.datetime
    _students: dict | None = None

    @property
    def batch_ids(self):
        return list(self.sections)

    def students(self):
        """{student id: Section id} for the scope's permitted students, loaded once."""
        if self._students is None:
            self._students = dict(
                self.scope.members_queryset().values_list("enrollment__student_id", "batch__offering_id")
            )
        return self._students

    def by_section(self):
        out = defaultdict(list)
        for p in self.projects:
            out[p["batch__offering_id"]].append(p)
        return out


def cards(scope, rows, groups, now=None):
    """The six cards for the HoD home, in their agreed order; none at all without a permitted Batch."""
    if not rows:
        return []
    sections = {r.batch.pk: r.batch.offering_id for r in rows}
    projects = list(
        Project.objects.filter(batch_id__in=sections).values(
            "batch__offering_id", "status", "current_trl", "project_type"
        )
    )
    ctx = _Context(scope, sections, projects, now or timezone.now())
    lines = _lines(groups)
    measures = (_completed, _milestones, _marks, _trl, _achievements)
    out = [_banded(*spec, *measure(ctx), lines) for spec, measure in zip(MEASURES, measures, strict=True)]
    out.append(_types(ctx))
    return out


def _lines(groups):
    """[(label, tiles)]: "IV CSE", "IV Prime", in the tiles' order."""
    out = []
    for group in groups:
        for line in group["lines"]:
            o = line["tiles"][0].offering
            branch = o.branch.code if o.branch_id else "Prime"
            out.append((f"{roman(group['year'].year_number)} {branch}", line["tiles"]))
    return out


def _banded(key, title, labels, limits, unit, values, figure, lines):
    """A card whose pie counts the Sections per band; a Section without a figure is grey, and counted as such."""
    tones = (GOOD, MID, LOW) if len(labels) == 3 else (GOOD, LOW)
    counts, missing, out = [0] * len(labels), 0, []
    for label, tiles in lines:
        row = []
        for tile in tiles:
            value = values.get(tile.offering.pk)
            if value is None:
                missing += 1
                row.append(Value(tile.numeral, "–", NONE, f"{tile.offering}: none yet"))
                continue
            band = next((i for i, limit in enumerate(limits) if value >= limit), len(limits))
            counts[band] += 1
            row.append(Value(tile.numeral, str(value), tones[band], f"{tile.offering}: {value}{unit}"))
        out.append(Line(label, row))
    card = Card(key, title)
    if not any(counts):
        return card  # nothing to count anywhere yet
    parts = list(zip(labels, counts, tones, strict=True))
    if missing:
        parts.append((NONE_YET, missing, NONE))
    card.figure, card.lines = figure, out
    card.legend = [(label, tone) for label, _, tone in parts]
    card.slices = viz.pie(parts)
    card.aria = f"{title} by Section: " + ", ".join(f"{label} {n}" for label, n, _ in parts) + "."
    return card


# ------------------------------------------------------------------ measures: ({offering id: figure}, department)


def _completed(ctx):
    done = {o: sum(p["status"] == Project.Status.COMPLETED for p in ps) for o, ps in ctx.by_section().items()}
    values = {o: share(done[o], len(ps)) for o, ps in ctx.by_section().items()}
    return values, f"{share(sum(done.values()), len(ctx.projects))}%"


def _milestones(ctx):
    """Approved milestones over every milestone each project has; progress rows are made lazily, so not counted."""
    milestones = MilestoneDefinition.objects.filter(semester=ctx.scope.semester, active=True).count()
    if not milestones or not ctx.projects:
        return {}, ""
    approved = {
        row["project__batch__offering_id"]: row["n"]
        for row in MilestoneProgress.objects.filter(
            project__batch_id__in=ctx.batch_ids,
            status=MilestoneProgress.Status.APPROVED,
            definition__active=True,
        )
        .values("project__batch__offering_id")
        .annotate(n=Count("pk"))
    }
    values = {o: share(approved.get(o, 0), len(ps) * milestones) for o, ps in ctx.by_section().items()}
    return values, f"{share(sum(approved.values()), len(ctx.projects) * milestones)}%"


def _whole(value):
    return int(Decimal(value).quantize(Decimal(1), ROUND_HALF_UP))


def _marks(ctx):
    """Each student's released marks as a share of their maximum; a Section's figure is its students' mean.

    Loaded as rankings load them: every evaluation with its rubric, marks, absences and roster, each reusing
    its Batch's prefetched students, so scoring does not query per evaluation.
    """
    released = set(
        ResultRelease.objects.filter(review__semester=ctx.scope.semester).values_list("review_id", "offering_id")
    )
    out_sections = {o for _, o in released}
    batch_ids = [b for b, o in ctx.sections.items() if o in out_sections]
    if not batch_ids:
        return {}, ""
    batches = {
        b.pk: b
        for b in Batch.objects.filter(pk__in=batch_ids).prefetch_related(
            Prefetch("members", queryset=BatchMember.objects.select_related("enrollment__student__user"))
        )
    }
    evaluations = (
        Evaluation.objects.filter(
            batch_id__in=batch_ids, review_id__in={r for r, _ in released}, status=Evaluation.Status.SUBMITTED
        )
        .select_related("rubric", "review")
        .prefetch_related("rubric__sections__criteria", "marks", "absences", "roster__enrollment__student__user")
    )
    permitted = ctx.students()
    sums = defaultdict(lambda: [Decimal(0), Decimal(0)])  # (Section, student) -> [scored, out of]
    for ev in evaluations:
        ev.batch = batches[ev.batch_id]
        if (ev.review_id, ev.batch.offering_id) not in released:
            continue
        for score in student_scores(ev):
            if score.member.enrollment.student_id not in permitted:
                continue
            pair = sums[(ev.batch.offering_id, score.member.enrollment.student_id)]
            pair[0] += score.scaled
            pair[1] += ev.scale_max
    shares = defaultdict(list)
    for (section, _), (scored, out_of) in sums.items():
        if out_of:
            shares[section].append(scored * 100 / out_of)
    everyone = [s for section in shares.values() for s in section]
    if not everyone:
        return {}, ""
    return {o: _whole(sum(s) / len(s)) for o, s in shares.items()}, str(_whole(sum(everyone) / len(everyone)))


def _trl(ctx):
    """Projects at or past the expected TRL of the latest review, among those whose evaluation has opened."""
    target = (
        ctx.scope.semester.reviews.filter(expected_trl__isnull=False, status__in=OPENED)
        .order_by("-number")
        .values_list("expected_trl", flat=True)
        .first()
    )
    if target is None or not ctx.projects:
        return {}, ""
    reached = {o: sum(p["current_trl"] >= target for p in ps) for o, ps in ctx.by_section().items()}
    values = {o: share(reached[o], len(ps)) for o, ps in ctx.by_section().items()}
    return values, f"{share(sum(reached.values()), len(ctx.projects))}%"


def _achievements(ctx):
    """Verified achievements: through the Section's projects, and its students' personal ones dated in the semester.

    Achievements belong to an academic year, so a personal one counts in the semester it falls in: from the
    semester's start to its completion, or today. A Section with Batches and none has 0, not a blank.
    """
    verified = Achievement.objects.filter(status=Achievement.Status.VERIFIED)
    found = defaultdict(set)
    for pk, batch_id in verified.filter(project__batch_id__in=ctx.batch_ids).values_list("pk", "project__batch_id"):
        found[ctx.sections[batch_id]].add(pk)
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
            found[students[student]].add(pk)
    values = {o: len(found[o]) for o in set(ctx.sections.values())}
    return values, str(len(set().union(*found.values())))


def _types(ctx):
    """One pie of the department's projects by type, in the types' own order; colour follows the type."""
    card = Card("types", "Project types")
    if not ctx.projects:
        return card
    counts = Counter(p["project_type"] or "" for p in ctx.projects)
    parts = [
        (label, counts[value], f"t{n}")
        for n, (value, label) in enumerate(Project.ProjectType.choices, 1)
        if counts[value]
    ]
    if counts[""]:
        parts.append((TYPE_NOT_SET, counts[""], NONE))
    card.figure = str(len(ctx.projects))
    card.legend = [(label, tone) for label, _, tone in parts]
    card.slices = viz.pie(parts)
    card.aria = "Project types: " + ", ".join(f"{label} {n}" for label, n, _ in parts) + "."
    return card
