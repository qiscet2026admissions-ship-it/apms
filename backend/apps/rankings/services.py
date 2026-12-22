"""Review-wise and final rankings, calculated from the semester's ranking settings (BR-221..BR-247, D-05)."""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Prefetch, prefetch_related_objects

from apps.academics.models import Student
from apps.batches.models import Batch, BatchMember
from apps.evaluations.models import Evaluation
from apps.evaluations.services import student_scores
from apps.projects.models import MilestoneProgress, Project
from apps.results.models import ResultRelease
from apps.years.models import RankingConfiguration as RC

from .models import FinalRanking, FrozenScore

HUNDRED = Decimal(100)


def _round(value, places):
    return Decimal(value).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)


@dataclass
class Row:
    rank: int = 0
    score: Decimal = Decimal(0)
    tie: Decimal = Decimal(0)
    student: object = None
    batch: object = None
    review_scores: dict = field(default_factory=dict)  # review number -> score
    review_pct: Decimal = None
    trl_pct: Decimal = None
    milestone_pct: Decimal = None
    trl: int = None
    milestones: str = ""
    challenged: bool = False
    members: int = 0
    frozen: bool = False


def dense_rank(rows, use_tie):
    """1, 1, 2, 3 … on the rounded score, then the tie-break value (BR-237..BR-244)."""
    rows.sort(key=lambda r: (-r.score, -r.tie if use_tie else 0, (r.student or r.batch).pk))
    rank, previous = 0, None
    for r in rows:
        key = (r.score, r.tie if use_tie else 0)
        if key != previous:
            rank += 1
            previous = key
        r.rank = rank
    return rows


def _chosen_score(parts, included, member_id, review_id):
    """One score for a student on a review: the earliest submission that includes them."""
    chosen = None
    for (batch_id, rid), bucket in parts.items():
        if rid != review_id or member_id not in bucket:
            continue
        at = included.get((batch_id, rid, member_id))
        if chosen is None or (at is not None and (chosen[0] is None or at < chosen[0])):
            chosen = (at, batch_id, bucket[member_id])
    return chosen


def _batch_review_averages(member_rows, places):
    """Mean of each review column. A student who was not on that review is left out of it."""
    numbers = sorted({number for row in member_rows for number in row.review_scores})
    averages = {}
    for number in numbers:
        have = [row.review_scores[number] for row in member_rows if number in row.review_scores]
        averages[number] = _round(sum(have, Decimal(0)) / len(have), places)
    return averages


def _parts(evaluation, scores=None):
    """Per member: (score, individual part, group part), all on the evaluator's scale."""
    rubric, scale = evaluation.rubric, evaluation.scale_max
    total_max = rubric.total_max
    kinds = {s.code: (s.kind, s.weight_pct) for s in rubric.sections.all()}
    out = {}
    for s in student_scores(evaluation) if scores is None else scores:
        indiv = group = Decimal(0)
        for code, raw in s.by_section.items():
            kind, weight = kinds[code]
            part = Decimal(raw) * weight * scale / (HUNDRED * total_max) if total_max else Decimal(0)
            if kind == "INDIVIDUAL":
                indiv += part
            else:
                group += part
        out[s.member.pk] = (s.scaled, indiv, group)
    return out


def _milestone_pct(rows, config):
    if not rows:
        return Decimal(0), "—"
    approved = [r for r in rows if r.status == MilestoneProgress.Status.APPROVED]
    label = f"{len(approved)} / {len(rows)}"
    if config.milestone_method == RC.MilestoneMethod.WEIGHTED:
        total = sum((r.definition.ranking_weight for r in rows), Decimal(0))
        done = sum((r.definition.ranking_weight for r in approved), Decimal(0))
        return (done / total * HUNDRED if total else Decimal(0)), label
    return Decimal(len(approved)) / len(rows) * HUNDRED, label


def _trl_pct(trl, config):
    if config.trl_scale == RC.TRLScale.FROM_ONE:
        return Decimal(trl) / 9 * HUNDRED
    return Decimal(trl - 1) / 8 * HUNDRED


@dataclass
class Ranking:
    stage: str
    students: list
    batches: list
    included_students: int
    total_students: int
    included_batches: int
    total_batches: int
    reviews: list
    problems: list
    official: bool = False


def _batches(semester):
    return Batch.objects.filter(offering__semester=semester).select_related(
        "offering__year",
        "offering__branch",
        "offering__section",
        "mentor_assignment__faculty__user",
        "project",
        "leader__user",
    )


def compute(semester, stage="final"):
    """stage: 'final' or a review number. Only released Sections take part (BR-225, BR-226)."""
    from apps.years.services import ranking_problems

    config = getattr(semester, "ranking", None)
    reviews = list(semester.reviews.order_by("number"))
    if stage == "final" and semester.is_closed:
        final = getattr(semester, "final_ranking", None)
        if final is not None:
            return _restore(semester, final.snapshot, reviews)
    all_batches = list(_batches(semester))
    # Counted, not loaded: only the ranked Batches below need their students.
    total_students = BatchMember.objects.filter(batch__offering__semester=semester).count()
    empty = Ranking(stage, [], [], 0, total_students, 0, len(all_batches), reviews, [])
    if not reviews:
        return empty
    if config is None:
        empty.problems = ["Set the ranking weights in Semester Setup."]
        return empty
    released = set(ResultRelease.objects.filter(review__semester=semester).values_list("review_id", "offering_id"))
    by_number = {r.number: r for r in reviews}
    if stage != "final":
        review = by_number.get(int(stage))
        if review is None:
            return empty
        stage_reviews = [review]
    else:
        stage_reviews = reviews
    use = [b for b in all_batches if any((r.pk, b.offering_id) in released for r in stage_reviews)]
    if stage == "final":
        use = [b for b in use if b.project.status != Project.Status.INCOMPLETE]
    prefetches = [Prefetch("members", queryset=BatchMember.objects.select_related("enrollment__student__user"))]
    if stage == "final":
        prefetches.append(
            Prefetch(
                "project__milestones",
                queryset=MilestoneProgress.objects.filter(definition__active=True).select_related("definition"),
                to_attr="ranking_milestones",
            )
        )
    prefetch_related_objects(use, *prefetches)

    # Rubrics, marks and absences load once for every evaluation; each evaluation reuses the Batch
    # loaded above with its students, so scoring does not query per evaluation.
    by_pk = {b.pk: b for b in use}
    evaluations = (
        Evaluation.objects.filter(batch__in=use, review__in=stage_reviews, status="SUBMITTED")
        .select_related("rubric", "review")
        .prefetch_related(
            "rubric__sections__criteria",
            "marks",
            "absences",
            "roster__enrollment__student__user",
            "review__seats__member__enrollment__student__user",
        )
    )
    parts = {}  # (batch, review) -> {member: (score, indiv, group)}
    included = {}  # (batch, review, member) -> earliest submission that actually included them
    people = {}
    for ev in evaluations:
        ev.batch = by_pk[ev.batch_id]
        if (ev.review_id, ev.batch.offering_id) not in released:
            continue
        scored = student_scores(ev)
        key = (ev.batch_id, ev.review_id)
        at = ev.submitted_at
        for row in scored:
            people[row.member.pk] = row.member
            stamp = included.get((*key, row.member.pk))
            if stamp is None or (at is not None and (stamp is None or at < stamp)):
                included[(*key, row.member.pk)] = at
        bucket = parts.setdefault(key, {})
        for member_id, (s, i, g) in _parts(ev, scored).items():
            old = bucket.get(member_id, (Decimal(0), Decimal(0), Decimal(0)))
            bucket[member_id] = (old[0] + s, old[1] + i, old[2] + g)

    frozen = {}
    if stage == "final" and semester.is_closed:  # historical semesters without a semester snapshot
        for f in FrozenScore.objects.filter(project__batch__in=use).select_related("project"):
            frozen.setdefault(f.project.batch_id, {})[f.student_id] = f

    from apps.disputes.models import Challenge

    challenged = set(  # one query instead of one per Batch
        Challenge.objects.filter(project__batch__in=use, status=Challenge.Status.UNRESOLVED).values_list(
            "project_id", flat=True
        )
    )
    students, batches = [], []
    for b in use:
        project = b.project
        open_issue = project.pk in challenged
        mine = [r for r in stage_reviews if (r.pk, b.offering_id) in released]
        member_rows = []
        fixed = frozen.get(b.pk, {}) if project.is_completed else {}
        if stage == "final":
            milestone_pct, milestone_label = _milestone_pct(project.ranking_milestones, config)
        current = list(b.members.all())
        current_ids = {m.pk for m in current}
        if stage == "final":
            # One row, on the batch they belong to now. Review marks can come from an earlier batch.
            roster = current
        else:
            extras = []
            for pk, member in people.items():
                if pk in current_ids:
                    continue
                for review in mine:
                    picked = _chosen_score(parts, included, pk, review.pk)
                    if picked is not None and picked[1] == b.pk:
                        extras.append(member)
                        break
            roster = current + extras
        roster.sort(key=lambda m: m.enrollment.student.roll_number)
        for m in roster:
            f = fixed.get(m.enrollment.student_id)
            if f is not None:
                row = Row(
                    student=m.enrollment.student,
                    batch=b,
                    score=f.final_score,
                    tie=f.tie_individual,
                    review_pct=f.review_pct,
                    trl_pct=f.trl_pct,
                    milestone_pct=f.milestone_pct,
                    trl=f.trl,
                    milestones=f.milestones,
                    review_scores={int(k): Decimal(v) for k, v in f.review_scores.items()},
                )
                row.group, row.frozen = f.tie_group, True
                member_rows.append(row)
                continue
            row = Row(student=m.enrollment.student, batch=b, challenged=open_issue)
            got = indiv = group = Decimal(0)
            available = Decimal(0)
            weighted = weight_sum = Decimal(0)
            counted = False
            for r in mine:
                chosen = _chosen_score(parts, included, m.pk, r.pk)
                bucket = parts.get((b.pk, r.pk))
                if chosen is None:
                    if bucket is None:
                        s, i, g = Decimal(0), Decimal(0), Decimal(0)
                    else:
                        continue  # this review was submitted without this student
                elif stage != "final" and chosen[1] != b.pk:
                    continue  # that review's score is kept on the batch that recorded it
                else:
                    s, i, g = chosen[2]
                counted = True
                row.review_scores[r.number] = _round(s, config.review_decimals)
                got, indiv, group, available = got + s, indiv + i, group + g, available + r.total_marks
                if r.total_marks:
                    weighted += s / r.total_marks * (r.ranking_weight or 0)
                    weight_sum += r.ranking_weight or 0
            if stage != "final" and not counted:
                continue
            if stage != "final":
                row.score, row.tie = _round(got, config.review_decimals), _round(indiv, 4)
            else:
                if config.review_combination_method == RC.ReviewMethod.WEIGHTED:
                    row.review_pct = weighted / weight_sum * HUNDRED if weight_sum else Decimal(0)
                else:
                    row.review_pct = got / available * HUNDRED if available else Decimal(0)
                row.trl = project.current_trl
                row.milestones = milestone_label
                row.trl_pct = Decimal(0) if open_issue else _trl_pct(project.current_trl, config)
                row.milestone_pct = Decimal(0) if open_issue else milestone_pct  # BR-208
                final = (
                    row.review_pct * config.review_weight
                    + row.trl_pct * config.trl_weight
                    + row.milestone_pct * config.milestone_weight
                ) / HUNDRED
                row.score, row.tie = _round(final, config.final_decimals), _round(indiv, 4)
            row.group = _round(group, 4)  # 4 places, as FrozenScore stores them, so equal parts tie
            member_rows.append(row)
        students.extend(member_rows)
        if member_rows:
            places = config.review_decimals if stage != "final" else config.final_decimals
            avg = sum((r.score for r in member_rows), Decimal(0)) / len(member_rows)  # BR-240, BR-241
            batch_row = Row(
                batch=b,
                score=_round(avg, places),
                members=len(member_rows),
                challenged=open_issue,
                tie=_round(sum((r.group for r in member_rows), Decimal(0)) / len(member_rows), 4),
            )
            batch_row.trl, batch_row.milestones = member_rows[0].trl, member_rows[0].milestones
            batch_row.review_scores = _batch_review_averages(member_rows, config.review_decimals)
            batches.append(batch_row)

    dense_rank(students, config.student_tiebreak != RC.StudentTieBreak.NONE)
    dense_rank(batches, config.batch_tiebreak != RC.BatchTieBreak.NONE)
    return Ranking(
        stage,
        students,
        batches,
        len(students),
        total_students,
        len(batches),
        len(all_batches),
        reviews,
        ranking_problems(semester),
    )


def formula_text(semester):
    """Readable formula for the Head and Admin only (BR-245)."""
    c = semester.ranking
    reviews = (
        "marks out of the total available"
        if c.review_combination_method == RC.ReviewMethod.SUM
        else "weighted per review"
    )
    trl = "(TRL − 1) ÷ 8" if c.trl_scale == RC.TRLScale.FROM_ZERO else "TRL ÷ 9"
    ms = "approved ÷ total" if c.milestone_method == RC.MilestoneMethod.EQUAL else "weighted approved ÷ total weight"
    return (
        f"Final = Review % × {c.review_weight}% + TRL % × {c.trl_weight}% + Milestone % × {c.milestone_weight}% · "
        f"Review %: {reviews} · TRL %: {trl} · Milestone %: {ms} · "
        f"shown to {c.final_decimals} decimal{'s' if c.final_decimals != 1 else ''}."
    )


# ------------------------------------------------------------------ freeze


def _snapshot_row(row):
    return {
        "batch": row.batch.pk,
        "student": row.student.pk if row.student else None,
        "rank": row.rank,
        "score": str(row.score),
        "tie": str(row.tie),
        "review_scores": {str(k): str(v) for k, v in row.review_scores.items()},
        "trl": row.trl,
        "milestones": row.milestones,
        "members": row.members,
        "review_pct": str(row.review_pct) if row.review_pct is not None else None,
        "trl_pct": str(row.trl_pct) if row.trl_pct is not None else None,
        "milestone_pct": str(row.milestone_pct) if row.milestone_pct is not None else None,
    }


def publish(semester):
    """Save both sets of ranks and scores as they stand at semester closure."""
    ranking = compute(semester)
    FinalRanking.objects.create(
        semester=semester,
        snapshot={
            "students": [_snapshot_row(row) for row in ranking.students],
            "batches": [_snapshot_row(row) for row in ranking.batches],
            "total_students": ranking.total_students,
            "total_batches": ranking.total_batches,
        },
    )
    return ranking


def _restore(semester, snapshot, reviews):
    batches = _batches(semester).in_bulk(row["batch"] for row in snapshot["batches"])
    students = Student.objects.select_related("user").in_bulk(row["student"] for row in snapshot["students"])

    def row_from(data):
        row = dict(data)
        row["batch"] = batches[row["batch"]]
        row["student"] = students.get(row["student"])
        row["review_scores"] = {int(k): Decimal(v) for k, v in row["review_scores"].items()}
        for field_name in ("score", "tie", "review_pct", "trl_pct", "milestone_pct"):
            if row[field_name] is not None:
                row[field_name] = Decimal(row[field_name])
        return Row(**row, frozen=True)

    student_rows = [row_from(row) for row in snapshot["students"]]
    batch_rows = [row_from(row) for row in snapshot["batches"]]
    return Ranking(
        "final",
        student_rows,
        batch_rows,
        len(student_rows),
        snapshot["total_students"],
        len(batch_rows),
        snapshot["total_batches"],
        reviews,
        [],
        official=True,
    )
