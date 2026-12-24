"""Saved Projects: private bookmarks and follows, and shortlists only their creator can change."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.projects.models import Project

NOTE_MAX = 1000
REMARK_MAX = 500


class Bookmark(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bookmarks")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="bookmarks")
    note = models.CharField(max_length=NOTE_MAX, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["user", "project"], name="one_bookmark_per_project")]

    def __str__(self):
        return f"Bookmark {self.pk}"  # never the note: it is private to its author


class Follow(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="follows")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="follows")
    categories = models.JSONField(
        null=True, blank=True, help_text="This project's own updates; null uses the defaults."
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["user", "project"], name="one_follow_per_project")]

    def __str__(self):
        return f"{self.user_id} follows {self.project_id}"


class FollowDefaults(models.Model):
    """Updates for every followed project without its own setting; made on the first change."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="follow_defaults")
    categories = models.JSONField(default=list)

    def __str__(self):
        return f"Follow defaults of {self.user_id}"


class Shortlist(models.Model):
    class Sharing(models.TextChoices):
        PRIVATE = "PRIVATE", "Only me"
        INSTITUTION = "INSTITUTION", "Institution"
        DEPARTMENT = "DEPARTMENT", "Department"
        PEOPLE = "PEOPLE", "Selected people"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shortlists")
    name = models.CharField(max_length=100)
    sharing = models.CharField(max_length=20, choices=Sharing.choices, default=Sharing.PRIVATE)
    department = models.ForeignKey(
        "academics.Department", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    students = models.BooleanField("students can see it", default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [models.UniqueConstraint(fields=["owner", "name"], name="one_shortlist_name_per_owner")]

    def __str__(self):
        return f"Shortlist {self.pk}"  # never the name: the audit log shows this, and the shortlist may be private


class ShortlistPerson(models.Model):
    shortlist = models.ForeignKey(Shortlist, on_delete=models.CASCADE, related_name="people")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["shortlist", "user"], name="shortlist_person_once")]

    def __str__(self):
        return f"{self.user_id} sees shortlist {self.shortlist_id}"


class ShortlistEntry(models.Model):
    shortlist = models.ForeignKey(Shortlist, on_delete=models.CASCADE, related_name="entries")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="shortlist_entries")
    remark = models.CharField(max_length=REMARK_MAX, blank=True)
    added_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-added_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["shortlist", "project"], name="shortlist_project_once")]

    def __str__(self):
        return f"{self.project_id} in shortlist {self.shortlist_id}"
