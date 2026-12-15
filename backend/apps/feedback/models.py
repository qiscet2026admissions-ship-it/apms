from django.conf import settings
from django.db import models
from django.utils import timezone


class Report(models.Model):
    class Kind(models.TextChoices):
        BUG = "BUG", "Bug"
        SUGGESTION = "SUGGESTION", "Suggestion"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        ACKNOWLEDGED = "ACKNOWLEDGED", "Acknowledged"
        NEEDS_INFO = "NEEDS_INFO", "Needs information"
        ACCEPTED = "ACCEPTED", "Accepted"
        DONE = "DONE", "Done"
        DECLINED = "DECLINED", "Declined"
        DUPLICATE = "DUPLICATE", "Duplicate"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"
        REDACTED = "REDACTED", "Removed"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    title = models.CharField(max_length=120)
    body = models.TextField()
    page_path = models.CharField(max_length=300, blank=True)
    active_role = models.CharField(max_length=30, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="feedback_reports"
    )
    duplicate_of = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="duplicates")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    redacted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["submitted_by", "created_at"]),
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["kind", "status"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(status="DUPLICATE", duplicate_of__isnull=False) & ~models.Q(duplicate_of_id=models.F("id"))
                )
                | (~models.Q(status="DUPLICATE") & models.Q(duplicate_of__isnull=True)),
                name="feedback_duplicate_pointer",
            ),
        ]

    def __str__(self):
        return f"Feedback #{self.pk}"

    @property
    def status_colour(self):
        return _STATUS_COLOUR[self.status]


_STATUS_COLOUR = {
    Report.Status.OPEN: "blue",
    Report.Status.ACKNOWLEDGED: "blue",
    Report.Status.NEEDS_INFO: "yellow",
    Report.Status.ACCEPTED: "teal",
    Report.Status.DONE: "green",
    Report.Status.DECLINED: "secondary",
    Report.Status.DUPLICATE: "secondary",
    Report.Status.WITHDRAWN: "secondary",
    Report.Status.REDACTED: "secondary",
}


class Note(models.Model):
    class Visibility(models.TextChoices):
        PUBLIC = "PUBLIC", "Public"
        INTERNAL = "INTERNAL", "Internal"

    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    body = models.TextField()
    visibility = models.CharField(max_length=20, choices=Visibility.choices, default=Visibility.PUBLIC)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["report", "visibility"])]

    def __str__(self):
        return f"Note #{self.pk} on feedback #{self.report_id}"


class Attachment(models.Model):
    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="attachments")
    file = models.ForeignKey("files.FileRecord", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Attachment #{self.pk} on feedback #{self.report_id}"
