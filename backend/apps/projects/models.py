"""Projects, problem definition changes, milestone progress and extensions (Logical Schema §20–24)."""

from django.conf import settings
from django.core.validators import URLValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Faculty
from apps.batches.models import Batch
from apps.years.models import MilestoneDefinition

DEFINITION_FIELDS = {
    "title": "Problem title",
    "description": "Problem description",
    "abstract": "Abstract",
    "objectives": "Objectives",
    "scope": "Scope",
}


PROFILE_FIELDS = [
    "domain",
    "project_type",
    "technologies",
    "keywords",
    "repository_url",
    "demo_url",
    "industry_partner",
]


class Project(models.Model):
    class ProjectType(models.TextChoices):
        APPLICATION = "APPLICATION", "Application"
        RESEARCH = "RESEARCH", "Research"
        PRODUCT = "PRODUCT", "Product / Prototype"
        HARDWARE = "HARDWARE", "Hardware"
        INDUSTRY = "INDUSTRY", "Industry-sponsored"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        FINAL_SUBMISSION = "FINAL_SUBMISSION", "Final Submission"
        COMPLETED = "COMPLETED", "Completed"
        INCOMPLETE = "INCOMPLETE", "Incomplete"

    CLOSED_STATUSES = (Status.COMPLETED, Status.INCOMPLETE)

    batch = models.OneToOneField(Batch, on_delete=models.PROTECT, related_name="project")
    title = models.CharField("problem title", max_length=500, blank=True)
    description = models.TextField("problem description", blank=True)
    abstract = models.TextField(blank=True)
    domain = models.ForeignKey(
        "academics.ProjectDomain", null=True, blank=True, on_delete=models.PROTECT, related_name="projects"
    )
    project_type = models.CharField(max_length=30, choices=ProjectType.choices, blank=True)
    technologies = models.CharField(max_length=500, blank=True)
    keywords = models.CharField(max_length=300, blank=True)
    repository_url = models.URLField(blank=True, validators=[URLValidator(schemes=["http", "https"])])
    demo_url = models.URLField(blank=True, validators=[URLValidator(schemes=["http", "https"])])
    industry_partner = models.CharField(max_length=200, blank=True)
    objectives = models.TextField(blank=True)
    scope = models.TextField(blank=True)
    current_trl = models.PositiveSmallIntegerField(default=1)
    trl_updated_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.ACTIVE)
    completed_at = models.DateTimeField(null=True, blank=True)
    milestone_clock_origin = models.DateField(null=True, blank=True)
    milestone_clock_anchor_sequence = models.PositiveIntegerField(null=True, blank=True)
    milestone_clock_anchor_offset = models.IntegerField(null=True, blank=True)

    class Meta:
        ordering = ["batch__offering", "batch__number"]
        constraints = [
            models.CheckConstraint(condition=Q(current_trl__gte=1) & Q(current_trl__lte=9), name="trl_between_1_and_9"),
        ]

    def __str__(self):
        return f"{self.batch}{f' · {self.title}' if self.title else ''}"

    @property
    def semester(self):
        return self.batch.offering.semester

    @property
    def is_completed(self):
        return self.status == self.Status.COMPLETED

    @property
    def is_closed(self):
        return self.status in self.CLOSED_STATUSES


class DefinitionChange(models.Model):
    """A proposed or direct change to one problem-definition field, kept as history (BR-80..BR-83)."""

    class Decision(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="definition_changes")
    field_name = models.CharField(max_length=50, choices=list(DEFINITION_FIELDS.items()))
    previous_value = models.TextField(blank=True)
    proposed_value = models.TextField()
    proposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    proposed_at = models.DateTimeField(default=timezone.now)
    decision = models.CharField(max_length=20, choices=Decision.choices, default=Decision.PENDING)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decision_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-proposed_at", "-id"]

    def __str__(self):
        return f"{self.get_field_name_display()} ({self.get_decision_display()})"


class MilestoneProgress(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="milestones")
    definition = models.ForeignKey(MilestoneDefinition, on_delete=models.PROTECT, related_name="progress")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    effective_deadline = models.DateTimeField()
    student_note = models.TextField(blank=True)
    approved_by = models.ForeignKey(Faculty, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    mentor_guidance = models.TextField(blank=True)
    submissions_suspended = models.BooleanField(default=False)
    suspended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["project", "definition__sequence_no"]
        constraints = [models.UniqueConstraint(fields=["project", "definition"], name="one_progress_per_milestone")]

    def __str__(self):
        return f"{self.project.batch} · M{self.definition.sequence_no}"

    @property
    def is_approved(self):
        return self.status == self.Status.APPROVED

    @property
    def is_overdue(self):
        """Derived, never stored (decision D-03)."""
        return not self.is_approved and self.effective_deadline < timezone.now()

    @property
    def approved_late(self):
        return self.is_approved and self.approved_at and self.approved_at > self.effective_deadline


class MilestoneClockFrame(models.Model):
    """A project schedule restart and the origin it replaced."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="milestone_clock_frames")
    origin_date = models.DateField()
    anchor_sequence = models.PositiveIntegerField()
    anchor_offset_days = models.IntegerField()
    previous_origin_date = models.DateField(null=True, blank=True)
    previous_anchor_sequence = models.PositiveIntegerField(null=True, blank=True)
    previous_anchor_offset_days = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"Project {self.project_id} clock restart at M{self.anchor_sequence}"


class MilestoneClockFrameRow(models.Model):
    frame = models.ForeignKey(MilestoneClockFrame, on_delete=models.CASCADE, related_name="rows")
    progress = models.ForeignKey(MilestoneProgress, on_delete=models.CASCADE, related_name="clock_frame_rows")
    previous_effective_deadline = models.DateTimeField()
    written_effective_deadline = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["frame", "progress"], name="one_progress_per_clock_frame")]

    def __str__(self):
        return f"Clock frame {self.frame_id} milestone progress {self.progress_id}"


class DeadlineExtension(models.Model):
    """Head extends a milestone deadline for one project or, with project empty, for everyone (BR-97)."""

    definition = models.ForeignKey(MilestoneDefinition, on_delete=models.PROTECT, related_name="extensions")
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.PROTECT, related_name="extensions")
    new_deadline = models.DateTimeField()
    set_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    set_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-set_at", "-id"]

    def __str__(self):
        return f"M{self.definition.sequence_no} → {self.new_deadline:%d %b %Y}"


class ProgressLogQuerySet(models.QuerySet):
    def visible(self):
        return self.filter(withdrawn_at__isnull=True)


class ProgressLog(models.Model):
    """Project-hour entry by the Mentor; the entry itself is evidence of the meeting (BR-106..BR-110)."""

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="progress_logs")
    mentor = models.ForeignKey(Faculty, on_delete=models.PROTECT, related_name="+")
    work_completed = models.TextField()
    pending_work = models.TextField()
    issues_blockers = models.TextField(blank=True)
    next_action = models.TextField(blank=True)
    milestones = models.ManyToManyField(MilestoneProgress, blank=True, related_name="project_hours")
    reviews = models.ManyToManyField("reviews.Review", blank=True, related_name="project_hours")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    # One form submission makes one entry: a repeated Save & next returns the entry it already made.
    client_token = models.CharField(max_length=40, null=True, blank=True, unique=True, editable=False)

    objects = ProgressLogQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.project.batch} · {self.created_at:%d %b %Y}"

    def get_absolute_url(self):
        return f"{reverse('projects:detail', args=[self.project_id])}?tab=progress#project-hour-{self.pk}"

    @property
    def was_edited(self):
        return (self.updated_at - self.created_at).total_seconds() > 60


class ProgressAttendance(models.Model):
    """Who was at this project hour. Stored with the entry, not recomputed from later membership."""

    log = models.ForeignKey(ProgressLog, on_delete=models.CASCADE, related_name="attendance")
    student = models.ForeignKey("academics.Student", on_delete=models.PROTECT, related_name="+")
    present = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["log", "student"], name="progress_attendance_one_student")]

    def __str__(self):
        state = "present" if self.present else "absent"
        return f"{self.student} {state} on {self.log_id}"


class ProgressComment(models.Model):
    log = models.ForeignKey(ProgressLog, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    text = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.author} on {self.log}"

    @property
    def was_edited(self):
        return (self.updated_at - self.created_at).total_seconds() > 60


class DiscussionPost(models.Model):
    """Batch–Mentor discussion. Posts are never edited or deleted (BR-117..BR-120)."""

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="discussion")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    text = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.author} · {self.created_at:%d %b %H:%M}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Discussion posts cannot be edited.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Discussion posts cannot be deleted.")


from .deliverable_models import (  # noqa: E402,F401
    ActionReceipt,
    DeliverableConflict,
    DeliverableDraft,
    DeliverableDraftItem,
    DeliverableItemOutcome,
    DeliverableSubmission,
    DeliverableSubmissionItem,
    EvidenceUse,
    MentorReviewDraft,
    MentorReviewDraftItem,
    MilestoneDecision,
    ReviewSession,
    ReviewSessionMark,
    WorkspacePlace,
)
from .problem_models import (  # noqa: E402,F401
    ProblemDraft,
    ProblemDraftConflict,
    ProblemDraftSection,
    ProblemSubmission,
    ProblemVersion,
)
from .similarity_models import SimilarityPair, SimilarityText  # noqa: E402,F401
from .workspace_models import (  # noqa: E402,F401
    WorkspaceAnswer,
    WorkspaceFile,
    WorkspaceKeptText,
    WorkspaceQuestion,
    WorkspaceRead,
    WorkspaceSection,
    WorkspaceTodo,
    WorkspaceUpdate,
)
