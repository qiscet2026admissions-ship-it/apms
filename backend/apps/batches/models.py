"""Section cohorts, Mentor assignments and Batches (Logical Schema §14–19)."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.academics.models import SEMESTERS_PER_YEAR, Branch, Faculty, Section, Student, YearDefinition
from apps.years.models import SemesterProject


class SectionOffering(models.Model):
    """One Year + Branch + Section running one semester project.

    A Prime section (PI, PII, …) has no branch: its students keep their own branches and share one offering.
    """

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        FINALISED = "FINALISED", "Finalised"
        LOCKED = "LOCKED", "Locked"

    semester = models.ForeignKey(SemesterProject, on_delete=models.PROTECT, related_name="offerings")
    year = models.ForeignKey(YearDefinition, on_delete=models.PROTECT)
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.PROTECT)
    section = models.ForeignKey(Section, on_delete=models.PROTECT)
    formation_status = models.CharField(max_length=30, choices=Status.choices, default=Status.OPEN)
    finalised_at = models.DateTimeField(null=True, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["semester", "year__year_number", "branch__code", "section__code"]
        constraints = [
            models.UniqueConstraint(
                fields=["semester", "year", "branch", "section"],
                condition=Q(branch__isnull=False),
                name="one_offering_per_cohort",
            ),
            models.UniqueConstraint(
                fields=["semester", "year", "section"],
                condition=Q(branch__isnull=True),
                name="one_prime_offering_per_section",
            ),
        ]

    def __str__(self):
        if self.branch_id is None:
            return f"{self.year} · {self.section.label}"
        return f"{self.year} · {self.branch.code} · Section {self.section.label}"

    @property
    def student_semester_no(self):
        """Course semester of the students in this cohort: IV Year + Semester I → 7."""
        return (self.year.year_number - 1) * SEMESTERS_PER_YEAR + self.semester.semester_no


class StudentEnrollment(models.Model):
    class Eligibility(models.TextChoices):
        ELIGIBLE = "ELIGIBLE", "Eligible"
        INELIGIBLE = "INELIGIBLE", "Not eligible"

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="enrollments")
    offering = models.ForeignKey(SectionOffering, on_delete=models.PROTECT, related_name="enrollments")
    eligibility = models.CharField(max_length=30, choices=Eligibility.choices, default=Eligibility.ELIGIBLE)
    enrolled_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["student__roll_number"]
        constraints = [models.UniqueConstraint(fields=["student", "offering"], name="one_enrollment_per_offering")]

    def __str__(self):
        return f"{self.student.roll_number} in {self.offering}"


class MentorAssignment(models.Model):
    offering = models.ForeignKey(SectionOffering, on_delete=models.PROTECT, related_name="mentor_assignments")
    faculty = models.ForeignKey(Faculty, on_delete=models.PROTECT, related_name="mentor_assignments")
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    assigned_at = models.DateTimeField(default=timezone.now)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["offering", "faculty__user__full_name"]
        constraints = [models.UniqueConstraint(fields=["offering", "faculty"], name="one_assignment_per_mentor")]

    def __str__(self):
        return f"{self.faculty.user.full_name} → {self.offering}"


class Batch(models.Model):
    class Status(models.TextChoices):
        FORMING = "FORMING", "Forming"
        FINALISED = "FINALISED", "Finalised"
        LOCKED = "LOCKED", "Locked"

    offering = models.ForeignKey(SectionOffering, on_delete=models.PROTECT, related_name="batches")
    mentor_assignment = models.ForeignKey(MentorAssignment, on_delete=models.PROTECT, related_name="batches")
    number = models.PositiveIntegerField()
    leader = models.ForeignKey(Student, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    venue = models.ForeignKey("reviews.Venue", null=True, blank=True, on_delete=models.PROTECT, related_name="batches")
    formation_status = models.CharField(max_length=30, choices=Status.choices, default=Status.FORMING)
    finalised_at = models.DateTimeField(null=True, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["offering", "number"]
        verbose_name_plural = "batches"
        constraints = [
            models.UniqueConstraint(fields=["offering", "number"], name="batch_number_unique_in_section"),
            models.CheckConstraint(condition=Q(number__gte=1), name="batch_number_positive"),
        ]

    def __str__(self):
        return f"{self.offering} · Batch {self.number}"

    @property
    def mentor(self):
        return self.mentor_assignment.faculty


class BatchMember(models.Model):
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="members")
    enrollment = models.OneToOneField(StudentEnrollment, on_delete=models.PROTECT, related_name="membership")
    joined_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["enrollment__student__roll_number"]

    def __str__(self):
        return f"{self.enrollment.student.roll_number} in Batch {self.batch.number}"


class BatchConfirmation(models.Model):
    """A Mentor's confirmation of the Section's Batches, and their vote to reopen."""

    offering = models.ForeignKey(SectionOffering, on_delete=models.PROTECT, related_name="confirmations")
    mentor_assignment = models.ForeignKey(MentorAssignment, on_delete=models.PROTECT, related_name="confirmations")
    confirmed = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    reopen_requested = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["offering", "mentor_assignment"], name="one_confirmation_per_mentor"),
        ]

    def __str__(self):
        return f"{self.mentor_assignment} — {'confirmed' if self.confirmed else 'pending'}"


class BatchChangeRequest(models.Model):
    class Kind(models.TextChoices):
        TRANSFER = "TRANSFER", "Student transfer"
        REASSIGNMENT = "REASSIGNMENT", "Batch reassignment"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        DECLINED = "DECLINED", "Declined"
        EXPIRED = "EXPIRED", "Expired"

    offering = models.ForeignKey(SectionOffering, on_delete=models.PROTECT, related_name="change_requests")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    batch = models.ForeignKey(Batch, on_delete=models.SET_NULL, null=True, related_name="+")
    batch_number = models.PositiveIntegerField()
    destination = models.ForeignKey(Batch, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    destination_number = models.PositiveIntegerField(null=True, blank=True)
    outgoing = models.ForeignKey(MentorAssignment, on_delete=models.PROTECT, related_name="+")
    incoming = models.ForeignKey(MentorAssignment, on_delete=models.PROTECT, related_name="+")
    enrollment = models.ForeignKey(StudentEnrollment, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    replacement = models.ForeignKey(
        StudentEnrollment, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    reason = models.CharField(max_length=300)
    requested_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-requested_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["enrollment"],
                condition=Q(kind="TRANSFER", status="PENDING"),
                name="one_pending_student_transfer",
            ),
            models.UniqueConstraint(
                fields=["batch"],
                condition=Q(kind="REASSIGNMENT", status="PENDING"),
                name="one_pending_batch_reassignment",
            ),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} for Batch {self.batch_number}"
