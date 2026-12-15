"""Final project submission (Logical Schema §50–51, BR-249..BR-258)."""

from django.conf import settings
from django.db import models

from apps.academics.models import Faculty
from apps.files.models import FileRecord
from apps.projects.models import Project
from apps.years.models import ChecklistItem


class FinalSubmission(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Not submitted"
        SUBMITTED = "SUBMITTED", "Submitted"
        RETURNED = "RETURNED", "Returned"
        RESUBMITTED = "RESUBMITTED", "Resubmitted"
        APPROVED = "APPROVED", "Approved"

    project = models.OneToOneField(Project, on_delete=models.PROTECT, related_name="final_submission")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    is_late = models.BooleanField(default=False)
    mentor_comment = models.TextField(blank=True)
    closing_note = models.TextField(blank=True)
    approved_by = models.ForeignKey(Faculty, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Final submission · {self.project.batch}"

    @property
    def awaiting_mentor(self):
        return self.status in (self.Status.SUBMITTED, self.Status.RESUBMITTED)

    @property
    def editable_by_students(self):
        return self.status in (self.Status.DRAFT, self.Status.RETURNED)


class FinalFile(models.Model):
    """The current file for one checklist item."""

    submission = models.ForeignKey(FinalSubmission, on_delete=models.CASCADE, related_name="files")
    item = models.ForeignKey(ChecklistItem, on_delete=models.PROTECT, related_name="final_files")
    file = models.ForeignKey(FileRecord, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["submission", "item"], name="one_final_file_per_item")]

    def __str__(self):
        return f"{self.item}: {self.file}"


class PreviousFinalFile(models.Model):
    item_file = models.ForeignKey(FinalFile, on_delete=models.PROTECT, related_name="previous_files")
    file = models.ForeignKey(FileRecord, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-pk"]

    def __str__(self):
        return f"{self.item_file.item}: {self.file}"
