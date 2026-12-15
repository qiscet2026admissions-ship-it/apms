"""Reviews, rubrics and review document checklists (Logical Schema §29, §33–35).

Scoring is data-driven. For one evaluator and one student:

    section marks  = sum of the section's criterion marks (Individual sections count 0 when absent)
    total          = Σ section marks × section weight / 100
    total maximum  = Σ section maximum × section weight / 100
    evaluator score = total / total maximum × evaluator's score maximum

A review's score is the Mentor score plus the Reviewer score.
"""

from decimal import Decimal

from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.years.models import SemesterProject


class Review(models.Model):
    class Status(models.TextChoices):
        CONFIGURATION = "CONFIGURATION", "Setting up"
        PUBLISHED = "PUBLISHED", "Scheduled"
        EVALUATION_OPEN = "EVALUATION_OPEN", "Evaluation Open"
        EVALUATION_CLOSED = "EVALUATION_CLOSED", "Evaluation Closed"
        COMPLETED = "COMPLETED", "Completed"

    class RubricMode(models.TextChoices):
        COMMON = "COMMON", "One rubric for Mentor and Reviewer"
        SEPARATE = "SEPARATE", "Separate Mentor and Reviewer rubrics"

    semester = models.ForeignKey(SemesterProject, on_delete=models.PROTECT, related_name="reviews")
    number = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.CONFIGURATION)
    mentor_score_max = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("0"),
        help_text="Marks the Mentor's evaluation is worth. 0 means the Mentor does not evaluate this review.",
    )
    reviewer_score_max = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0"))
    rubric_mode = models.CharField(max_length=20, choices=RubricMode.choices, default=RubricMode.COMMON)
    score_decimals = models.PositiveSmallIntegerField(
        default=0,
        choices=[(0, "Whole numbers"), (1, "1 decimal place"), (2, "2 decimal places")],
        help_text="Each evaluator's score is rounded half-up to this, then the scores are added (decision D-06).",
    )
    evaluation_deadline = models.DateTimeField(null=True, blank=True)
    expected_trl = models.PositiveSmallIntegerField(null=True, blank=True)
    ranking_weight = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="% of the review component when reviews are weighted.",
    )
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["semester", "number"]
        constraints = [
            models.UniqueConstraint(fields=["semester", "number"], name="review_number_unique"),
            models.CheckConstraint(
                condition=Q(mentor_score_max__gte=0) & Q(reviewer_score_max__gte=0), name="review_scores_not_negative"
            ),
            models.CheckConstraint(
                condition=Q(expected_trl__isnull=True) | (Q(expected_trl__gte=1) & Q(expected_trl__lte=9)),
                name="review_expected_trl_1_to_9",
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def name(self):
        return f"Review {self.number}"  # BR-122

    @property
    def total_marks(self):
        return self.mentor_score_max + self.reviewer_score_max

    @property
    def mentor_evaluates(self):
        return self.mentor_score_max > 0

    @property
    def reviewer_evaluates(self):
        return self.reviewer_score_max > 0

    def is_published_for(self, offering):
        """True once this review is published for the Section (decision D-06)."""
        return self.publications.filter(offering=offering).exists()

    @property
    def is_configurable(self):
        return self.status == self.Status.CONFIGURATION

    def rubric_for(self, evaluator):
        """The rubric an evaluator ('MENTOR' or 'REVIEWER') uses."""
        wanted = Rubric.Evaluator.COMMON if self.rubric_mode == self.RubricMode.COMMON else evaluator
        return self.rubrics.filter(evaluator=wanted).first()

    def needed_rubrics(self):
        if self.rubric_mode == self.RubricMode.COMMON:
            return [Rubric.Evaluator.COMMON] if (self.mentor_evaluates or self.reviewer_evaluates) else []
        needed = []
        if self.mentor_evaluates:
            needed.append(Rubric.Evaluator.MENTOR)
        if self.reviewer_evaluates:
            needed.append(Rubric.Evaluator.REVIEWER)
        return needed


class Rubric(models.Model):
    class Evaluator(models.TextChoices):
        COMMON = "COMMON", "Mentor and Reviewer"
        MENTOR = "MENTOR", "Mentor"
        REVIEWER = "REVIEWER", "Reviewer"

    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="rubrics")
    evaluator = models.CharField(max_length=20, choices=Evaluator.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["review", "evaluator"], name="one_rubric_per_evaluator")]

    def __str__(self):
        return f"{self.review} · {self.get_evaluator_display()} rubric"

    @property
    def total_max(self):
        return sum((s.max_marks * s.weight_pct / 100 for s in self.sections.all()), Decimal("0"))


class RubricSection(models.Model):
    class Kind(models.TextChoices):
        INDIVIDUAL = "INDIVIDUAL", "Individual"
        GROUP = "GROUP", "Group"

    rubric = models.ForeignKey(Rubric, on_delete=models.CASCADE, related_name="sections")
    order = models.PositiveSmallIntegerField()
    code = models.CharField(max_length=20, help_text="Short label, e.g. M1.")
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    weight_pct = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering = ["rubric", "order"]
        constraints = [
            models.UniqueConstraint(fields=["rubric", "order"], name="rubric_section_order_unique"),
            models.CheckConstraint(
                condition=Q(weight_pct__gte=0) & Q(weight_pct__lte=100), name="section_weight_0_100"
            ),
        ]

    def __str__(self):
        return f"{self.code} {self.name}"

    @property
    def max_marks(self):
        return sum((c.max_marks for c in self.criteria.all()), 0)


class RubricCriterion(models.Model):
    section = models.ForeignKey(RubricSection, on_delete=models.CASCADE, related_name="criteria")
    order = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=300)
    max_marks = models.PositiveSmallIntegerField()  # whole numbers, 0 allowed (BR-156..BR-158)

    class Meta:
        ordering = ["section", "order"]
        constraints = [models.UniqueConstraint(fields=["section", "order"], name="criterion_order_unique")]

    def __str__(self):
        return f"{self.name} ({self.max_marks})"


class ReviewDocument(models.Model):
    """Documents students upload for a review (BR-148); missing ones only warn (BR-149)."""

    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="documents")
    order = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=300)
    required = models.BooleanField(default=True)

    class Meta:
        ordering = ["review", "order"]
        constraints = [models.UniqueConstraint(fields=["review", "order"], name="review_document_order_unique")]

    def __str__(self):
        return self.name


class Venue(models.Model):
    name = models.CharField(max_length=200, unique=True)
    capacity = models.PositiveIntegerField(null=True, blank=True)
    active = models.BooleanField(default=True)
    project_room = models.OneToOneField(
        "stock.ProjectRoom", null=True, blank=True, on_delete=models.PROTECT, related_name="review_venue"
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ReviewSession(models.Model):
    """One sitting of a review for one Section; several of its Batches attend (BR-124..BR-130)."""

    class Status(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Scheduled"
        CANCELLED = "CANCELLED", "Cancelled"
        COMPLETED = "COMPLETED", "Completed"

    review = models.ForeignKey(Review, on_delete=models.PROTECT, related_name="sessions")
    offering = models.ForeignKey("batches.SectionOffering", on_delete=models.PROTECT, related_name="review_sessions")
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    venue = models.ForeignKey(Venue, on_delete=models.PROTECT, related_name="sessions")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SCHEDULED)
    batches = models.ManyToManyField("batches.Batch", through="SessionBatch", related_name="review_sessions")

    class Meta:
        ordering = ["date", "start_time"]
        constraints = [
            models.CheckConstraint(condition=Q(end_time__gt=models.F("start_time")), name="session_ends_after_start")
        ]

    def __str__(self):
        return f"{self.review} · {self.offering} · {self.date:%d %b} {self.start_time:%H:%M}"

    @property
    def is_scheduled(self):
        return self.status == self.Status.SCHEDULED


class SessionBatch(models.Model):
    session = models.ForeignKey(ReviewSession, on_delete=models.CASCADE)
    batch = models.ForeignKey("batches.Batch", on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["session", "batch"], name="batch_once_per_session")]

    def __str__(self):
        return f"Batch {self.batch.number} in {self.session}"


class ReviewerAssignment(models.Model):
    """One Reviewer per Batch per review, never the Batch's own Mentor (BR-139..BR-144)."""

    review = models.ForeignKey(Review, on_delete=models.PROTECT, related_name="reviewer_assignments")
    batch = models.ForeignKey("batches.Batch", on_delete=models.PROTECT, related_name="reviewer_assignments")
    reviewer = models.ForeignKey("academics.Faculty", on_delete=models.PROTECT, related_name="reviewer_assignments")
    assigned_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    assigned_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["review", "batch__number"]
        constraints = [models.UniqueConstraint(fields=["review", "batch"], name="one_reviewer_per_batch_review")]

    def __str__(self):
        return f"{self.review} · Batch {self.batch.number} → {self.reviewer.user.full_name}"


class SectionPublication(models.Model):
    """A review published for one Section (decision D-06). The first one fixes the rubric and scoring."""

    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="publications")
    offering = models.ForeignKey(
        "batches.SectionOffering", on_delete=models.PROTECT, related_name="review_publications"
    )
    published_by = models.ForeignKey("accounts.User", null=True, on_delete=models.PROTECT, related_name="+")
    published_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["review", "published_at"]
        constraints = [models.UniqueConstraint(fields=["review", "offering"], name="publish_once_per_section")]

    def __str__(self):
        return f"{self.review} scheduled for {self.offering}"
