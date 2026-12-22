"""What the similarity check keeps: each distinct definition text of a semester with what the models read from it,
and the pairs of texts close enough to ask whether they are the same idea (analysis/project-idea-similarity-plan.md).

Only versions other Batches can count against are stored: approved definitions and versions awaiting the Mentor.
Private previews of drafts and unsaved edits are never stored. Imported from models.py so Django registers them.
"""

from django.db import models
from django.utils import timezone

from . import similarity_method as method


class SimilarityText(models.Model):
    """One distinct definition text in a semester, however many versions share it."""

    class State(models.TextChoices):
        WAITING = "WAITING", "Waiting to be read"
        VAGUE = "VAGUE", "Too vague to compare"
        READ = "READ", "Read; to be compared"
        READY = "READY", "Compared with the semester"
        FAILED = "FAILED", "Could not be read"

    DONE = (State.VAGUE, State.READY, State.FAILED)

    semester = models.ForeignKey("years.SemesterProject", on_delete=models.CASCADE, related_name="+")
    digest = models.CharField(max_length=64)  # sha256 of the definition as the model reads it
    fields = models.JSONField(default=dict)  # title, description, objectives, abstract and scope as compared
    state = models.CharField(max_length=10, choices=State.choices, default=State.WAITING)
    answers = models.JSONField(default=dict, blank=True)  # is it specific enough to compare?
    lines = models.JSONField(default=dict, blank=True)  # users, need and outcome, in the model's words
    vectors = models.BinaryField(null=True, blank=True)  # five unit vectors, float16, in compared_texts order
    model = models.CharField(max_length=200, blank=True)  # the chat model that read it
    wanted_at = models.DateTimeField(null=True, blank=True)  # someone is waiting for this text
    failures = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["semester", "digest"], name="one_similarity_text_per_semester")]
        indexes = [models.Index(fields=["semester", "state"])]

    def __str__(self):
        return f"{self.digest[:12]} ({self.state})"

    @property
    def text(self):
        return method.definition_text(self.fields)


class SimilarityPair(models.Model):
    """Two specific texts of one semester whose five similarities average at least the candidate cutoff."""

    first = models.ForeignKey(SimilarityText, on_delete=models.CASCADE, related_name="+")  # the lower digest
    second = models.ForeignKey(SimilarityText, on_delete=models.CASCADE, related_name="+")
    score = models.FloatField()
    answers = models.JSONField(default=dict, blank=True)  # same_problem, same_users, same_outcome
    same = models.BooleanField(null=True)  # None until judged; a pair the model could not judge counts as not same
    model = models.CharField(max_length=200, blank=True)
    judged_at = models.DateTimeField(null=True, blank=True)
    failures = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["first", "second"], name="one_similarity_pair")]
        indexes = [models.Index(fields=["same"])]

    def __str__(self):
        return f"{self.first_id}~{self.second_id} ({self.score:.2f})"
