"""The Workspace: sections with their questions, answers and tasks, and one stream of what a Batch and its
Mentor write."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class WorkspaceSection(models.Model):
    """A shared section of the Head (no project), or one Batch's own."""

    semester = models.ForeignKey("years.SemesterProject", on_delete=models.CASCADE, related_name="workspace_sections")
    project = models.ForeignKey(
        "projects.Project", on_delete=models.PROTECT, related_name="workspace_sections", blank=True, null=True
    )
    title = models.CharField(max_length=120)
    milestone = models.ForeignKey("years.MilestoneDefinition", null=True, blank=True, on_delete=models.SET_NULL)
    revision = models.PositiveIntegerField(default=1)  # of the name, the milestone and the questions
    suggested_by = models.ForeignKey(  # a member proposed it; the Mentor has not added it yet
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    removed_at = models.DateTimeField(null=True, blank=True)  # a Batch that wrote in it still has it
    # A shared section can be closed for one batch and active for another. Editing is unchanged.
    closed_for = models.ManyToManyField("projects.Project", blank=True, related_name="closed_workspace_sections")

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.title


class WorkspaceQuestion(models.Model):
    """One guiding question of a section, or the Mentor's extra one for a single Batch."""

    section = models.ForeignKey(WorkspaceSection, on_delete=models.CASCADE, related_name="questions")
    project = models.ForeignKey(
        "projects.Project", null=True, blank=True, on_delete=models.CASCADE, related_name="workspace_questions"
    )
    text = models.TextField()
    position = models.PositiveSmallIntegerField(default=0)
    removed_at = models.DateTimeField(null=True, blank=True)  # a Batch that answered it still sees it

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return self.text


class WorkspaceAnswer(models.Model):
    """What a Batch has under one question now, or in the section's box for other notes."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="workspace_answers")
    section = models.ForeignKey(WorkspaceSection, on_delete=models.PROTECT, related_name="answers")
    question = models.ForeignKey(WorkspaceQuestion, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    text = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=0)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["project", "question"], condition=Q(question__isnull=False), name="one_answer_per_question"
            ),
            models.UniqueConstraint(
                fields=["project", "section"], condition=Q(question=None), name="one_notes_box_per_section"
            ),
        ]

    def __str__(self):
        return f"{self.section} · {self.project_id}"


class WorkspaceKeptText(models.Model):
    """The second text of a box two members changed at once. It waits for the Batch to choose (BR-359)."""

    answer = models.ForeignKey(WorkspaceAnswer, on_delete=models.CASCADE, related_name="kept")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    text = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["answer", "author"], name="one_kept_text_per_writer")]

    def __str__(self):
        return f"{self.author} · {self.answer_id}"


class WorkspaceTodo(models.Model):
    """A task in one section, assigned in Project Hour or created in the Workspace."""

    project = models.ForeignKey("projects.Project", on_delete=models.PROTECT, related_name="todos")
    section = models.ForeignKey(WorkspaceSection, on_delete=models.PROTECT, related_name="todos")
    hour = models.ForeignKey(  # the Project Hour that gave it
        "projects.ProgressLog", null=True, blank=True, on_delete=models.PROTECT, related_name="todos"
    )
    text = models.TextField()
    each_student = models.BooleanField(default=False)
    by_mentor = models.BooleanField(default=False)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    # Stored when it is finished, so a student who joins later does not open it again.
    finished_at = models.DateTimeField(null=True, blank=True)
    finished_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.text


class WorkspaceUpdate(models.Model):
    """Everything the Batch and its Mentor write in the Workspace, in the order it was written."""

    class Kind(models.TextChoices):
        SAVE = "SAVE", "Section changed"
        NOTE = "NOTE", "Work done"
        DONE = "DONE", "Submitted"
        CONFIRM = "CONFIRM", "Confirmed"
        RETURN = "RETURN", "Needs changes"
        ASK = "ASK", "Question"
        REPLY = "REPLY", "Reply"

    project = models.ForeignKey("projects.Project", on_delete=models.PROTECT, related_name="workspace_updates")
    section = models.ForeignKey(
        WorkspaceSection, null=True, blank=True, on_delete=models.PROTECT, related_name="updates"
    )
    todo = models.ForeignKey(WorkspaceTodo, null=True, blank=True, on_delete=models.PROTECT, related_name="entries")
    parent = models.ForeignKey(  # the entry a reply is about
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="replies"
    )
    hour = models.ForeignKey(  # the Project Hour that took it up; from then on it is part of the record
        "projects.ProgressLog", null=True, blank=True, on_delete=models.PROTECT, related_name="work"
    )
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    text = models.TextField(blank=True)
    # A section change: {"texts": [{"question", "title", "old", "new"}], "removed": [file names]}
    changes = models.JSONField(default=dict, blank=True)
    files = models.ManyToManyField(
        "files.FileRecord", through="WorkspaceFile", related_name="workspace_updates", blank=True
    )
    created_at = models.DateTimeField(default=timezone.now)
    edited_at = models.DateTimeField(null=True, blank=True)
    reopened_at = models.DateTimeField(null=True, blank=True)  # the Mentor asked for this finished to-do again
    request_key = models.CharField(max_length=40, blank=True)  # a form sent twice makes one entry

    class Meta:
        ordering = ["-pk"]
        indexes = [models.Index(fields=["project", "section", "kind", "id"])]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "request_key"], condition=~Q(request_key=""), name="one_workspace_entry_per_request"
            )
        ]

    def __str__(self):
        return f"{self.get_kind_display()} · {self.project_id}"


class WorkspaceFile(models.Model):
    """A file and the entry that brought it. Taken out of its section later, it stays in the entry."""

    update = models.ForeignKey(WorkspaceUpdate, on_delete=models.CASCADE, related_name="+")
    file = models.ForeignKey("files.FileRecord", on_delete=models.CASCADE, related_name="+")
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["update", "file"], name="one_workspace_file_per_entry")]

    def __str__(self):
        return f"{self.file_id} in {self.update_id}"


class WorkspaceRead(models.Model):
    """How far one Mentor has read a Batch's work, and how far a page has shown it to them."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="workspace_reads")
    mentor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    last = models.PositiveBigIntegerField(null=True, blank=True)  # the newest entry read
    read_at = models.DateTimeField(null=True, blank=True)
    shown = models.PositiveBigIntegerField(default=0)  # entries up to here no longer change (BR-359)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "mentor"], name="one_workspace_read_per_mentor")]

    def __str__(self):
        return f"{self.mentor} read {self.project_id} to {self.last}"
