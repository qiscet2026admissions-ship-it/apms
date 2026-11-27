"""Milestone/TRL challenges raised by Reviewers (Logical Schema §43–44, BR-195..BR-212)."""

from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.academics.models import Faculty
from apps.projects.models import Project
from apps.reviews.models import Review
from apps.years.models import MilestoneDefinition


class Challenge(models.Model):
    class Status(models.TextChoices):
        UNRESOLVED = "UNRESOLVED", "Unresolved"
        RESOLVED = "RESOLVED", "Resolved"

    review = models.ForeignKey(Review, on_delete=models.PROTECT, related_name="challenges")
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="challenges")
    reviewer = models.ForeignKey(Faculty, on_delete=models.PROTECT, related_name="raised_challenges")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.UNRESOLVED)
    raised_at = models.DateTimeField(default=timezone.now)
    original_milestone = models.ForeignKey(
        MilestoneDefinition,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Mentor's value when the challenge was raised.",
    )
    original_trl = models.PositiveSmallIntegerField()
    resolution_deadline = models.DateTimeField(null=True, blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    final_milestone = models.ForeignKey(
        MilestoneDefinition, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    final_trl = models.PositiveSmallIntegerField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-raised_at"]
        constraints = [
            # One challenge per project per review; once resolved the pair is fixed for that review (BR-203).
            models.UniqueConstraint(fields=["review", "project"], name="one_challenge_per_review"),
            models.CheckConstraint(
                condition=Q(final_trl__isnull=True) | (Q(final_trl__gte=1) & Q(final_trl__lte=9)),
                name="challenge_final_trl_1_to_9",
            ),
        ]

    def __str__(self):
        return f"{self.review} · {self.project.batch}"

    @property
    def is_open(self):
        return self.status == self.Status.UNRESOLVED

    def current(self, side):
        return self.proposals.filter(side=side, active=True).select_related("milestone", "faculty__user").first()


class Proposal(models.Model):
    """A Mentor's or Reviewer's proposed pair. One active per side; history is kept (BR-196, BR-200)."""

    class Side(models.TextChoices):
        MENTOR = "MENTOR", "Mentor"
        REVIEWER = "REVIEWER", "Reviewer"

    challenge = models.ForeignKey(Challenge, on_delete=models.CASCADE, related_name="proposals")
    side = models.CharField(max_length=20, choices=Side.choices)
    faculty = models.ForeignKey(Faculty, on_delete=models.PROTECT, related_name="+")
    milestone = models.ForeignKey(
        MilestoneDefinition,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Highest approved milestone; empty means none.",
    )
    trl = models.PositiveSmallIntegerField()
    proposed_at = models.DateTimeField(default=timezone.now)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["proposed_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["challenge", "side"], condition=Q(active=True), name="one_active_proposal_per_side"
            ),
            models.CheckConstraint(condition=Q(trl__gte=1) & Q(trl__lte=9), name="proposal_trl_1_to_9"),
        ]

    def __str__(self):
        return f"{self.get_side_display()}: {self.label}"

    @property
    def pair(self):
        return (self.milestone_id, self.trl)

    @property
    def label(self):
        return f"{f'M{self.milestone.sequence_no}' if self.milestone else 'None'} · TRL {self.trl}"
