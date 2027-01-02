"""The Batch's shared problem-definition draft, the versions it sends to the Mentor, and their history.

The approved definition stays on Project (title, description, objectives, abstract, scope); these records hold the
work around it. Imported from models.py so Django registers them with the projects app.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class ProblemDraft(models.Model):
    """The Batch's one shared working copy. Every member writes it; the Batch Leader sends it to the Mentor."""

    class State(models.TextChoices):
        EDITING = "EDITING", "Editing"
        SENT = "SENT", "With the Mentor"
        CLOSED = "CLOSED", "Closed"

    project = models.OneToOneField("projects.Project", on_delete=models.CASCADE, related_name="problem_draft")
    state = models.CharField(max_length=20, choices=State.choices, default=State.EDITING)
    revision = models.PositiveIntegerField(default=0)  # every saved change, restore, send and reopen moves it on
    basis = models.JSONField(default=dict, blank=True)  # the approved text when this draft opened
    updated_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Problem draft for {self.project_id}"


class ProblemDraftSection(models.Model):
    draft = models.ForeignKey(ProblemDraft, on_delete=models.CASCADE, related_name="sections")
    key = models.CharField(max_length=20)
    text = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=0)
    contributor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    contributed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["draft", "key"], name="one_problem_draft_section_per_key")]

    def __str__(self):
        return f"{self.key} in draft {self.draft_id}"


class ProblemDraftConflict(models.Model):
    """A teammate's text for a section someone else saved first. Kept until the Batch chooses one."""

    section = models.ForeignKey(ProblemDraftSection, on_delete=models.CASCADE, related_name="conflicts")
    contributor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    contributed_at = models.DateTimeField(default=timezone.now)
    text = models.TextField(blank=True)

    class Meta:
        ordering = ["contributed_at", "id"]

    def __str__(self):
        return f"Competing {self.section.key} on draft {self.section.draft_id}"


class ProblemSubmission(models.Model):
    """One version sent to the Mentor. The Mentor approves or returns it as a whole document."""

    class State(models.TextChoices):
        AWAITING = "AWAITING", "Awaiting review"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"
        RETURNED = "RETURNED", "Returned for revision"
        APPROVED = "APPROVED", "Approved"

    project = models.ForeignKey("projects.Project", on_delete=models.PROTECT, related_name="problem_submissions")
    number = models.PositiveIntegerField()
    text = models.JSONField(default=dict)  # the document as sent
    basis = models.JSONField(default=dict, blank=True)  # the approved document when it was sent
    # Field proposals made before whole-document review could offer two texts for one section; the Mentor picks one.
    choices = models.JSONField(default=dict, blank=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    submitted_at = models.DateTimeField(default=timezone.now)
    state = models.CharField(max_length=20, choices=State.choices, default=State.AWAITING)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    feedback = models.TextField(blank=True)  # the Mentor's overall feedback, kept with the version it was about
    final = models.JSONField(default=dict, blank=True)  # the approved document, with any Mentor edits
    request_key = models.CharField(max_length=64, blank=True)
    close_key = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["project", "number"]
        constraints = [
            models.UniqueConstraint(fields=["project", "number"], name="problem_submission_number_unique"),
            models.UniqueConstraint(
                fields=["project"], condition=Q(state="AWAITING"), name="one_problem_submission_awaiting"
            ),
            models.UniqueConstraint(
                fields=["project", "request_key"],
                condition=~Q(request_key=""),
                name="one_problem_submission_per_request",
            ),
        ]
        indexes = [models.Index(fields=["state", "submitted_at"])]

    def __str__(self):
        return f"Problem V{self.number} of {self.project_id} ({self.state})"

    @property
    def is_awaiting(self):
        return self.state == self.State.AWAITING


class ProblemVersion(models.Model):
    """One entry in the problem definition's history, with the whole document as it then stood.

    Saves by one person close together extend one Edited entry, so the history lists sittings, not keystrokes.
    """

    class Kind(models.TextChoices):
        EDIT = "EDIT", "Edited"
        RESTORE = "RESTORE", "Earlier version restored"
        SUBMIT = "SUBMIT", "Sent to the Mentor"
        WITHDRAW = "WITHDRAW", "Withdrawn"
        RETURN = "RETURN", "Returned for revision"
        APPROVE = "APPROVE", "Approved"
        DEFINE = "DEFINE", "Edited by the Mentor"
        REQUEST = "REQUEST", "Revision requested"

    DRAFT_KINDS = (Kind.EDIT, Kind.RESTORE)  # the Batch's own work in progress: only its members see these

    project = models.ForeignKey("projects.Project", on_delete=models.PROTECT, related_name="problem_versions")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    feedback = models.TextField(blank=True)  # revision requests have no submission to hold the feedback
    text = models.JSONField(default=dict)
    sections = models.JSONField(default=list, blank=True)  # the sections this entry changed
    mentor_sections = models.JSONField(default=list, blank=True)  # on approval: the sections the Mentor rewrote
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)
    submission = models.ForeignKey(
        ProblemSubmission, null=True, blank=True, on_delete=models.PROTECT, related_name="history"
    )
    restored_from = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-updated_at", "-id"]
        indexes = [models.Index(fields=["project", "updated_at"])]

    def __str__(self):
        return f"{self.get_kind_display()} · {self.project_id}"
