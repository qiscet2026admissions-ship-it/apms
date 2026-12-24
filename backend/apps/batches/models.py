"""Section cohorts, Mentor assignments and Batches (Logical Schema §14–19)."""

from django.conf import settings
from django.db import models
from django.db.models import Exists, OuterRef, Q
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


class EnrollmentQuerySet(models.QuerySet):
    def current(self):
        """Without the entry a student leaves behind on moving to another Section in the same semester.

        Detained and discontinued students have no other entry, so theirs stays.
        """
        eligible, ineligible = StudentEnrollment.Eligibility.ELIGIBLE, StudentEnrollment.Eligibility.INELIGIBLE
        elsewhere = StudentEnrollment.objects.filter(
            student=OuterRef("student"), offering__semester=OuterRef("offering__semester"), eligibility=eligible
        )
        return self.exclude(Q(Exists(elsewhere), eligibility=ineligible, membership__isnull=True))


class StudentEnrollment(models.Model):
    class Eligibility(models.TextChoices):
        ELIGIBLE = "ELIGIBLE", "Eligible"
        INELIGIBLE = "INELIGIBLE", "Not eligible"

    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="enrollments")
    offering = models.ForeignKey(SectionOffering, on_delete=models.PROTECT, related_name="enrollments")
    eligibility = models.CharField(max_length=30, choices=Eligibility.choices, default=Eligibility.ELIGIBLE)
    enrolled_at = models.DateTimeField(default=timezone.now)

    objects = EnrollmentQuerySet.as_manager()

    class Meta:
        ordering = ["student__roll_number"]
        constraints = [models.UniqueConstraint(fields=["student", "offering"], name="one_enrollment_per_offering")]

    def __str__(self):
        return f"{self.student.roll_number} in {self.offering}"


class YearCoordinator(models.Model):
    """A Mentor who prepares review timetables and chases late marks for one programme year.

    The duty has no semester. It stands until the Head deactivates it.
    """

    faculty = models.ForeignKey(Faculty, on_delete=models.PROTECT, related_name="year_duties")
    year = models.ForeignKey(YearDefinition, on_delete=models.PROTECT, related_name="coordinators")
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    assigned_at = models.DateTimeField(default=timezone.now)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["year__year_number", "faculty__user__full_name"]
        constraints = [
            models.UniqueConstraint(fields=["faculty", "year"], name="one_coordinator_duty_per_year"),
        ]

    def __str__(self):
        return f"{self.faculty.user.full_name} · {self.year}"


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
        ADD = "ADD", "Student addition"
        REMOVE = "REMOVE", "Student removal"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        DECLINED = "DECLINED", "Declined"
        EXPIRED = "EXPIRED", "Expired"

    class Cause(models.TextChoices):
        DETAINED = "DETAINED", "Detained"
        DISCONTINUED = "DISCONTINUED", "Discontinued"
        WRONG_BATCH = "WRONG_BATCH", "Placed in the wrong Batch"
        OTHER = "OTHER", "Other"

    INELIGIBLE_CAUSES = (Cause.DETAINED, Cause.DISCONTINUED)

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
    cause = models.CharField(max_length=16, choices=Cause.choices, blank=True, help_text="Why a student is removed.")
    reason = models.CharField(max_length=300, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
        help_text="Who asked, when it was not the Mentor of `batch`.",
    )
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
                condition=Q(status="PENDING"),
                name="one_pending_request_per_student",
            ),
            models.UniqueConstraint(
                fields=["batch"],
                condition=Q(kind="REASSIGNMENT", status="PENDING"),
                name="one_pending_batch_reassignment",
            ),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} for Batch {self.batch_number}"

    @property
    def asked_by(self):
        return self.requested_by or self.outgoing.faculty.user

    @property
    def is_pull(self):
        """A transfer the receiving Mentor asked for, so the student's current Mentor decides it."""
        return self.kind == self.Kind.TRANSFER and self.requested_by_id == self.incoming.faculty.user_id

    @property
    def is_direct(self):
        """The Head or Admin made the change without a request."""
        return bool(self.requested_by_id) and self.requested_by_id == self.decided_by_id and (
            self.status == self.Status.APPROVED
        )

    @property
    def transfer_decider(self):
        return (self.outgoing if self.is_pull else self.incoming).faculty.user

    @property
    def why(self):
        return ": ".join(part for part in (self.get_cause_display(), self.reason) if part)

    @property
    def outcome(self):
        """A request lapses by itself as Expired; one its Mentor took back names who closed it."""
        if self.status == self.Status.EXPIRED and self.decided_by_id:
            return "Withdrawn"
        return self.get_status_display()


class FormationReminderConfig(models.Model):
    """How often formation reminders go out. One row, edited by Admin."""

    frequency_days = models.PositiveSmallIntegerField(default=2)
    hour = models.PositiveSmallIntegerField(default=9)
    paused = models.BooleanField(default=False)
    last_sent_on = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = "formation reminder settings"

    def __str__(self):
        state = "paused" if self.paused else f"every {self.frequency_days} days at {self.hour}:00"
        return f"Formation reminders ({state})"

    @classmethod
    def load(cls):
        row, _ = cls.objects.get_or_create(pk=1)
        return row
