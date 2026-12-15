"""Shared milestone evidence: drafts, formal versions, reviews and reuse.

Imported from models.py so Django registers these with the projects app.
Foreign keys use strings because this module loads while models.py is still importing.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class DeliverableDraft(models.Model):
    """The Batch's shared working copy for one milestone."""

    progress = models.OneToOneField("projects.MilestoneProgress", on_delete=models.CASCADE, related_name="draft")
    revision = models.PositiveIntegerField(default=1)
    configuration_revision = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"Draft for {self.progress_id}"


class DeliverableDraftItem(models.Model):
    draft = models.ForeignKey(DeliverableDraft, on_delete=models.CASCADE, related_name="items")
    requirement = models.ForeignKey(
        "years.DeliverableRequirement", on_delete=models.PROTECT, related_name="draft_items"
    )
    revision = models.PositiveIntegerField(default=0)
    contributor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    contributed_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)
    file = models.ForeignKey("files.FileRecord", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    url = models.URLField(blank=True)
    carried_item = models.ForeignKey(
        "projects.DeliverableSubmissionItem", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["draft", "requirement"], name="one_draft_item_per_requirement"),
        ]

    def __str__(self):
        return f"Draft item {self.requirement_id}"


class DeliverableConflict(models.Model):
    """A second edit of the same draft item, kept until the Batch chooses one."""

    item = models.ForeignKey(DeliverableDraftItem, on_delete=models.CASCADE, related_name="conflicts")
    contributor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    contributed_at = models.DateTimeField(default=timezone.now)
    note = models.TextField(blank=True)
    file = models.ForeignKey("files.FileRecord", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    url = models.URLField(blank=True)

    class Meta:
        ordering = ["contributed_at", "id"]

    def __str__(self):
        return f"Competing edit on {self.item_id}"


class DeliverableSubmission(models.Model):
    progress = models.ForeignKey("projects.MilestoneProgress", on_delete=models.PROTECT, related_name="submissions")
    version_no = models.PositiveIntegerField()
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    submitted_at = models.DateTimeField(default=timezone.now)
    effective_deadline = models.DateTimeField()
    on_time = models.BooleanField()
    is_first_complete = models.BooleanField(default=False)
    paused_seconds = models.PositiveIntegerField(default=0)
    configuration_revision = models.PositiveIntegerField()
    snapshot = models.JSONField(default=list)
    request_key = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["progress", "version_no"]
        constraints = [
            models.UniqueConstraint(fields=["progress", "version_no"], name="deliverable_version_unique"),
            models.UniqueConstraint(
                fields=["progress", "request_key"],
                condition=~Q(request_key=""),
                name="one_deliverable_submit_per_request",
            ),
        ]
        indexes = [models.Index(fields=["submitted_at"])]

    def __str__(self):
        return f"{self.progress_id} V{self.version_no}"


class DeliverableSubmissionItem(models.Model):
    submission = models.ForeignKey(DeliverableSubmission, on_delete=models.CASCADE, related_name="items")
    requirement = models.ForeignKey(
        "years.DeliverableRequirement", on_delete=models.PROTECT, related_name="submission_items"
    )
    name = models.CharField(max_length=300)
    instructions = models.TextField(blank=True)
    kind = models.CharField(max_length=10)
    required = models.BooleanField(default=True)
    sequence_no = models.PositiveIntegerField()
    contributor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    contributed_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)
    file = models.ForeignKey("files.FileRecord", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    url = models.URLField(blank=True)

    class Meta:
        ordering = ["sequence_no", "id"]
        constraints = [
            models.UniqueConstraint(fields=["submission", "requirement"], name="one_item_per_submitted_requirement"),
        ]

    def __str__(self):
        return self.name


class DeliverableItemOutcome(models.Model):
    class Outcome(models.TextChoices):
        ACCEPTED = "ACCEPTED", "Accepted"
        CORRECTION = "CORRECTION", "Correction required"

    item = models.ForeignKey(DeliverableSubmissionItem, on_delete=models.CASCADE, related_name="outcomes")
    outcome = models.CharField(max_length=20, choices=Outcome.choices)
    feedback = models.TextField(blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.item_id} {self.outcome}"


class MilestoneDecision(models.Model):
    class Kind(models.TextChoices):
        APPROVE = "APPROVE", "Approved"
        RETURN = "RETURN", "Changes requested"
        EXCEPTION = "EXCEPTION", "Approved with exception"
        REVOKE = "REVOKE", "Revoked"

    progress = models.ForeignKey(
        "projects.MilestoneProgress", on_delete=models.CASCADE, related_name="milestone_decisions"
    )
    submission = models.ForeignKey(
        DeliverableSubmission, null=True, blank=True, on_delete=models.PROTECT, related_name="decisions"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason = models.TextField(blank=True)
    missing = models.JSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now)
    request_key = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["progress", "request_key"],
                condition=~Q(request_key=""),
                name="one_milestone_decision_per_request",
            ),
        ]

    def __str__(self):
        return f"{self.kind} on {self.progress_id}"


class MentorReviewDraft(models.Model):
    """Private item decisions. The Batch sees them only after an explicit return or approval."""

    submission = models.ForeignKey(DeliverableSubmission, on_delete=models.CASCADE, related_name="review_drafts")
    mentor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    current_requirement = models.ForeignKey(
        "years.DeliverableRequirement", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["submission", "mentor"], name="one_private_review_per_mentor"),
        ]

    def __str__(self):
        return f"Review draft {self.submission_id}"


class MentorReviewDraftItem(models.Model):
    draft = models.ForeignKey(MentorReviewDraft, on_delete=models.CASCADE, related_name="items")
    requirement = models.ForeignKey("years.DeliverableRequirement", on_delete=models.PROTECT, related_name="+")
    outcome = models.CharField(max_length=20, blank=True)
    feedback = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["draft", "requirement"], name="one_private_outcome_per_item"),
        ]

    def __str__(self):
        return f"Private mark {self.requirement_id}"


class WorkspacePlace(models.Model):
    class Kind(models.TextChoices):
        PROJECT = "PROJECT", "Project"
        INBOX = "INBOX", "Inbox"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="workspace_places")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    project = models.ForeignKey("projects.Project", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    semester = models.ForeignKey(
        "years.SemesterProject", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    progress = models.ForeignKey(
        "projects.MilestoneProgress", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    requirement = models.ForeignKey(
        "years.DeliverableRequirement", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    seen_submission = models.ForeignKey(
        DeliverableSubmission, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    seen_decision = models.ForeignKey(
        MilestoneDecision, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    section_filter = models.PositiveIntegerField(null=True, blank=True)
    definition_filter = models.PositiveIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "project"], condition=Q(project__isnull=False), name="one_workspace_per_project"
            ),
            models.UniqueConstraint(fields=["user", "semester"], condition=Q(kind="INBOX"), name="one_inbox_workspace"),
        ]

    def __str__(self):
        return f"{self.kind} place for {self.user_id}"


class ReviewSession(models.Model):
    mentor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="review_sessions")
    semester = models.ForeignKey("years.SemesterProject", on_delete=models.PROTECT, related_name="review_sessions")
    started_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at", "-id"]

    def __str__(self):
        return f"Review session {self.pk}"


class ReviewSessionMark(models.Model):
    class State(models.TextChoices):
        SKIPPED = "SKIPPED", "Skipped"
        APPROVED = "APPROVED", "Approved"
        RETURNED = "RETURNED", "Returned"

    session = models.ForeignKey(ReviewSession, on_delete=models.CASCADE, related_name="marks")
    submission = models.ForeignKey(DeliverableSubmission, on_delete=models.PROTECT, related_name="session_marks")
    state = models.CharField(max_length=20, choices=State.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "submission"], name="one_session_mark_per_submission"),
        ]

    def __str__(self):
        return f"{self.state} mark {self.submission_id}"


class EvidenceUse(models.Model):
    """An approved deliverable file reused without copying its bytes."""

    class Target(models.TextChoices):
        REVIEW = "REVIEW", "Review"
        FINAL = "FINAL", "Final submission"
        CHALLENGE = "CHALLENGE", "Challenge"

    source = models.ForeignKey(DeliverableSubmissionItem, on_delete=models.PROTECT, related_name="uses")
    file = models.ForeignKey("files.FileRecord", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    target = models.CharField(max_length=20, choices=Target.choices)
    review_version = models.ForeignKey(
        "evaluations.SubmissionVersion", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    final_file = models.ForeignKey(
        "submissions.FinalFile", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    challenge = models.ForeignKey(
        "disputes.Challenge", null=True, blank=True, on_delete=models.PROTECT, related_name="evidence"
    )
    selected_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    selected_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.target} reuse of {self.file_id}"


class ActionReceipt(models.Model):
    """A finished draft save, so a retry does not store the file again."""

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    request_key = models.CharField(max_length=64)
    item = models.ForeignKey(DeliverableDraftItem, on_delete=models.CASCADE, related_name="receipts")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["actor", "request_key"], name="one_draft_receipt_per_request"),
        ]

    def __str__(self):
        return f"Receipt {self.request_key}"
