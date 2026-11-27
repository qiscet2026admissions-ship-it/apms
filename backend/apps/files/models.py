"""Uploaded file metadata (Logical Schema §36–38, Architecture §36–38).

The bytes live on disk under settings.PROTECTED_FILE_ROOT with generated names;
the database keeps the original name for display.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone


class FileRecord(models.Model):
    area = models.CharField(max_length=50, help_text="Storage area, e.g. review-files.")
    original_file_name = models.CharField(max_length=500)
    stored_file_name = models.CharField(max_length=100, unique=True)
    storage_path = models.CharField(max_length=1000, help_text="Path relative to the protected file root.")
    mime_type = models.CharField(max_length=200, blank=True)
    file_size_bytes = models.BigIntegerField()
    sha256 = models.CharField(max_length=64)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    uploaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-uploaded_at", "-id"]

    def __str__(self):
        return self.original_file_name


class FileVersion(models.Model):
    """Base for a numbered file history owned by another record.

    Owning modules subclass this, add a ForeignKey to the owner and a
    UniqueConstraint on (owner, version_no), and create versions through
    `services.add_version` so numbering stays gap-free under concurrency.
    """

    file = models.ForeignKey(FileRecord, on_delete=models.PROTECT, related_name="+")
    version_no = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    uploaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        abstract = True
        ordering = ["-version_no"]
