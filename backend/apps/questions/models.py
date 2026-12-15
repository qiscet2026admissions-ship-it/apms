"""College-wide engineering questions. Not project records, so a completed semester does not freeze them."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core import roles


class Tag(models.Model):
    """A word someone used on a question. `key` is the case-insensitive identity."""

    name = models.CharField(max_length=40)
    key = models.CharField(max_length=40, unique=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class Question(models.Model):
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    author_role = models.CharField(max_length=30, blank=True)
    title = models.CharField(max_length=200)
    body = models.TextField()
    tags = models.ManyToManyField(Tag, related_name="questions", blank=True)
    accepted_answer = models.ForeignKey(
        "Answer", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["-created_at", "-id"])]

    def __str__(self):
        return self.title

    @property
    def role_label(self):
        return roles.LABELS.get(self.author_role, "")

    @property
    def edited(self):
        cache = getattr(self, "_prefetched_objects_cache", {})
        if "revisions" in cache:
            return bool(cache["revisions"])
        return self.revisions.exists()


class Answer(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="answers")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    author_role = models.CharField(max_length=30, blank=True)
    body = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"Answer on {self.question_id} by {self.author_id}"

    @property
    def role_label(self):
        return roles.LABELS.get(self.author_role, "")

    @property
    def edited(self):
        cache = getattr(self, "_prefetched_objects_cache", {})
        if "revisions" in cache:
            return bool(cache["revisions"])
        return self.revisions.exists()


class Vote(models.Model):
    """One upvote per person per question or answer. There is no downvote."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    question = models.ForeignKey(Question, null=True, blank=True, on_delete=models.CASCADE, related_name="votes")
    answer = models.ForeignKey(Answer, null=True, blank=True, on_delete=models.CASCADE, related_name="votes")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(question__isnull=False, answer__isnull=True) | Q(question__isnull=True, answer__isnull=False)
                ),
                name="question_vote_one_target",
            ),
            models.UniqueConstraint(
                fields=["user", "question"],
                condition=Q(question__isnull=False),
                name="question_vote_once_per_question",
            ),
            models.UniqueConstraint(
                fields=["user", "answer"],
                condition=Q(answer__isnull=False),
                name="question_vote_once_per_answer",
            ),
        ]

    def __str__(self):
        target = f"question {self.question_id}" if self.question_id else f"answer {self.answer_id}"
        return f"{self.user_id} upvoted {target}"


class Revision(models.Model):
    """The text a post had before its author saved an edit."""

    question = models.ForeignKey(Question, null=True, blank=True, on_delete=models.CASCADE, related_name="revisions")
    answer = models.ForeignKey(Answer, null=True, blank=True, on_delete=models.CASCADE, related_name="revisions")
    editor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    tags = models.JSONField(default=list)
    edited_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-edited_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(question__isnull=False, answer__isnull=True) | Q(question__isnull=True, answer__isnull=False)
                ),
                name="question_revision_one_target",
            ),
        ]

    def __str__(self):
        target = f"question {self.question_id}" if self.question_id else f"answer {self.answer_id}"
        return f"Revision of {target}"
