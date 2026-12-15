"""How-to articles. Not announcements, and not frozen when a year is archived."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core import roles


class Article(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        HIDDEN = "HIDDEN", "Hidden"

    title = models.CharField(max_length=200)
    body = models.TextField()
    for_everyone = models.BooleanField(default=False)
    position = models.PositiveIntegerField(default=100)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    file = models.ForeignKey("files.FileRecord", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    written_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["position", "title", "id"]

    def __str__(self):
        return self.title

    def role_labels(self):
        if self.for_everyone:
            return "Every role"
        names = [roles.LABELS.get(row.role, row.role) for row in self.audiences.all()]
        return ", ".join(names)


class ArticleRole(models.Model):
    article = models.ForeignKey(Article, on_delete=models.CASCADE, related_name="audiences")
    role = models.CharField(max_length=30)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["article", "role"], name="help_article_one_role")]

    def __str__(self):
        return self.role
