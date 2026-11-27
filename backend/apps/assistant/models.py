from django.conf import settings
from django.db import models
from django.utils import timezone


class AssistantSettings(models.Model):
    """One row: the Admin's switch and daily limits (decision D-08)."""

    enabled = models.BooleanField(default=True)
    student_daily_limit = models.PositiveIntegerField(default=30)
    faculty_daily_limit = models.PositiveIntegerField(default=100)

    def __str__(self):
        return "Assistant settings"

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]


class Conversation(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations")
    role = models.CharField(max_length=30)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Conversation {self.pk} · {self.user}"


class Message(models.Model):
    class Role(models.TextChoices):
        USER = "user", "Question"
        ASSISTANT = "assistant", "Answer"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=20, choices=Role.choices)
    content = models.TextField()
    tools_used = models.JSONField(default=list, blank=True)  # [{"name", "arguments", "error"}]
    tokens = models.PositiveIntegerField(default=0)
    feedback = models.SmallIntegerField(default=0)  # 1 helpful, -1 not helpful
    failed = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"{self.get_role_display()} · {self.content[:40]}"
