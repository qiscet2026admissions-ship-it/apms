"""Review-wise and final rankings, calculated from the semester's ranking settings (BR-221..BR-247, D-05)."""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Prefetch, prefetch_related_objects

from apps.batches.models import Batch, BatchMember
from apps.evaluations.models import Evaluation
from apps.evaluations.services import student_scores
from apps.projects.models import MilestoneProgress
from apps.results.models import ResultRelease
from apps.years.models import RankingConfiguration as RC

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


def _parts(evaluation):
    """Per member: (score, individual part, group part), all on the evaluator's scale."""
    rubric, scale = evaluation.rubric, evaluation.scale_max
    total_max = rubric.total_max
    kinds = {s.code: (s.kind, s.weight_pct) for s in rubric.sections.all()}
    out = {}
    for s in student_scores(evaluation):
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


def _milestone_pct(project, config):
    rows = list(project.milestones.select_related("definition").filter(definition__active=True))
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


def compute(semester, stage="final"):
    """stage: 'final' or a review number. Only released Sections take part (BR-225, BR-226)."""
    from apps.years.services import ranking_problems

    config = getattr(semester, "ranking", None)
    reviews = list(semester.reviews.order_by("number"))
    all_batches = list(
        Batch.objects.filter(offering__semester=semester).select_related(
            "offering__year",
            "offering__branch",
            "offering__section",
            "mentor_assignment__faculty__user",
            "project",
            "leader__user",
        )
    )
    # Counted, not loaded: only the ranked Batches below need their students.
    total_students = BatchMember.objects.filter(batch__offering__semester=semester).count()
    empty = Ranking(stage, [], [], 0, total_students, 0, len(all_batches), reviews, [])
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
    prefetch_related_objects(
        use, Prefetch("members", queryset=BatchMember.objects.select_related("enrollment__student__user"))
    )

    # Rubrics, marks and absences load once for every evaluation; each evaluation reuses the Batch
    # loaded above with its students, so scoring does not query per evaluation.
    by_pk = {b.pk: b for b in use}
    evaluations = (
        Evaluation.objects.filter(batch__in=use, review__in=stage_reviews, status="SUBMITTED")
        .select_related("rubric", "review")
        .prefetch_related("rubric__sections__criteria", "marks", "absences")
    )
    parts = {}  # (batch, review) -> {member: (score, indiv, group)}
    for ev in evaluations:
        ev.batch = by_pk[ev.batch_id]
        if (ev.review_id, ev.batch.offering_id) not in released:
            continue
        bucket = parts.setdefault((ev.batch_id, ev.review_id), {})
        for member_id, (s, i, g) in _parts(ev).items():
            old = bucket.get(member_id, (Decimal(0), Decimal(0), Decimal(0)))
            bucket[member_id] = (old[0] + s, old[1] + i, old[2] + g)

    from .models import FrozenScore

    frozen = {}
    if stage == "final":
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
        for m in b.members.all():
            f = fixed.get(m.enrollment.student_id)
            if f is not None:  # completed project: values fixed at final approval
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
            for r in mine:
                s, i, g = parts.get((b.pk, r.pk), {}).get(m.pk, (Decimal(0), Decimal(0), Decimal(0)))
                row.review_scores[r.number] = _round(s, config.review_decimals)
                got, indiv, group, available = got + s, indiv + i, group + g, available + r.total_marks
                if r.total_marks:
                    weighted += s / r.total_marks * (r.ranking_weight or 0)
                    weight_sum += r.ranking_weight or 0
            if stage != "final":
                row.score, row.tie = _round(got, config.review_decimals), _round(indiv, 4)
            else:
                if config.review_combination_method == RC.ReviewMethod.WEIGHTED:
                    row.review_pct = weighted / weight_sum * HUNDRED if weight_sum else Decimal(0)
                else:
                    row.review_pct = got / available * HUNDRED if available else Decimal(0)
                row.trl = project.current_trl
                ms_pct, row.milestones = _milestone_pct(project, config)
                row.trl_pct = Decimal(0) if open_issue else _trl_pct(project.current_trl, config)
                row.milestone_pct = Decimal(0) if open_issue else ms_pct  # BR-208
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
            for number in member_rows[0].review_scores:
                batch_row.review_scores[number] = _round(
                    sum((r.review_scores[number] for r in member_rows), Decimal(0)) / len(member_rows),
                    config.review_decimals,
                )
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


def freeze(project):
    """Store each member's final values; later rankings use them unchanged (BR-259, Architecture §26)."""
    from .models import FrozenScore

    ranking = compute(project.semester)
    rows = [r for r in ranking.students if r.batch.pk == project.batch_id]
    FrozenScore.objects.filter(project=project).delete()
    FrozenScore.objects.bulk_create(
        FrozenScore(
            project=project,
            student=r.student,
            final_score=r.score,
            tie_individual=r.tie,
            tie_group=r.group,
            review_pct=r.review_pct,
            trl_pct=r.trl_pct,
            milestone_pct=r.milestone_pct,
            trl=r.trl,
            milestones=r.milestones,
            review_scores={str(k): str(v) for k, v in r.review_scores.items()},
        )
        for r in rows
    )
    return len(rows)
