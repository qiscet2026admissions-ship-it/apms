"""Review configuration and scoring (UC-09, BR-121..BR-164)."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.core.permissions import ActionNotAllowed, require
from apps.years.services import end_of_day, lock_semester

from .models import Review, ReviewDocument, Rubric, RubricCriterion, RubricSection
from .presets import PRESETS

EV = Rubric.Evaluator
TWO_PLACES = Decimal("0.01")


# ------------------------------------------------------------------ scoring


@dataclass
class Score:
    total: Decimal  # rubric total on the rubric's own scale (e.g. out of 30)
    total_max: Decimal
    scaled: Decimal  # evaluator score (e.g. out of 4 or 6)
    scale_max: Decimal


def score(rubric, scale_max, marks, absent=False, places=2):
    """Score one student for one evaluator.

    marks: {criterion_id: whole-number mark}. Individual sections count 0 for an absent
    student, so the total is the weighted group part only (BR-167..BR-170, D-06).
    The evaluator score is rounded half-up to `places` (the review's setting, D-06).
    """
    total = Decimal("0")
    for section in rubric.sections.all():
        if absent and section.kind == RubricSection.Kind.INDIVIDUAL:
            continue
        section_marks = sum(marks.get(c.pk, 0) or 0 for c in section.criteria.all())
        total += Decimal(section_marks) * section.weight_pct / 100
    total_max = rubric.total_max
    scaled = (total * scale_max / total_max) if total_max else Decimal("0")
    return Score(
        total.quantize(TWO_PLACES, ROUND_HALF_UP),
        total_max.quantize(TWO_PLACES, ROUND_HALF_UP),
        scaled.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP),
        scale_max,
    )


def plain(value):
    """4.00 → '4', 2.50 → '2.5' (for display and form fields)."""
    value = Decimal(value).normalize()
    return f"{value:f}"


_fmt = plain


def formula(review, rubric):
    """Readable formula, e.g. 'Total (30) = SUM(M1) × 0.4 + SUM(M2) × 0.6'."""
    parts = [f"SUM({s.code}) × {_fmt(s.weight_pct / 100)}" for s in rubric.sections.all()]
    lines = [f"Total ({_fmt(rubric.total_max)}) = " + " + ".join(parts)] if parts else []
    evaluators = {EV.COMMON: ["MENTOR", "REVIEWER"], EV.MENTOR: ["MENTOR"], EV.REVIEWER: ["REVIEWER"]}[rubric.evaluator]
    for who in evaluators:
        scale = review.mentor_score_max if who == "MENTOR" else review.reviewer_score_max
        if scale > 0:
            lines.append(f"{who.title()} score = Total / {_fmt(rubric.total_max)} × {_fmt(scale)}")
    if len(lines) > 1:
        places = {0: "a whole number", 1: "1 decimal place"}.get(review.score_decimals, "2 decimal places")
        lines.append(f"Each score is rounded half-up to {places}.")
    return lines


# -------------------------------------------------------------- validation


def rubric_problems(rubric):
    label = "" if rubric.evaluator == EV.COMMON else f"{rubric.get_evaluator_display()} rubric: "
    sections = list(rubric.sections.prefetch_related("criteria"))
    if not sections:
        return [f"{label}add at least one part."]
    problems = []
    weight = sum(s.weight_pct for s in sections)
    if weight != 100:
        problems.append(f"{label}part weights total {_fmt(weight)}%; they must total 100%.")
    codes = [s.code.strip().upper() for s in sections]
    for code in sorted({c for c in codes if codes.count(c) > 1}):
        problems.append(f"{label}two parts share the code {code}; give each its own.")
    for s in sections:
        if not s.criteria.all():
            problems.append(f"{label}{s.code} has no criteria.")
        elif s.weight_pct > 0 and s.max_marks == 0:
            problems.append(f"{label}{s.code} carries weight but every criterion has maximum 0.")
    return problems


def review_problems(review, named=True):
    """What blocks this review from being published (rubric side; scheduling adds its own).

    Each problem starts with the review's name ("Review 1: …") unless `named` is False (its own page).
    """
    problems = []
    if not (review.mentor_evaluates or review.reviewer_evaluates):
        problems.append("Give the Mentor or the Reviewer some marks.")
    for evaluator in review.needed_rubrics():
        rubric = review.rubrics.filter(evaluator=evaluator).first()
        problems.extend(rubric_problems(rubric) if rubric else [f"Add the {EV(evaluator).label} rubric."])
    if review.evaluation_deadline is None:
        problems.append("Set the evaluation deadline.")
    if not review.documents.exists():
        problems.append("Add the documents Batches must upload.")  # BR-146
    problems = [f"{p[0].upper()}{p[1:]}" for p in problems]
    return [f"{review.name}: {p}" for p in problems] if named else problems


def semester_review_problems(semester):
    """Semester activation readiness (years.readiness_checks)."""
    return [] if semester.no_reviews_planned or semester.reviews.exists() else ["Add at least one review."]


# ----------------------------------------------------------- configuration


def _ensure_rubrics(review):
    """Keep exactly the rubrics the review's mode and evaluators need, reusing existing content."""
    needed = review.needed_rubrics()
    existing = {r.evaluator: r for r in review.rubrics.all()}
    template = existing.get(EV.COMMON) or existing.get(EV.REVIEWER) or existing.get(EV.MENTOR)
    for evaluator in needed:
        if evaluator not in existing:
            rubric = Rubric.objects.create(review=review, evaluator=evaluator)
            if template is not None:
                _copy_sections(template, rubric)
    for evaluator, rubric in existing.items():
        if evaluator not in needed:
            rubric.delete()


def _copy_sections(source, target):
    for s in source.sections.prefetch_related("criteria"):
        section = RubricSection.objects.create(
            rubric=target, order=s.order, code=s.code, name=s.name, kind=s.kind, weight_pct=s.weight_pct
        )
        RubricCriterion.objects.bulk_create(
            RubricCriterion(section=section, order=c.order, name=c.name, max_marks=c.max_marks)
            for c in s.criteria.all()
        )


def _clone(source, semester, number, years_offset=0, keep_trl=True):
    deadline = None
    if source.evaluation_deadline and years_offset is not None:
        local = timezone.localtime(source.evaluation_deadline)
        try:
            deadline = local.replace(year=local.year + years_offset)
        except ValueError:
            deadline = local.replace(year=local.year + years_offset, day=28)
    review = Review.objects.create(
        semester=semester,
        number=number,
        mentor_score_max=source.mentor_score_max,
        reviewer_score_max=source.reviewer_score_max,
        rubric_mode=source.rubric_mode,
        evaluation_deadline=deadline,
        expected_trl=source.expected_trl if keep_trl else None,
        ranking_weight=source.ranking_weight,
    )
    for rubric in source.rubrics.all():
        _copy_sections(rubric, Rubric.objects.create(review=review, evaluator=rubric.evaluator))
    ReviewDocument.objects.bulk_create(
        ReviewDocument(review=review, order=d.order, name=d.name, required=d.required) for d in source.documents.all()
    )
    return review


def lock_review(review):
    semester = lock_semester(review.semester_id)
    try:
        review.refresh_from_db()
    except Review.DoesNotExist:
        raise ActionNotAllowed("This review no longer exists.") from None
    review.semester = semester
    return review


@transaction.atomic
def add_review(actor, semester, copy_from=None):
    """Add the next review (Review N). Optionally start from another review's settings."""
    semester = lock_semester(semester.pk)
    require(actor, "review.add", semester)
    number = (semester.reviews.order_by("-number").values_list("number", flat=True).first() or 0) + 1
    if copy_from is not None:
        review = _clone(copy_from, semester, number, years_offset=None, keep_trl=False)
    else:
        review = Review.objects.create(semester=semester, number=number)
    record(actor, "review.add", review, new={"number": number, "copied_from": copy_from.number if copy_from else None})
    return review


@transaction.atomic
def remove_review(actor, review):
    """Only the last review can be removed, so names stay Review 1…N (BR-122)."""
    lock_review(review)
    require(actor, "review.configure", review)
    last = review.semester.reviews.order_by("-number").first()
    if last.pk != review.pk:
        raise ActionNotAllowed(f"Remove {last.name} first; reviews are numbered in order.")
    record(actor, "review.remove", review)
    review.delete()


@transaction.atomic
def update_settings(
    actor,
    review,
    *,
    mentor_score_max,
    reviewer_score_max,
    rubric_mode,
    deadline,
    expected_trl,
    ranking_weight=None,
    score_decimals=None,
):
    lock_review(review)
    require(actor, "review.configure", review)
    if mentor_score_max < 0 or reviewer_score_max < 0:
        raise ActionNotAllowed("Marks cannot be negative.")
    if expected_trl is not None and not 1 <= expected_trl <= 9:
        raise ActionNotAllowed("Expected TRL must be between 1 and 9.")
    old = [str(review.mentor_score_max), str(review.reviewer_score_max), review.rubric_mode]
    review.mentor_score_max, review.reviewer_score_max = mentor_score_max, reviewer_score_max
    review.rubric_mode = rubric_mode
    review.evaluation_deadline = end_of_day(deadline) if deadline else None
    review.expected_trl = expected_trl
    review.ranking_weight = ranking_weight
    if score_decimals is not None:
        review.score_decimals = score_decimals
    review.save()
    _ensure_rubrics(review)
    record(
        actor,
        "review.configure",
        review,
        old={"scores": old},
        new={"scores": [str(mentor_score_max), str(reviewer_score_max), rubric_mode]},
    )
    return review


@transaction.atomic
def save_section(actor, rubric, section, *, code, name, kind, weight_pct, criteria):
    """Create or update one rubric section and replace its criteria.

    criteria: list of (name, max_marks) in order; max_marks whole numbers ≥ 0.
    """
    require(actor, "review.configure", lock_review(rubric.review))
    if not 0 <= weight_pct <= 100:
        raise ActionNotAllowed("Part weight must be between 0 and 100%.")
    if any(m < 0 or int(m) != m for _, m in criteria):
        raise ActionNotAllowed("Criterion maximums are whole numbers, 0 or more.")
    if section is None:
        order = (rubric.sections.order_by("-order").values_list("order", flat=True).first() or 0) + 1
        section = RubricSection(rubric=rubric, order=order)
    section.code, section.name, section.kind, section.weight_pct = code.strip(), name.strip(), kind, weight_pct
    section.save()
    section.criteria.all().delete()
    RubricCriterion.objects.bulk_create(
        RubricCriterion(section=section, order=n, name=c.strip(), max_marks=int(m))
        for n, (c, m) in enumerate(criteria, start=1)
    )
    return section


@transaction.atomic
def save_rubric(actor, rubric, sections):
    """Save every section of a rubric in one go, so weights can be rebalanced in a single save.

    sections: dicts {section, code, name, kind, weight_pct, criteria} in the order to keep; `section` is the
    existing RubricSection or None for a new one. Sections of the rubric that are left out are removed.
    Each section is checked exactly as save_section checks it; one refusal saves nothing.
    """
    require(actor, "review.configure", lock_review(rubric.review))
    if any(s["section"] is not None and s["section"].rubric_id != rubric.pk for s in sections):
        raise ActionNotAllowed("A part belongs to another rubric.")
    keep = [s["section"].pk for s in sections if s["section"] is not None]
    rubric.sections.exclude(pk__in=keep).delete()
    saved = [
        save_section(actor, rubric, s["section"], **{k: v for k, v in s.items() if k != "section"}) for s in sections
    ]
    for offset in (1000, 0):  # order is unique per rubric: move clear first, then into place
        for n, section in enumerate(saved, start=1):
            RubricSection.objects.filter(pk=section.pk).update(order=offset + n)
    return saved


@transaction.atomic
def delete_section(actor, section):
    require(actor, "review.configure", lock_review(section.rubric.review))
    rubric = section.rubric
    section.delete()
    for n, s in enumerate(rubric.sections.order_by("order"), start=1):
        if s.order != n:
            RubricSection.objects.filter(pk=s.pk).update(order=n)


@transaction.atomic
def move_section(actor, section, step):
    """Swap a section with its neighbour above (step -1) or below (step +1)."""
    require(actor, "review.configure", lock_review(section.rubric.review))
    sections = list(section.rubric.sections.order_by("order"))
    i = next(n for n, s in enumerate(sections) if s.pk == section.pk)
    j = i + step
    if not 0 <= j < len(sections):
        return
    a, b = sections[i], sections[j]
    RubricSection.objects.filter(pk=a.pk).update(order=0)  # order is unique per rubric
    RubricSection.objects.filter(pk=b.pk).update(order=a.order)
    RubricSection.objects.filter(pk=a.pk).update(order=b.order)


@transaction.atomic
def save_documents(actor, review, rows):
    """rows: list of (name, required) in order (BR-148)."""
    require(actor, "review.configure", lock_review(review))
    review.documents.all().delete()
    ReviewDocument.objects.bulk_create(
        ReviewDocument(review=review, order=n, name=name.strip(), required=req)
        for n, (name, req) in enumerate(rows, start=1)
    )


@transaction.atomic
def copy_documents(actor, review, source):
    """Replace this review's document checklist with another review's (T-13)."""
    require(actor, "review.configure", review)
    if source.pk == review.pk or source.semester.academic_year_id != review.semester.academic_year_id:
        raise ActionNotAllowed("Copy the checklist from another review of the same academic year.")
    save_documents(actor, review, [(d.name, d.required) for d in source.documents.all()])


@transaction.atomic
def apply_preset(actor, semester, key):
    """Create reviews from a preset; only when the semester has none yet."""
    semester = lock_semester(semester.pk)
    require(actor, "review.add", semester)
    if semester.reviews.exists():
        raise ActionNotAllowed("This semester already has reviews. Presets are for an empty semester.")
    preset = PRESETS[key]
    for number, spec in enumerate(preset["reviews"], start=1):
        review = Review.objects.create(
            semester=semester,
            number=number,
            mentor_score_max=spec["mentor"],
            reviewer_score_max=spec["reviewer"],
            rubric_mode=spec["mode"],
        )
        rubric = Rubric.objects.create(review=review, evaluator=EV.COMMON)
        for order, s in enumerate(spec["rubric"], start=1):
            section = RubricSection.objects.create(
                rubric=rubric, order=order, code=s["code"], name=s["name"], kind=s["kind"], weight_pct=s["weight"]
            )
            RubricCriterion.objects.bulk_create(
                RubricCriterion(section=section, order=n, name=c, max_marks=m)
                for n, (c, m) in enumerate(s["criteria"], start=1)
            )
        _ensure_rubrics(review)
    record(actor, "review.preset", semester, new={"preset": key})


def copy_reviews(source_semester, target_semester, years_offset):
    """years.copy_handlers: copy a previous year's reviews; expected TRL is not copied (SRS §22)."""
    if target_semester.no_reviews_planned:
        return
    for review in source_semester.reviews.all():
        _clone(review, target_semester, review.number, years_offset=years_offset, keep_trl=False)


def deadline_date(review):
    return timezone.localtime(review.evaluation_deadline).date() if review.evaluation_deadline else None
