"""Read-only announcements from the Head of Projects (Logical Schema §56–58, BR-294..BR-300)."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.academics.models import Branch
from apps.batches.models import SectionOffering
from apps.files.models import FileRecord


class Announcement(models.Model):
    title = models.CharField(max_length=300)
    message = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    attachments = models.ManyToManyField(FileRecord, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.title


class Target(models.Model):
    class Kind(models.TextChoices):
        ALL = "ALL", "Everyone"
        BRANCH = "BRANCH", "Branch"
        SECTION = "SECTION", "Section"
        MENTORS = "MENTORS", "All Mentors"
        REVIEWERS = "REVIEWERS", "All Reviewers"

    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name="targets")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    offering = models.ForeignKey(SectionOffering, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    def __str__(self):
        if self.kind == self.Kind.BRANCH:
            return f"{self.branch.code} students and Mentors"
        if self.kind == self.Kind.SECTION:
            return str(self.offering)
        return self.get_kind_display()


class Read(models.Model):
    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    read_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["announcement", "user"], name="one_read_per_user")]

    def __str__(self):
        return f"{self.user} read {self.announcement}"
