"""Academic year lifecycle and semester configuration (UC-01, BR-01..BR-10, BR-85, BR-230..BR-231, BR-250..BR-251)."""

import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services import record
from apps.core.permissions import ActionNotAllowed, require

from .models import AcademicYear, ChecklistItem, MilestoneDefinition, RankingConfiguration, SemesterProject, TRLLevel

Y = AcademicYear.Status
SEM = SemesterProject.Status

# SRS §15 standard template.
STANDARD_MILESTONES = [
    "Problem Selection",
    "Literature Survey / Existing-System Study",
    "Proposed Methodology / System Design",
    "Proof of Concept / Initial Implementation",
    "Full Implementation / Prototype Development",
    "Testing and Validation",
    "Final Documentation and Submission Preparation",
    "Final Project Submission",
]

DEFAULT_TRL = [
    "Basic principles observed",
    "Technology concept formulated",
    "Experimental proof of concept",
    "Technology validated in lab",
    "Technology validated in relevant environment",
    "Technology demonstrated in relevant environment",
    "System prototype demonstrated in operational environment",
    "System complete and qualified",
    "Actual system proven in operational environment",
]

# Other modules extend these:
#   readiness_checks: fn(semester) -> list of problems that block activation
#   copy_handlers: key -> (label, fn(source_semester, target_semester, years_offset))
readiness_checks = []
copy_handlers = {}

# Modules that record work against milestones / checklist items register:
#   milestone_protection: fn(definition_ids) -> ids that cannot be removed or moved (e.g. approved somewhere)
#   milestone_removal: fn(definition) called before an unprotected milestone is deleted
#   milestone_deadline_changed: fn(definition) called after its configured deadline changes
#   checklist_protection: fn(item_ids) -> ids that cannot be removed (e.g. files submitted against them)
# Modules report what stops a semester from being completed: fn(semester) -> list of problems
# (projects not completed, results not released, open challenges …) (BR-261, BR-272).
completion_checks = []
# Called when Semester II starts: fn(semester_one, semester_two, actor), e.g. carrying Mentors forward (BR-267).
semester_two_starters = []
milestone_protection = []
milestone_removal = []
milestone_deadline_changed = []
checklist_protection = []

COPY_OPTIONS = {
    "milestones": "Milestones",
    "checklist": "Final submission checklist",
    "ranking": "Ranking weights",
    "trl": "TRL descriptions",
}


def end_of_day(date):
    """Deadlines are dates; store them as 23:59:59 local time."""
    return timezone.make_aware(datetime.datetime.combine(date, datetime.time(23, 59, 59)))


def _shift_years(moment, years):
    local = timezone.localtime(moment)
    try:
        return local.replace(year=local.year + years)
    except ValueError:  # 29 February → 28 February
        return local.replace(year=local.year + years, day=28)


def active_year():
    return AcademicYear.objects.filter(status=Y.ACTIVE).first()


def previous_year():
    """Most recent year that has been used (Active or Archived): the copy source."""
    return AcademicYear.objects.exclude(status=Y.DRAFT).order_by("-start_year").first()


def copy_choices():
    return {**COPY_OPTIONS, **{key: label for key, (label, _) in copy_handlers.items()}}


@transaction.atomic
def create_year(actor, start_year, copy=()):
    require(actor, "academic_year.manage")
    draft = AcademicYear.objects.filter(status=Y.DRAFT).first()
    if draft:
        raise ActionNotAllowed(f"Draft {draft.name} already exists. Activate it before creating another year.")
    latest = AcademicYear.objects.order_by("-start_year").first()
    if latest and start_year <= latest.start_year:
        raise ActionNotAllowed(f"The new academic year must start after {latest.name}.")
    year = AcademicYear.objects.create(
        name=AcademicYear.name_for(start_year), start_year=start_year, end_year=start_year + 1, created_by=actor
    )
    semesters = [SemesterProject.objects.create(academic_year=year, semester_no=n, project_no=n) for n in (1, 2)]

    source = previous_year()
    copy = set(copy) if source else set()
    offset = start_year - source.start_year if source else 0
    source_trl = {t.level: t for t in source.trl_levels.all()} if "trl" in copy else {}
    for level in range(1, 10):
        src = source_trl.get(level)
        TRLLevel.objects.create(
            academic_year=year,
            level=level,
            description=src.description if src else DEFAULT_TRL[level - 1],
            expected_evidence=src.expected_evidence if src else "",
        )
    for target in semesters:
        src_sem = source.semesters.get(semester_no=target.semester_no) if source else None
        if src_sem is None:
            continue
        if "milestones" in copy:
            for m in src_sem.milestones.all():
                MilestoneDefinition.objects.create(
                    semester=target,
                    sequence_no=m.sequence_no,
                    name=m.name,
                    description=m.description,
                    default_deadline=_shift_years(m.default_deadline, offset),
                    active=m.active,
                    ranking_weight=m.ranking_weight,
                )
        if "checklist" in copy:
            for item in src_sem.checklist_items.all():
                ChecklistItem.objects.create(
                    semester=target, item_name=item.item_name, required=item.required, sequence_no=item.sequence_no
                )
            if src_sem.final_submission_deadline:
                target.final_submission_deadline = _shift_years(src_sem.final_submission_deadline, offset)
                target.save(update_fields=["final_submission_deadline"])
        if "ranking" in copy and hasattr(src_sem, "ranking"):
            r = src_sem.ranking
            RankingConfiguration.objects.create(
                semester=target,
                review_weight=r.review_weight,
                trl_weight=r.trl_weight,
                milestone_weight=r.milestone_weight,
                **{k: getattr(r, k) for k in RANKING_OPTIONS},
            )
        for key, (_, handler) in copy_handlers.items():
            if key in copy:
                handler(src_sem, target, offset)
    record(
        actor,
        "academic_year.create",
        year,
        new={"name": year.name, "copied": sorted(copy), "source": source.name if source else None},
    )
    return year


def readiness(semester):
    """Problems that must be fixed before the semester can be activated (BR-10)."""
    problems = []
    milestones = list(semester.milestones.filter(active=True).order_by("sequence_no"))
    if not milestones:
        problems.append("Add at least one milestone.")
    for earlier, later in zip(milestones, milestones[1:], strict=False):
        if later.default_deadline < earlier.default_deadline:
            problems.append(f"M{later.sequence_no} is due before M{earlier.sequence_no}.")
    if not hasattr(semester, "ranking"):
        problems.append("Set the ranking weights.")
    if semester.final_submission_deadline is None:
        problems.append("Set the final submission deadline.")
    if not semester.checklist_items.exists():
        problems.append("Add at least one final submission checklist item.")
    if semester.academic_year.trl_levels.exclude(description="").count() != 9:
        problems.append("Describe all nine TRL levels.")
    for check in readiness_checks:
        problems.extend(check(semester))
    return problems


def year_activation_problems(semester):
    """Validate the chosen semester and preserve any earlier project activity."""
    if semester.status != SEM.CONFIGURATION:
        return [f"{semester.label} must be in setup to start the academic year."]
    problems = readiness(semester)
    if semester.semester_no == 2 and semester.academic_year.status == Y.DRAFT:
        first = semester.academic_year.semesters.get(semester_no=1)
        if first.status != SEM.CONFIGURATION or first.activated_at or first.completed_at or first.offerings.exists():
            problems.append("Semester I already has activity. Start the year in Semester I and complete it first.")
    return problems


@transaction.atomic
def activate_year(actor, year, *, semester_no=1):
    """Activate a draft year in the selected semester (BR-01, BR-03, BR-07, BR-10)."""
    year.refresh_from_db(from_queryset=AcademicYear.objects.select_for_update())
    require(actor, "academic_year.activate", year)
    if semester_no not in (1, 2):
        raise ActionNotAllowed("Choose Semester I or Semester II.")
    current = AcademicYear.objects.select_for_update().filter(status=Y.ACTIVE).first()
    if current:
        raise ActionNotAllowed(f"Archive {current.name} before activating {year.name}.")
    semester = year.semesters.get(semester_no=semester_no)
    problems = year_activation_problems(semester)
    if problems:
        raise ActionNotAllowed(f"{semester.label} is not ready: " + " ".join(problems))
    now = timezone.now()
    year.status, year.activated_at = Y.ACTIVE, now
    semester.status, semester.activated_at = SEM.ACTIVE, now
    try:
        with transaction.atomic():
            year.save(update_fields=["status", "activated_at"])
    except IntegrityError as exc:  # another year was activated at the same moment
        raise ActionNotAllowed("Another academic year is already active.") from exc
    if semester_no == 2:
        year.semesters.filter(semester_no=1).update(status=SEM.READ_ONLY)
    semester.save(update_fields=["status", "activated_at"])
    record(actor, "academic_year.activate", year, new={"starting_semester": semester_no})
    return year


# ------------------------------------------------------- semester settings


def protected_milestones(semester):
    ids = set(semester.milestones.values_list("pk", flat=True))
    protected = set()
    for check in milestone_protection:
        protected |= set(check(ids))
    return protected


def _label_range(numbers):
    numbers = sorted(numbers)
    return f"M{numbers[0]}" if len(numbers) == 1 else f"M{numbers[0]}–M{numbers[-1]}"


@transaction.atomic
def save_milestones(actor, semester, rows):
    """Save the semester's milestones in the given order, updating existing ones in place.

    rows: dicts with id (None for new), name, deadline (date), description.
    Works before and after activation. Milestones already approved for any Batch
    stay first and in order and cannot be removed (keeps approvals sequential, BR-86).
    """
    require(actor, "semester.configure_milestones", semester)
    existing = {m.pk: m for m in semester.milestones.select_for_update().order_by("sequence_no")}
    ids = [r.get("id") for r in rows]
    unknown = {i for i in ids if i and i not in existing}
    if unknown:
        raise ActionNotAllowed("Some milestones were changed elsewhere. Reload the page and try again.")
    protected = protected_milestones(semester)
    protected_order = [pk for pk in existing if pk in protected]
    removed = set(existing) - {i for i in ids if i}
    if removed & protected:
        raise ActionNotAllowed(
            f"{_label_range(existing[pk].sequence_no for pk in removed & protected)} already "
            "approved for some Batches and cannot be removed."
        )
    if ids[: len(protected_order)] != protected_order:
        raise ActionNotAllowed(
            f"{_label_range(existing[pk].sequence_no for pk in protected_order)} already approved for some "
            "Batches. Keep them first and in their current order."
        )

    before = [(m.name, timezone.localtime(m.default_deadline).date().isoformat()) for m in existing.values()]
    for pk in removed:
        for hook in milestone_removal:
            hook(existing[pk])
        existing.pop(pk).delete()
    for offset, m in enumerate(existing.values()):  # free the sequence numbers before renumbering
        m.sequence_no = 10000 + offset
        m.save(update_fields=["sequence_no"])
    changed_deadline = []
    for n, row in enumerate(rows, start=1):
        deadline = end_of_day(row["deadline"])
        if row.get("id"):
            m = existing[row["id"]]
            if m.default_deadline != deadline:
                changed_deadline.append(m)
            m.sequence_no, m.name, m.description, m.default_deadline = n, row["name"], row["description"], deadline
            if row.get("ranking_weight") is not None:
                m.ranking_weight = row["ranking_weight"]
            m.save()
        else:
            MilestoneDefinition.objects.create(
                semester=semester,
                sequence_no=n,
                name=row["name"],
                description=row["description"],
                default_deadline=deadline,
                ranking_weight=row.get("ranking_weight") or 1,
            )
    for m in changed_deadline:
        for hook in milestone_deadline_changed:
            hook(m)
    after = [(r["name"], r["deadline"].isoformat()) for r in rows]
    if before != after:
        record(actor, "semester.milestones_update", semester, old={"milestones": before}, new={"milestones": after})


def replace_milestones(actor, semester, items):
    """Convenience for setting a whole new list: items are (name, deadline_date, description)."""
    save_milestones(
        actor, semester, [{"id": None, "name": n, "deadline": d, "description": desc} for n, d, desc in items]
    )


@transaction.atomic
def save_final_submission(actor, semester, deadline, items):
    """Final submission deadline and checklist (BR-250, BR-251), editable before and after activation.

    items: dicts with id (None for new), item_name, required — or (item_name, required) pairs.
    """
    require(actor, "semester.configure", semester)
    rows = [i if isinstance(i, dict) else {"id": None, "item_name": i[0], "required": i[1]} for i in items]
    existing = {c.pk: c for c in semester.checklist_items.select_for_update().order_by("sequence_no")}
    if {r["id"] for r in rows if r.get("id")} - set(existing):
        raise ActionNotAllowed("Some checklist items were changed elsewhere. Reload the page and try again.")
    removed = set(existing) - {r["id"] for r in rows if r.get("id")}
    protected = set()
    for check in checklist_protection:
        protected |= set(check(set(existing)))
    if removed & protected:
        names = ", ".join(existing[pk].item_name for pk in removed & protected)
        raise ActionNotAllowed(f"Files are already submitted for {names}; it cannot be removed.")
    semester.final_submission_deadline = end_of_day(deadline) if deadline else None
    semester.save(update_fields=["final_submission_deadline"])
    for pk in removed:
        existing.pop(pk).delete()
    for offset, c in enumerate(existing.values()):
        c.sequence_no = 10000 + offset
        c.save(update_fields=["sequence_no"])
    for n, row in enumerate(rows, start=1):
        if row.get("id"):
            c = existing[row["id"]]
            c.sequence_no, c.item_name, c.required = n, row["item_name"], row["required"]
            c.save()
        else:
            ChecklistItem.objects.create(
                semester=semester, item_name=row["item_name"], required=row["required"], sequence_no=n
            )
    record(
        actor,
        "semester.final_submission_update",
        semester,
        new={"deadline": deadline.isoformat() if deadline else None, "items": [r["item_name"] for r in rows]},
    )


RANKING_OPTIONS = (
    "review_combination_method",
    "trl_scale",
    "milestone_method",
    "final_decimals",
    "review_decimals",
    "student_tiebreak",
    "batch_tiebreak",
)


@transaction.atomic
def set_ranking_weights(actor, semester, review, trl, milestone, **options):
    """Component weights (BR-230, BR-231) and the configurable calculation options (decision D-05)."""
    require(actor, "semester.configure", semester)
    if review + trl + milestone != 100:  # BR-231
        raise ActionNotAllowed(f"Weights must total 100% (now {review + trl + milestone}%).")
    unknown = set(options) - set(RANKING_OPTIONS)
    if unknown:
        raise ValueError(f"Unknown ranking options: {sorted(unknown)}")
    config = getattr(semester, "ranking", None) or RankingConfiguration(semester=semester)
    old = None if config.pk is None else [config.review_weight, config.trl_weight, config.milestone_weight]
    config.review_weight, config.trl_weight, config.milestone_weight = review, trl, milestone
    for key, value in options.items():
        setattr(config, key, value)
    config.full_clean(exclude=["semester"])
    config.save()
    record(
        actor,
        "ranking.configure",
        semester,
        old={"weights": old},
        new={"weights": [review, trl, milestone], **{k: str(getattr(config, k)) for k in RANKING_OPTIONS}},
    )


def ranking_problems(semester):
    """Configuration that would make the ranking incomplete."""
    config = getattr(semester, "ranking", None)
    if config is None:
        return ["Set the ranking weights."]
    problems = []
    if config.review_combination_method == RankingConfiguration.ReviewMethod.WEIGHTED:
        total = sum((r.ranking_weight or 0 for r in semester.reviews.all()), 0)
        if total != 100:
            problems.append(f"Review weights total {total:g}%; they must total 100%.")
    if config.milestone_method == RankingConfiguration.MilestoneMethod.WEIGHTED:
        if not any(m.ranking_weight > 0 for m in semester.milestones.filter(active=True)):
            problems.append("Give at least one milestone a ranking weight.")
    return problems


@transaction.atomic
def save_trl_levels(actor, year, descriptions):
    """descriptions: 9 (description, expected_evidence) pairs for TRL 1–9."""
    require(actor, "academic_year.manage")
    if year.status == Y.ARCHIVED:
        raise ActionNotAllowed("Archived academic years are read-only.")
    for level, (description, evidence) in enumerate(descriptions, start=1):
        TRLLevel.objects.update_or_create(
            academic_year=year, level=level, defaults={"description": description, "expected_evidence": evidence}
        )
    record(actor, "trl.configure", year)


# ------------------------------------------------------ semester transition


def completion_problems(semester):
    problems = []
    for check in completion_checks:
        problems.extend(check(semester))
    return problems


def copy_semester_settings(actor, source, target):
    """Copy milestones, checklist, ranking settings and reviews from one semester to another of the same year."""
    require(actor, "semester.configure_milestones", target)
    if target.milestones.exists() or target.checklist_items.exists() or target.reviews.exists():
        raise ActionNotAllowed(f"{target.label} already has settings; copying is for an empty semester.")
    with transaction.atomic():
        for m in source.milestones.all():
            MilestoneDefinition.objects.create(
                semester=target,
                sequence_no=m.sequence_no,
                name=m.name,
                description=m.description,
                default_deadline=m.default_deadline,
                active=m.active,
                ranking_weight=m.ranking_weight,
            )
        for item in source.checklist_items.all():
            ChecklistItem.objects.create(
                semester=target, item_name=item.item_name, required=item.required, sequence_no=item.sequence_no
            )
        target.final_submission_deadline = source.final_submission_deadline
        target.save(update_fields=["final_submission_deadline"])
        if hasattr(source, "ranking") and not hasattr(target, "ranking"):
            r = source.ranking
            RankingConfiguration.objects.create(
                semester=target,
                review_weight=r.review_weight,
                trl_weight=r.trl_weight,
                milestone_weight=r.milestone_weight,
                **{k: getattr(r, k) for k in RANKING_OPTIONS},
            )
        for _, handler in copy_handlers.values():
            handler(source, target, 0)
        record(actor, "semester.copy_settings", target, new={"from": source.label})


@transaction.atomic
def start_semester_two(actor, year):
    """Complete Semester I and activate Semester II (UC-18, BR-03, BR-06, BR-261).

    Semester II need not be set up in advance (BR-262); its settings stay editable while active.
    """
    one, two = year.semesters.get(semester_no=1), year.semesters.get(semester_no=2)
    require(actor, "semester.complete", one)
    problems = completion_problems(one)
    if problems:
        raise ActionNotAllowed("Semester I is not complete: " + " ".join(problems))
    now = timezone.now()
    one.status, one.completed_at = SEM.READ_ONLY, now  # read-only once Semester II starts (BR-06)
    one.save(update_fields=["status", "completed_at"])
    two.status, two.activated_at = SEM.ACTIVE, now
    two.save(update_fields=["status", "activated_at"])
    for starter in semester_two_starters:
        starter(one, two, actor)
    record(actor, "semester.activate", two)
    return two


@transaction.atomic
def complete_semester(actor, semester):
    """Complete Semester II (Semester I completes when Semester II starts)."""
    require(actor, "semester.complete", semester)
    if semester.semester_no == 1:
        raise ActionNotAllowed("Semester I completes when Semester II is activated.")
    problems = completion_problems(semester)
    if problems:
        raise ActionNotAllowed(f"{semester.label} is not complete: " + " ".join(problems))
    semester.status, semester.completed_at = SEM.COMPLETED, timezone.now()
    semester.save(update_fields=["status", "completed_at"])
    record(actor, "semester.complete", semester)
    return semester


def archive_problems(year):
    """BR-272: both semesters completed, every project completed, results released, no open challenges."""
    problems = []
    for sem in year.semesters.all():
        if sem.status not in (SEM.COMPLETED, SEM.READ_ONLY):
            problems.append(f"{sem.label} is not completed.")
        problems.extend(f"{sem.label}: {p}" for p in completion_problems(sem))
    return problems


@transaction.atomic
def archive_year(actor, year):
    """Make the whole academic year read-only (UC-19, BR-271..BR-274)."""
    require(actor, "academic_year.archive", year)
    problems = archive_problems(year)
    if problems:
        raise ActionNotAllowed("Cannot archive yet: " + " ".join(problems))
    year.status, year.archived_at = Y.ARCHIVED, timezone.now()
    year.save(update_fields=["status", "archived_at"])
    year.semesters.update(status=SEM.READ_ONLY)
    record(actor, "academic_year.archive", year)
    return year


@transaction.atomic
def unarchive_year(actor, year):
    """BR-275; records stay read-only, only access returns."""
    require(actor, "academic_year.unarchive", year)
    current = AcademicYear.objects.select_for_update().filter(status=Y.ACTIVE).first()
    if current:
        raise ActionNotAllowed(f"Archive {current.name} before unarchiving {year.name}.")
    year.status, year.archived_at = Y.ACTIVE, None
    year.save(update_fields=["status", "archived_at"])
    record(actor, "academic_year.unarchive", year)
    return year


@transaction.atomic
def discard_draft(actor, year):
    """Delete a Draft year and all its settings (decision D-06). Nothing else can refer to a Draft."""
    from apps.reviews.models import Review

    year = AcademicYear.objects.select_for_update().get(pk=year.pk)
    require(actor, "academic_year.discard", year)
    semesters = list(year.semesters.all())
    if any(s.offerings.exists() for s in semesters):
        raise ActionNotAllowed("This year already has Sections with Mentors and cannot be discarded.")
    record(actor, "academic_year.discard", year, old={"name": year.name, "status": year.status})
    Review.objects.filter(semester__in=semesters).delete()  # rubrics, sections, criteria and documents follow
    for model in (MilestoneDefinition, ChecklistItem, RankingConfiguration):
        model.objects.filter(semester__in=semesters).delete()
    year.semesters.all().delete()
    year.trl_levels.all().delete()
    name = year.name
    year.delete()
    return name
