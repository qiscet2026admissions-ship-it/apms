from django.conf import settings
from django.db import models
from django.utils import timezone


class Resource(models.Model):
    class Audience(models.TextChoices):
        MENTORS = "MENTORS", "Mentors"
        STUDENTS = "STUDENTS", "Students"
        BOTH = "BOTH", "Mentors and students"

    class Status(models.TextChoices):
        PUBLISHED = "PUBLISHED", "Published"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    title = models.CharField(max_length=300)
    summary = models.TextField(blank=True)
    audience = models.CharField(max_length=20, choices=Audience.choices, default=Audience.BOTH)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PUBLISHED)
    semester = models.ForeignKey(
        "years.SemesterProject", null=True, blank=True, on_delete=models.PROTECT, related_name="resources"
    )
    pinned = models.BooleanField(default=False)
    attachments = models.ManyToManyField("files.FileRecord", blank=True, related_name="+")
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    published_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-pinned", "-published_at", "-id"]
        indexes = [models.Index(fields=["status", "audience", "-published_at"])]

    def __str__(self):
        return self.title


class ResourceLink(models.Model):
    resource = models.ForeignKey(Resource, on_delete=models.CASCADE, related_name="links")
    label = models.CharField(max_length=200)
    url = models.URLField(max_length=2000)
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["resource", "position"], name="resource_link_position")]

    def __str__(self):
        return self.label
