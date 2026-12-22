from django.conf import settings
from django.db import models
from django.utils import timezone


class Achievement(models.Model):
    class Kind(models.TextChoices):
        COMPETITION = "COMPETITION", "Competition"
        PAPER = "PAPER", "Paper"
        PATENT = "PATENT", "Patent"
        OTHER = "OTHER", "Other"

    class Scope(models.TextChoices):
        PROJECT = "PROJECT", "Project"
        PERSONAL = "PERSONAL", "Personal"

    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Awaiting verification"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"
        AWAITING_MENTOR = "AWAITING_MENTOR", "Awaiting Mentor"
        AWAITING_HOD = "AWAITING_HOD", "Awaiting Head of Department"
        RETURNED = "RETURNED", "Returned"
        ATTENDING = "ATTENDING", "Attending"

    class Level(models.TextChoices):
        COLLEGE = "COLLEGE", "College"
        STATE = "STATE", "State"
        NATIONAL = "NATIONAL", "National"
        INTERNATIONAL = "INTERNATIONAL", "International"

    class Result(models.TextChoices):
        WINNER = "WINNER", "Winner"
        RUNNER_UP = "RUNNER_UP", "Runner-up"
        FINALIST = "FINALIST", "Finalist"
        PARTICIPANT = "PARTICIPANT", "Participant"
        OTHER = "OTHER", "Other"

    class VenueType(models.TextChoices):
        JOURNAL = "JOURNAL", "Journal"
        CONFERENCE = "CONFERENCE", "Conference"

    class Indexing(models.TextChoices):
        SCOPUS = "SCOPUS", "Scopus"
        SCI = "SCI", "SCI"
        UGC_CARE = "UGC_CARE", "UGC-CARE"
        OTHER = "OTHER", "Other"
        NONE = "NONE", "Not indexed"

    class PatentOffice(models.TextChoices):
        INDIA = "INDIA", "India"
        OTHER = "OTHER", "Other"

    class PatentStatus(models.TextChoices):
        FILED = "FILED", "Filed"
        PUBLISHED = "PUBLISHED", "Published"
        GRANTED = "GRANTED", "Granted"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    scope = models.CharField(max_length=20, choices=Scope.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED)
    outside = models.BooleanField(default=False)
    project = models.ForeignKey(
        "projects.Project", null=True, blank=True, on_delete=models.PROTECT, related_name="achievements"
    )
    academic_year = models.ForeignKey("years.AcademicYear", on_delete=models.PROTECT, related_name="+")
    students = models.ManyToManyField("academics.Student", related_name="achievements", blank=True)

    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    achieved_on = models.DateField()

    # Competition
    organiser = models.CharField(max_length=200, blank=True)
    level = models.CharField(max_length=20, choices=Level.choices, blank=True)
    result = models.CharField(max_length=20, choices=Result.choices, blank=True)

    # Paper
    authors = models.TextField(blank=True)
    venue = models.CharField(max_length=300, blank=True)
    venue_type = models.CharField(max_length=20, choices=VenueType.choices, blank=True)
    indexing = models.CharField(max_length=20, choices=Indexing.choices, blank=True)
    identifier = models.CharField(max_length=100, blank=True)

    # Patent
    inventors = models.TextField(blank=True)
    application_number = models.CharField(max_length=100, blank=True)
    patent_office = models.CharField(max_length=20, choices=PatentOffice.choices, blank=True)
    patent_status = models.CharField(max_length=20, choices=PatentStatus.choices, blank=True)
    filed_on = models.DateField(null=True, blank=True)
    published_on = models.DateField(null=True, blank=True)
    granted_on = models.DateField(null=True, blank=True)

    proof_file = models.ForeignKey(
        "files.FileRecord", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    proof_url = models.URLField(blank=True)

    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    submitted_at = models.DateTimeField(default=timezone.now)
    # Null means the Head's queue.
    verifier = models.ForeignKey(
        "academics.Faculty", null=True, blank=True, on_delete=models.SET_NULL, related_name="achievements_to_verify"
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-achieved_on", "-pk"]
        indexes = [
            models.Index(fields=["status", "kind"]),
            models.Index(fields=["academic_year", "status"]),
        ]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.title}"

    @property
    def badge(self):
        if self.kind == self.Kind.COMPETITION and self.result:
            return self.get_result_display()
        if self.kind == self.Kind.PAPER and self.indexing:
            return self.get_indexing_display()
        if self.kind == self.Kind.PATENT and self.patent_status:
            return self.get_patent_status_display()
        return ""


class OutsideDecision(models.Model):
    """One branch still owes a yes, or has given it, on an outside event."""

    achievement = models.ForeignKey(Achievement, on_delete=models.CASCADE, related_name="outside_decisions")
    branch = models.ForeignKey("academics.Branch", on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["branch__code"]
        constraints = [
            models.UniqueConstraint(fields=["achievement", "branch"], name="one_outside_decision_per_branch"),
        ]

    def __str__(self):
        return f"{self.branch_id} on {self.achievement_id}"
