from django.db import models

from apps.files.models import FileVersion


class Document(models.Model):
    title = models.CharField(max_length=100)

    def __str__(self):
        return self.title


class DocumentVersion(FileVersion):
    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name="versions")

    class Meta(FileVersion.Meta):
        constraints = [models.UniqueConstraint(fields=["document", "version_no"], name="uniq_document_version")]
