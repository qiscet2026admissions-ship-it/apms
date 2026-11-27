"""In-app notifications (BR-289..BR-293, Logical Schema §55)."""

from django.conf import settings
from django.db import models
from django.utils import timezone


class NotificationQuerySet(models.QuerySet):
    def visible(self):
        return self.filter(cleared_at__isnull=True)

    def unread(self):
        return self.visible().filter(read_at__isnull=True)


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="notifications")
    notification_type = models.CharField(max_length=50)
    title = models.CharField(max_length=300)
    message = models.TextField(blank=True)
    related_entity_type = models.CharField(max_length=100, blank=True)
    related_entity_id = models.BigIntegerField(null=True, blank=True)
    link = models.CharField(max_length=500, blank=True, help_text="Page opened from the notification.")
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)
    cleared_at = models.DateTimeField(null=True, blank=True)

    objects = NotificationQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["user", "read_at"])]

    def __str__(self):
        return f"{self.user}: {self.title}"

    @property
    def is_read(self):
        return self.read_at is not None


class Reminder(models.Model):
    """A scheduled reminder already sent, so each one goes out once (BR-290)."""

    key = models.CharField(max_length=200, unique=True)
    sent_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return self.key
