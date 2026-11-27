"""Section-wise release of review results (BR-213..BR-220)."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.batches.models import SectionOffering
from apps.reviews.models import Review


class ResultRelease(models.Model):
    review = models.ForeignKey(Review, on_delete=models.PROTECT, related_name="releases")
    offering = models.ForeignKey(SectionOffering, on_delete=models.PROTECT, related_name="releases")
    released_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    released_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["review", "offering"]
        constraints = [models.UniqueConstraint(fields=["review", "offering"], name="one_release_per_section")]

    def __str__(self):
        return f"{self.review} · {self.offering}"
