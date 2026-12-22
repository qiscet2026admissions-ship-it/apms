"""Review submissions and evaluations (Logical Schema §37–42)."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.academics.models import Faculty
from apps.batches.models import Batch, BatchMember
from apps.files.models import FileVersion
from apps.reviews.models import Review, ReviewDocument, Rubric, RubricCriterion


class ReviewSubmission(models.Model):
    """One required/optional document of one Batch for one review; its files are versioned (BR-150, BR-151)."""

    review = models.ForeignKey(Review, on_delete=models.PROTECT, related_name="submissions")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="review_submissions")
    document = models.ForeignKey(ReviewDocument, on_delete=models.PROTECT, related_name="submissions")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["review", "batch", "document"], name="one_submission_per_doc")]

    def __str__(self):
        return f"{self.review} · Batch {self.batch.number} · {self.document}"

    @property
    def current(self):
        return self.versions.order_by("-version_no").select_related("file", "uploaded_by").first()


class SubmissionVersion(FileVersion):
    submission = models.ForeignKey(ReviewSubmission, on_delete=models.PROTECT, related_name="versions")

    class Meta(FileVersion.Meta):
        constraints = [models.UniqueConstraint(fields=["submission", "version_no"], name="submission_version_unique")]

    def __str__(self):
        return f"{self.submission} v{self.version_no}"


class Evaluation(models.Model):
    class Kind(models.TextChoices):
        MENTOR = "MENTOR", "Mentor"
        REVIEWER = "REVIEWER", "Reviewer"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "In progress"
        SUBMITTED = "SUBMITTED", "Submitted"
        REOPENED = "REOPENED", "Reopened"

    review = models.ForeignKey(Review, on_delete=models.PROTECT, related_name="evaluations")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="evaluations")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    rubric = models.ForeignKey(Rubric, on_delete=models.PROTECT, related_name="evaluations")
    evaluator = models.ForeignKey(Faculty, on_delete=models.PROTECT, related_name="evaluations")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    remarks = models.TextField(blank=True)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    reopened_until = models.DateTimeField(null=True, blank=True, help_text="Correction deadline after a reopen.")
    roster = models.ManyToManyField(
        "batches.BatchMember",
        blank=True,
        related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["review", "batch__number", "kind"]
        constraints = [models.UniqueConstraint(fields=["review", "batch", "kind"], name="one_evaluation_per_kind")]

    def __str__(self):
        return f"{self.review} · Batch {self.batch.number} · {self.get_kind_display()}"

    @property
    def is_locked(self):
        return self.status == self.Status.SUBMITTED

    @property
    def scale_max(self):
        return self.review.mentor_score_max if self.kind == self.Kind.MENTOR else self.review.reviewer_score_max


class EvaluationMark(models.Model):
    """A whole-number mark. Group criteria have no member; Individual criteria have one per student."""

    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name="marks")
    criterion = models.ForeignKey(RubricCriterion, on_delete=models.PROTECT, related_name="+")
    member = models.ForeignKey(BatchMember, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    score = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["evaluation", "criterion", "member"],
                name="one_mark_per_student",
                condition=Q(member__isnull=False),
            ),
            models.UniqueConstraint(
                fields=["evaluation", "criterion"], name="one_group_mark", condition=Q(member__isnull=True)
            ),
        ]

    def __str__(self):
        return f"{self.criterion.name}: {self.score}"


class ReviewSeat(models.Model):
    """The Batch that assesses this student for one review after an Admin move.

    Absent when the student's current Batch assesses that review.
    """

    review = models.ForeignKey(Review, on_delete=models.PROTECT, related_name="seats")
    student = models.ForeignKey("academics.Student", on_delete=models.PROTECT, related_name="review_seats")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="review_seats")
    member = models.ForeignKey(BatchMember, on_delete=models.PROTECT, related_name="review_seats")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["review", "student"], name="one_review_seat_per_student"),
        ]

    def __str__(self):
        return f"{self.student.roll_number} · {self.review} · Batch {self.batch.number}"


class Absence(models.Model):
    """A student marked AB in one evaluation: Individual criteria are not marked (BR-167..BR-170)."""

    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name="absences")
    member = models.ForeignKey(BatchMember, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["evaluation", "member"], name="one_absence_per_student")]

    def __str__(self):
        return f"AB {self.member}"


class EvaluatedFile(models.Model):
    """The exact file version an evaluation assessed, recorded at submission (BR-152)."""

    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name="evaluated_files")
    submission = models.ForeignKey(ReviewSubmission, on_delete=models.PROTECT, related_name="+")
    version = models.ForeignKey(SubmissionVersion, on_delete=models.PROTECT, related_name="+")
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["evaluation", "submission"], name="one_snapshot_per_doc")]

    def __str__(self):
        return f"{self.evaluation} ← {self.version}"
