"""Academic years, semester projects and semester configuration (Logical Schema §12–13, §22, §46–49)."""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class AcademicYear(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        ACTIVE = "ACTIVE", "Active"
        ARCHIVED = "ARCHIVED", "Archived"

    name = models.CharField(max_length=20, unique=True)
    start_year = models.PositiveSmallIntegerField()
    end_year = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    activated_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-start_year"]
        constraints = [
            models.CheckConstraint(condition=Q(end_year=F("start_year") + 1), name="year_spans_one_year"),
            # Only one Active year (BR-01) and at most one Draft (decision D-03).
            models.UniqueConstraint(fields=["status"], condition=Q(status="ACTIVE"), name="one_active_year"),
            models.UniqueConstraint(fields=["status"], condition=Q(status="DRAFT"), name="one_draft_year"),
        ]

    def __str__(self):
        return self.name

    @staticmethod
    def name_for(start_year):
        return f"{start_year}–{str(start_year + 1)[-2:]}"


class SemesterProject(models.Model):
    class Status(models.TextChoices):
        CONFIGURATION = "CONFIGURATION", "Setting up"
        ACTIVE = "ACTIVE", "Active"
        COMPLETED = "COMPLETED", "Completed"
        READ_ONLY = "READ_ONLY", "Read Only"

    CLOSED_STATUSES = (Status.COMPLETED, Status.READ_ONLY)

    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="semesters")
    semester_no = models.PositiveSmallIntegerField()
    project_no = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.CONFIGURATION)
    activated_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    final_submission_deadline = models.DateTimeField(null=True, blank=True)  # Logical Schema §49
    no_reviews_planned = models.BooleanField(default=False)
    milestone_clock_start = models.DateField(null=True, blank=True)
    milestone_lead_days = models.IntegerField(null=True, blank=True)
    deliverable_max_bytes = models.PositiveIntegerField(default=20 * 1024 * 1024)
    storage_warn_bytes = models.PositiveBigIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["academic_year", "semester_no"]
        constraints = [
            models.UniqueConstraint(fields=["academic_year", "semester_no"], name="one_semester_number_per_year"),
            models.CheckConstraint(condition=Q(semester_no__in=[1, 2]), name="semester_no_1_or_2"),
            models.CheckConstraint(condition=Q(project_no=F("semester_no")), name="project_matches_semester"),
        ]

    def __str__(self):
        return f"{self.academic_year} · {self.label}"

    @property
    def label(self):
        return "Semester I" if self.semester_no == 1 else "Semester II"

    @property
    def is_closed(self):
        return self.status in self.CLOSED_STATUSES or self.academic_year.status == AcademicYear.Status.ARCHIVED


class MilestoneDefinition(models.Model):
    semester = models.ForeignKey(SemesterProject, on_delete=models.PROTECT, related_name="milestones")
    sequence_no = models.PositiveIntegerField()
    name = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    default_deadline = models.DateTimeField()
    offset_days = models.IntegerField(null=True, blank=True)
    active = models.BooleanField(default=True)
    ranking_weight = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=1,
        help_text="Relative weight when milestones are weighted in the ranking.",
    )
    configuration_revision = models.PositiveIntegerField(default=1)
    requirements_locked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["semester", "sequence_no"]
        constraints = [
            models.UniqueConstraint(fields=["semester", "sequence_no"], name="milestone_sequence_unique"),
        ]

    def __str__(self):
        return f"M{self.sequence_no} {self.name}"

    @property
    def requirements_locked(self):
        return self.requirements_locked_at is not None


class DeliverableRequirement(models.Model):
    """One ordered piece of evidence the Head asks for on a semester milestone."""

    class Kind(models.TextChoices):
        FILE = "FILE", "File"
        URL = "URL", "URL"
        EITHER = "EITHER", "File or URL"

    definition = models.ForeignKey(MilestoneDefinition, on_delete=models.CASCADE, related_name="requirements")
    sequence_no = models.PositiveIntegerField()
    name = models.CharField(max_length=300)
    instructions = models.TextField(blank=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.EITHER)
    formats = models.CharField(
        max_length=200, blank=True, help_text="Comma-separated extensions. Blank allows any type."
    )
    max_bytes = models.PositiveIntegerField(null=True, blank=True)
    required = models.BooleanField(default=True)
    template = models.ForeignKey(
        "files.FileRecord", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["definition", "sequence_no"]
        constraints = [
            models.UniqueConstraint(fields=["definition", "sequence_no"], name="deliverable_requirement_sequence"),
        ]

    def __str__(self):
        return self.name


class RankingConfiguration(models.Model):
    """How the semester's final ranking is calculated (BR-229..BR-244). Defaults follow decision D-05."""

    class ReviewMethod(models.TextChoices):
        SUM = "SUM", "Marks out of the total available"
        WEIGHTED = "WEIGHTED", "Weighted % per review"

    class TRLScale(models.TextChoices):
        FROM_ZERO = "FROM_ZERO", "TRL 1 = 0%, TRL 9 = 100%"
        FROM_ONE = "FROM_ONE", "TRL 1 = 11%, TRL 9 = 100% (each level 1/9)"

    class MilestoneMethod(models.TextChoices):
        EQUAL = "EQUAL", "Each milestone counts equally"
        WEIGHTED = "WEIGHTED", "Weighted per milestone"

    class StudentTieBreak(models.TextChoices):
        INDIVIDUAL = "INDIVIDUAL", "Higher Individual marks, then same rank"
        NONE = "NONE", "Same rank"

    class BatchTieBreak(models.TextChoices):
        GROUP = "GROUP", "Higher Group marks, then same rank"
        NONE = "NONE", "Same rank"

    semester = models.OneToOneField(SemesterProject, on_delete=models.PROTECT, related_name="ranking")
    review_weight = models.PositiveSmallIntegerField()
    trl_weight = models.PositiveSmallIntegerField()
    milestone_weight = models.PositiveSmallIntegerField()
    review_combination_method = models.CharField(max_length=20, choices=ReviewMethod.choices, default=ReviewMethod.SUM)
    trl_scale = models.CharField(max_length=20, choices=TRLScale.choices, default=TRLScale.FROM_ZERO)
    milestone_method = models.CharField(max_length=20, choices=MilestoneMethod.choices, default=MilestoneMethod.EQUAL)
    final_decimals = models.PositiveSmallIntegerField(default=0, choices=[(0, "0"), (1, "1"), (2, "2")])
    review_decimals = models.PositiveSmallIntegerField(default=2, choices=[(0, "0"), (1, "1"), (2, "2")])
    student_tiebreak = models.CharField(
        max_length=20, choices=StudentTieBreak.choices, default=StudentTieBreak.INDIVIDUAL
    )
    batch_tiebreak = models.CharField(max_length=20, choices=BatchTieBreak.choices, default=BatchTieBreak.GROUP)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(review_weight__lte=100) & Q(trl_weight__lte=100) & Q(milestone_weight__lte=100),
                name="ranking_weights_at_most_100",
            ),
            models.CheckConstraint(
                condition=Q(review_weight=100 - F("trl_weight") - F("milestone_weight")),
                name="ranking_weights_total_100",
            ),
        ]

    def __str__(self):
        return f"{self.review_weight}/{self.trl_weight}/{self.milestone_weight}"


class ChecklistItem(models.Model):
    """Final-submission checklist (Logical Schema §48)."""

    semester = models.ForeignKey(SemesterProject, on_delete=models.PROTECT, related_name="checklist_items")
    item_name = models.CharField(max_length=300)
    required = models.BooleanField(default=True)
    sequence_no = models.PositiveIntegerField()

    class Meta:
        ordering = ["semester", "sequence_no"]
        constraints = [
            models.UniqueConstraint(fields=["semester", "sequence_no"], name="checklist_sequence_unique"),
        ]

    def __str__(self):
        return self.item_name


class TRLLevel(models.Model):
    """TRL 1–9 descriptions for an academic year; the Head may customise them (SRS §17)."""

    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="trl_levels")
    level = models.PositiveSmallIntegerField()
    description = models.CharField(max_length=300)
    expected_evidence = models.TextField(blank=True)

    class Meta:
        ordering = ["academic_year", "level"]
        constraints = [
            models.UniqueConstraint(fields=["academic_year", "level"], name="trl_level_unique"),
            models.CheckConstraint(condition=Q(level__gte=1) & Q(level__lte=9), name="trl_level_1_to_9"),
        ]

    def __str__(self):
        return f"TRL {self.level}"
