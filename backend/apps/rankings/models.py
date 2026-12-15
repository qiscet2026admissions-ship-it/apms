"""Frozen final ranking values (Logical Schema §52–54, BR-259)."""

from django.db import models
from django.utils import timezone

from apps.academics.models import Student
from apps.projects.models import Project
from apps.years.models import SemesterProject


class FrozenScore(models.Model):
    """Final scores from semesters that used project-level ranking freezes."""

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="frozen_scores")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="+")
    final_score = models.DecimalField(max_digits=7, decimal_places=2)
    tie_individual = models.DecimalField(max_digits=9, decimal_places=4)
    tie_group = models.DecimalField(max_digits=9, decimal_places=4)
    review_pct = models.DecimalField(max_digits=7, decimal_places=4)
    trl_pct = models.DecimalField(max_digits=7, decimal_places=4)
    milestone_pct = models.DecimalField(max_digits=7, decimal_places=4)
    trl = models.PositiveSmallIntegerField()
    milestones = models.CharField(max_length=20)
    review_scores = models.JSONField(default=dict)
    frozen_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "student"], name="one_frozen_score_per_student")]

    def __str__(self):
        return f"{self.student} · {self.final_score}"


class FinalRanking(models.Model):
    semester = models.OneToOneField(SemesterProject, on_delete=models.PROTECT, related_name="final_ranking")
    snapshot = models.JSONField()

    def __str__(self):
        return f"Final ranking · {self.semester}"
