"""Mentor assignment and Batch formation (UC-02..UC-04, BR-53..BR-75)."""

from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import SEMESTERS_PER_YEAR, Faculty, Student, YearDefinition, prime_numeral
from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require
from apps.notifications.reminders import deliver_bundle
from apps.notifications.services import notify
from apps.years.services import lock_semester

from .models import (
    Batch,
    BatchChangeRequest,
    BatchConfirmation,
    BatchMember,
    FormationReminderConfig,
    MentorAssignment,
    SectionOffering,
    StudentEnrollment,
    YearCoordinator,
)
from .policies import _locked, mentor_assignment_for

Formation = SectionOffering.Status
E = StudentEnrollment.Eligibility

MIN_SIZE = 2  # BR-58

# Modules attached to a Batch register a function(batch) here; it raises
# ActionNotAllowed when the Batch holds work, otherwise removes its own records.
before_batch_delete = []
# Modules that follow a Section's Batches register a function(offering) here; it runs when every
# Mentor has confirmed and the Batches become final.
formation_finalised = []


# ------------------------------------------------------------ cohorts


def ineligible_removals():
    """Approved removals that still make a student ineligible in their Section."""
    change = BatchChangeRequest
    approved = change.objects.filter(status=change.Status.APPROVED)
    latest = approved.filter(enrollment_id=OuterRef("enrollment_id")).order_by("-decided_at", "-pk")
    reactivated = AuditLog.objects.filter(
        entity_type=Student._meta.label_lower,
        entity_id=OuterRef("enrollment__student_id"),
        action_code__in=("student.status_change", "student.reverse_status"),
        new_value__status=Student.Status.ACTIVE,
        created_at__gt=OuterRef("decided_at"),
    )
    term = (F("offering__year__year_number") - 1) * SEMESTERS_PER_YEAR + F("offering__semester__semester_no")
    return approved.filter(
        pk=Subquery(latest.values("pk")[:1]),
        kind=change.Kind.REMOVE,
        cause__in=change.INELIGIBLE_CAUSES,
        enrollment__membership__isnull=True,
        enrollment__offering_id=F("offering_id"),
        enrollment__student__current_year_id=F("offering__year_id"),
        enrollment__student__current_section_id=F("offering__section_id"),
        enrollment__student__current_semester_no=term,
    ).filter(
        Q(offering__branch__isnull=True) | Q(enrollment__student__branch_id=F("offering__branch_id"))
    ).exclude(Exists(reactivated)).order_by("-decided_at", "-pk")


def section_students(offering):
    """Students whose current placement matches this Section Offering.

    A Prime offering covers every branch: the students keep their own branch.
    """
    term = (F("current_year__year_number") - 1) * SEMESTERS_PER_YEAR + offering.semester.semester_no
    students = Student.objects.filter(
        current_year_id=offering.year_id,
        current_section_id=offering.section_id,
        current_semester_no=term,
    )
    if offering.branch_id is not None:
        students = students.filter(branch_id=offering.branch_id)
    return students


def cohort_students(offering):
    """Active students eligible for Batches in this cohort (BR-35, BR-64)."""
    removed = ineligible_removals().filter(offering_id=offering.pk).order_by()
    return section_students(offering).filter(status=Student.Status.ACTIVE).exclude(
        pk__in=removed.values("enrollment__student_id")
    )


def cohorts(semester):
    """Every Year + Branch + Section with Active students in this semester: [(year, branch_id, section_id, n)].

    Prime sections are one row for the year, with branch_id None, counting students of every branch.
    """
    out = []
    for year in YearDefinition.objects.filter(project_required=True):
        groups = (
            Student.objects.filter(
                status=Student.Status.ACTIVE,
                current_year=year,
                current_semester_no=year.course_semester(semester.semester_no),
            )
            .values("branch", "current_section", "current_section__code")
            .annotate(n=Count("pk"))
        )
        prime = {}
        for g in groups:
            if prime_numeral(g["current_section__code"]):
                prime[g["current_section"]] = prime.get(g["current_section"], 0) + g["n"]
            else:
                out.append((year, g["branch"], g["current_section"], g["n"]))
        out.extend((year, None, section_id, n) for section_id, n in prime.items())
    return out


def cohorts_without_mentor(semester):
    """Cohorts whose Section has no active Mentor this semester (T-02)."""
    with_mentor = set(
        MentorAssignment.objects.filter(offering__semester=semester, active=True).values_list(
            "offering__year_id", "offering__branch_id", "offering__section_id"
        )
    )
    return [c for c in cohorts(semester) if (c[0].pk, c[1], c[2]) not in with_mentor]


def left_out(semester):
    """Active students in no Batch although their Section's Batches are finalised, each with its `offering_id`.

    Nobody is asked about them any more. A student removed with an approved reason is not left out.
    """
    finalised = SectionOffering.objects.filter(
        Q(branch__isnull=True) | Q(branch=OuterRef("branch")),
        semester=semester,
        year=OuterRef("current_year"),
        section=OuterRef("current_section"),
    ).exclude(formation_status=Formation.OPEN)
    placed = BatchMember.objects.filter(batch__offering__semester=semester)
    removed = ineligible_removals().filter(offering__semester=semester).order_by()
    return (
        Student.objects.filter(
            status=Student.Status.ACTIVE,
            current_semester_no=(F("current_year__year_number") - 1) * SEMESTERS_PER_YEAR + semester.semester_no,
        )
        .annotate(offering_id=Subquery(finalised.values("pk")[:1]))
        .filter(offering_id__isnull=False)
        .exclude(pk__in=placed.values("enrollment__student"))
        .exclude(pk__in=removed.values("enrollment__student"))
    )


@transaction.atomic
def sync_enrollments(offering):
    """Bring enrolments in line with current student records while formation is open."""
    if offering.formation_status != Formation.OPEN or offering.semester.is_closed:
        return
    offering = lock_offering(offering)
    if offering.formation_status != Formation.OPEN or offering.semester.is_closed:
        return
    eligible_ids = set(cohort_students(offering).values_list("pk", flat=True))
    existing = {e.student_id: e for e in offering.enrollments.all()}
    for student_id in eligible_ids - existing.keys():
        StudentEnrollment.objects.create(student_id=student_id, offering=offering)
    for student_id, enrollment in existing.items():
        wanted = E.ELIGIBLE if student_id in eligible_ids else E.INELIGIBLE
        if enrollment.eligibility != wanted:
            enrollment.eligibility = wanted
            enrollment.save(update_fields=["eligibility"])


def offering_for(semester, year, branch, section):
    """The cohort's offering. A Prime section ignores branch and is shared by every branch."""
    if prime_numeral(section.code):
        branch = None
    elif branch is None:
        raise ActionNotAllowed("Choose a Branch.")
    offering, _ = SectionOffering.objects.get_or_create(semester=semester, year=year, branch=branch, section=section)
    return offering


def lock_offering(offering):
    semester = lock_semester(offering.semester_id)
    locked = SectionOffering.objects.select_for_update(no_key=True).get(pk=offering.pk)
    locked.semester = semester
    return locked


# ------------------------------------------------------- mentor assignment


@transaction.atomic
def assign_mentor(actor, semester, year, branch, section, faculty):
    """Assign an Active Mentor to a Section (UC-02, BR-53..BR-55)."""
    semester = lock_semester(semester.pk)
    require(actor, "mentor.assign", semester)
    if faculty.status != Faculty.Status.ACTIVE or not faculty.user.has_role(roles.MENTOR):
        raise ActionNotAllowed(f"{faculty.user.full_name} is not an active Mentor.")
    offering = offering_for(semester, year, branch, section)
    if offering.formation_status != Formation.OPEN:
        raise ActionNotAllowed("Batches for this Section are already finalised. Replace a Mentor instead.")
    assignment, created = MentorAssignment.objects.get_or_create(
        offering=offering, faculty=faculty, defaults={"assigned_by": actor}
    )
    if not created and assignment.active:
        raise ActionNotAllowed(f"{faculty.user.full_name} already mentors this Section.")
    if not created:
        assignment.active, assignment.assigned_by, assignment.assigned_at = True, actor, timezone.now()
        assignment.save()
    BatchConfirmation.objects.filter(offering=offering).update(confirmed=False, confirmed_at=None)
    record(actor, "mentor.assign", assignment, new={"faculty": faculty.employee_id, "section": str(offering)})
    notify([faculty.user], "mentor.assigned", f"You are a Mentor for {offering}", link=reverse("batches:formation"))
    return assignment


@transaction.atomic
def assign_coordinator(actor, faculty, year):
    """Name an active Mentor as coordinator of a programme year, until the Head removes them."""
    require(actor, "coordinator.assign")
    if actor.pk == faculty.user_id:
        raise ActionNotAllowed("You cannot assign yourself.")
    if faculty.status != Faculty.Status.ACTIVE or not faculty.user.has_role(roles.MENTOR):
        raise ActionNotAllowed(f"{faculty.user.full_name} is not an active Mentor.")
    duty, created = YearCoordinator.objects.get_or_create(
        faculty=faculty, year=year, defaults={"assigned_by": actor}
    )
    if not created and duty.active:
        raise ActionNotAllowed(f"{faculty.user.full_name} already coordinates {year}.")
    if not created:
        duty.active, duty.assigned_by, duty.assigned_at = True, actor, timezone.now()
        duty.save()
    record(actor, "coordinator.assign", duty, new={"faculty": faculty.employee_id, "year": str(year)})
    return duty


@transaction.atomic
def remove_coordinator(actor, duty):
    """Deactivate the duty. Adding the same Mentor again turns it back on."""
    require(actor, "coordinator.assign")
    if not duty.active:
        raise ActionNotAllowed(f"{duty.faculty.user.full_name} is not a coordinator of {duty.year}.")
    duty.active = False
    duty.save(update_fields=["active"])
    record(
        actor,
        "coordinator.remove",
        duty,
        old={"faculty": duty.faculty.employee_id, "year": str(duty.year)},
    )
    return duty


@transaction.atomic
def expire_change_requests(requests):
    requests.filter(status=BatchChangeRequest.Status.PENDING).update(
        status=BatchChangeRequest.Status.EXPIRED, decided_at=timezone.now()
    )


def expire_project_transfers(project):
    """A closed project can no longer take or release a student."""
    expire_change_requests(
        BatchChangeRequest.objects.exclude(kind=BatchChangeRequest.Kind.REASSIGNMENT).filter(
            Q(batch_id=project.batch_id) | Q(destination_id=project.batch_id)
        )
    )


def expire_invalid_transfers(batch):
    """Close pending moves and removals whose source roster can no longer fulfil the request."""
    kinds = BatchChangeRequest.Kind
    transfers = BatchChangeRequest.objects.filter(batch=batch, kind__in=[kinds.TRANSFER, kinds.REMOVE])
    if batch.members.count() > MIN_SIZE:
        roster = batch.members.values("enrollment_id")
        transfers = transfers.filter(
            ~Q(enrollment_id__in=roster)
            | (Q(replacement_id__isnull=False) & ~Q(replacement_id__in=roster))
            | Q(enrollment__student_id=batch.leader_id, replacement_id__isnull=True)
        )
    expire_change_requests(transfers)


@transaction.atomic
def remove_mentor(actor, assignment):
    offering = lock_offering(assignment.offering)
    require(actor, "mentor.assign", offering.semester)
    if assignment.batches.exists():
        raise ActionNotAllowed("This Mentor has Batches. Replace the Mentor instead.")
    assignment.active = False
    assignment.save(update_fields=["active"])
    BatchConfirmation.objects.filter(mentor_assignment=assignment).delete()
    expire_change_requests(offering.change_requests.filter(Q(outgoing=assignment) | Q(incoming=assignment)))
    record(actor, "mentor.remove", assignment)


@transaction.atomic
def replace_mentor(actor, assignment, new_faculty):
    """Hand every Batch of one Mentor to another (BR-44, BR-45)."""
    offering = lock_offering(assignment.offering)
    require(actor, "mentor.assign", offering.semester)
    assignment.refresh_from_db(fields=["active"])
    if not assignment.active:
        raise ActionNotAllowed("This Mentor assignment is no longer active.")
    if new_faculty.status != Faculty.Status.ACTIVE or not new_faculty.user.has_role(roles.MENTOR):
        raise ActionNotAllowed(f"{new_faculty.user.full_name} is not an active Mentor.")
    if new_faculty.pk == assignment.faculty_id:
        raise ActionNotAllowed("Choose a different Mentor.")
    from apps.reviews.models import ReviewerAssignment

    if ReviewerAssignment.objects.filter(batch__mentor_assignment=assignment, reviewer=new_faculty).exists():
        raise ActionNotAllowed(f"{new_faculty.user.full_name} reviews one of these Batches; choose someone else.")
    target, created = MentorAssignment.objects.get_or_create(
        offering=offering, faculty=new_faculty, defaults={"assigned_by": actor}
    )
    if not created and not target.active:
        target.active, target.assigned_by, target.assigned_at = True, actor, timezone.now()
        target.save()
    moved = list(assignment.batches.values_list("number", flat=True))
    assignment.batches.update(mentor_assignment=target)
    old_conf = BatchConfirmation.objects.filter(mentor_assignment=assignment).first()
    if old_conf and not BatchConfirmation.objects.filter(mentor_assignment=target).exists():
        old_conf.mentor_assignment = target
        old_conf.save(update_fields=["mentor_assignment"])
    else:
        BatchConfirmation.objects.filter(mentor_assignment=assignment).delete()
    assignment.active = False
    assignment.save(update_fields=["active"])
    expire_change_requests(offering.change_requests.filter(Q(outgoing=assignment) | Q(incoming=assignment)))
    record(
        actor,
        "mentor.replace",
        offering,
        old={"faculty": assignment.faculty.employee_id},
        new={"faculty": new_faculty.employee_id, "batches": moved},
    )
    notify(
        [new_faculty.user],
        "mentor.assigned",
        f"You now mentor Batch {', '.join(map(str, moved)) or '—'} of {offering}",
        link=reverse("batches:formation"),
    )
    return target


def carry_mentors_forward(semester_one, semester_two, actor):
    """years.semester_two_starters: same Section, same Mentors; the Head may change them (BR-56, BR-267)."""
    carried = 0
    for offering in semester_one.offerings.select_related("year", "branch", "section"):
        for a in offering.mentor_assignments.filter(active=True).select_related("faculty"):
            if a.faculty.status != "ACTIVE":
                continue
            target = offering_for(semester_two, offering.year, offering.branch, offering.section)
            _, created = MentorAssignment.objects.get_or_create(
                offering=target, faculty=a.faculty, defaults={"assigned_by": actor}
            )
            carried += created
    return carried


def mentor_duties(faculty):
    """Open Mentor duties, used to block faculty deactivation (BR-43)."""
    return [
        f"Mentor of {a.offering} ({a.offering.semester.academic_year})"
        for a in MentorAssignment.objects.filter(faculty=faculty, active=True)
        .filter(offering__semester__status__in=["CONFIGURATION", "ACTIVE"])
        .exclude(offering__semester__academic_year__status="ARCHIVED")
        .select_related("offering__semester__academic_year", "offering__year", "offering__branch", "offering__section")
    ]


# ----------------------------------------------------------- batches


def _reset_confirmations(offering):
    BatchConfirmation.objects.filter(offering=offering).update(confirmed=False, confirmed_at=None)


def _check_members(offering, enrollment_ids, leader_id, batch=None, *, moving_member=None):
    enrollment_ids = set(enrollment_ids)
    if len(enrollment_ids) < MIN_SIZE:
        raise ActionNotAllowed(f"A Batch needs at least {MIN_SIZE} students (selected {len(enrollment_ids)}).")
    removed = ineligible_removals().filter(offering_id=offering.pk, enrollment_id=OuterRef("pk"))
    enrollments = list(
        offering.enrollments.select_related("student").filter(pk__in=enrollment_ids).annotate(removed=Exists(removed))
    )
    if len(enrollments) != len(enrollment_ids):
        raise ActionNotAllowed("Some selected students are not in this Section.")
    for e in enrollments:
        if e.eligibility != E.ELIGIBLE or e.removed:
            raise ActionNotAllowed(f"{e.student.roll_number} is not eligible for a Batch.")
        taken = BatchMember.objects.filter(enrollment=e).exclude(batch=batch)
        if moving_member is not None:
            taken = taken.exclude(pk=moving_member.pk)
        taken = taken.select_related("batch").first()
        if taken:
            raise ActionNotAllowed(f"{e.student.roll_number} already belongs to Batch {taken.batch.number}.")
    leader = next((e.student for e in enrollments if e.pk == leader_id), None)
    if leader is None:
        if leader_id is None:
            raise ActionNotAllowed("Choose a Batch Leader.")
        raise ActionNotAllowed("The Leader must be one of the ticked students.")
    return enrollments, leader


def _check_number(offering, number, batch=None):
    if number < 1:
        raise ActionNotAllowed("Batch numbers start at 1.")
    clash = offering.batches.filter(number=number).exclude(pk=getattr(batch, "pk", None))
    if clash.exists():
        raise ActionNotAllowed(f"Batch {number} already exists in Section {offering.section.label}.")


@transaction.atomic
def create_batch(actor, offering, number, enrollment_ids, leader_id):
    """UC-03: a Mentor creates a Batch from available students."""
    offering = lock_offering(offering)
    require(actor, "batch.create", offering)
    assignment = mentor_assignment_for(actor, offering)
    if assignment is None:
        raise ActionNotAllowed("Only the Section's Mentors create Batches.")
    _check_number(offering, number)
    enrollments, leader = _check_members(offering, enrollment_ids, leader_id)
    try:
        with transaction.atomic():
            batch = Batch.objects.create(offering=offering, mentor_assignment=assignment, number=number, leader=leader)
            BatchMember.objects.bulk_create(BatchMember(batch=batch, enrollment=e) for e in enrollments)
    except IntegrityError as exc:  # someone took a student or the number at the same moment
        raise ActionNotAllowed("Another Mentor just changed this Section. Refresh and try again.") from exc
    _reset_confirmations(offering)
    return batch


@transaction.atomic
def create_batches(actor, offering, specs):
    """Create every validated batch in one submit. A failure rolls the whole submit back."""
    created = []
    for number, enrollment_ids, leader_id in specs:
        created.append(create_batch(actor, offering, number, enrollment_ids, leader_id))
    return created


def allocation_students(actor, batch, enrollment_ids):
    """Validate an allocation for both the preview and the final save."""
    require(actor, "batch.allocate", batch.offering)
    enrollment_ids = list(dict.fromkeys(enrollment_ids))
    if not enrollment_ids:
        raise ActionNotAllowed("Choose at least one student.")
    enrollments = list(
        batch.offering.enrollments.select_related("student__user", "membership").filter(pk__in=enrollment_ids)
    )
    if len(enrollments) != len(enrollment_ids):
        raise ActionNotAllowed("Some selected students are not in this Section.")
    eligible = set(cohort_students(batch.offering).values_list("pk", flat=True))
    for enrollment in enrollments:
        if enrollment.student_id not in eligible:
            raise ActionNotAllowed(f"{enrollment.student.roll_number} is not eligible for a Batch.")
        if hasattr(enrollment, "membership"):
            raise ActionNotAllowed(f"{enrollment.student.roll_number} already belongs to a Batch.")
    return enrollments


@transaction.atomic
def allocate_unassigned(actor, batch, enrollment_ids):
    """Admin places eligible, unassigned students of this Section into an existing Batch."""
    offering = _lock_batch_offering(batch)
    enrollments = allocation_students(actor, batch, enrollment_ids)
    BatchMember.objects.bulk_create(BatchMember(batch=batch, enrollment=enrollment) for enrollment in enrollments)
    _reset_confirmations(offering)
    record(
        actor,
        "batch.allocate",
        batch,
        new={"students": [e.student.roll_number for e in enrollments], "batch": batch.number},
    )
    return batch


def _lock_batch_offering(batch):
    """Reload the Batch after taking the same Section lock as transfers and reassignments."""
    offering = lock_offering(batch.offering)
    try:
        batch.refresh_from_db()
    except Batch.DoesNotExist as exc:
        raise ActionNotAllowed("This Batch no longer exists.") from exc
    batch.offering = offering
    return offering


@transaction.atomic
def update_batch(actor, batch, number, enrollment_ids, leader_id):
    offering = _lock_batch_offering(batch)
    require(actor, "batch.edit_own", batch)
    _check_number(offering, number, batch)
    enrollments, leader = _check_members(offering, enrollment_ids, leader_id, batch)
    batch.number, batch.leader = number, leader
    try:
        with transaction.atomic():
            batch.save(update_fields=["number", "leader"])
            batch.members.exclude(enrollment__in=enrollments).delete()
            current = set(batch.members.values_list("enrollment_id", flat=True))
            BatchMember.objects.bulk_create(
                BatchMember(batch=batch, enrollment=e) for e in enrollments if e.pk not in current
            )
    except IntegrityError as exc:
        raise ActionNotAllowed("Another Mentor just changed this Section. Refresh and try again.") from exc
    expire_invalid_transfers(batch)
    _reset_confirmations(offering)
    return batch


@transaction.atomic
def set_leader(actor, batch, enrollment_id):
    """Name a current member as Leader.

    Allowed through the running semester, including after finalisation and Review 1.
    Confirmations and the Section status stay as they are.
    """
    _lock_batch_offering(batch)
    require(actor, "batch.set_leader", batch)
    member = (
        batch.members.select_related("enrollment__student__user").filter(enrollment_id=enrollment_id).first()
    )
    if member is None:
        raise ActionNotAllowed("Choose a student in this Batch.")
    student = member.enrollment.student
    if batch.leader_id == student.pk:
        return batch
    old = batch.leader_id
    batch.leader = student
    batch.save(update_fields=["leader"])
    record(actor, "batch.set_leader", batch, old={"leader": old}, new={"leader": student.pk})
    expire_invalid_transfers(batch)
    return batch


@transaction.atomic
def set_venue(actor, batch, venue):
    """The Batch's Mentor, the Head or an Admin sets where the Batch meets; None clears it."""
    _lock_batch_offering(batch)
    require(actor, "batch.set_venue", batch)
    return _set_venue(actor, batch, venue)


@transaction.atomic
def set_section_venue(actor, batch, venue):
    """Set the shared room as a Section Mentor, Head or Admin and audit each changed Batch."""
    offering = _lock_batch_offering(batch)
    require(actor, "batch.set_section_venue", offering)
    for target in offering.batches.select_related("venue").order_by("number"):
        _set_venue(actor, target, venue)


def _set_venue(actor, batch, venue):
    if venue is not None and not venue.active:
        raise ActionNotAllowed("Choose an active venue.")
    if batch.venue_id == (venue.pk if venue else None):
        return batch
    old = batch.venue.name if batch.venue_id else ""
    batch.venue = venue
    batch.save(update_fields=["venue"])
    record(actor, "batch.set_venue", batch, old=old, new=venue.name if venue else "")
    return batch


@transaction.atomic
def delete_batch(actor, batch):
    offering = _lock_batch_offering(batch)
    require(actor, "batch.edit_own", batch)
    for hook in before_batch_delete:
        hook(batch)
    expire_change_requests(offering.change_requests.filter(Q(batch=batch) | Q(destination=batch)))
    batch.delete()
    _reset_confirmations(offering)


# ------------------------------------------------------ finalisation


@dataclass
class FormationSummary:
    eligible: int
    assigned: int
    problems: list

    @property
    def unassigned(self):
        return self.eligible - self.assigned


def summary(offering):
    """Counts and anything blocking finalisation (UC-04 preconditions)."""
    members = BatchMember.objects.filter(batch__offering=offering).select_related("batch", "enrollment__student")
    if offering.formation_status == Formation.OPEN and offering.semester.status == "ACTIVE":
        # The overview and reminder job can run before the board has synchronised enrolments.
        eligible = set(cohort_students(offering).values_list("pk", flat=True))
    else:
        removed = ineligible_removals().filter(offering_id=offering.pk, enrollment_id=OuterRef("pk"))
        eligible = set(
            offering.enrollments.filter(eligibility=E.ELIGIBLE).exclude(Exists(removed))
            .values_list("student_id", flat=True)
        )
    assigned = set()
    problems = []
    for member in members:
        enrollment = member.enrollment
        if enrollment.student_id in eligible and enrollment.offering_id == offering.pk:
            assigned.add(enrollment.student_id)
        else:
            problems.append(
                f"{enrollment.student.roll_number} is no longer eligible; remove them from Batch {member.batch.number}."
            )
    unassigned = len(eligible - assigned)
    if not eligible:  # nothing to confirm; students promoted in later would never join a final Section
        problems.insert(0, "No students are in this Section yet.")
    if unassigned:
        problems.insert(
            0, f"{unassigned} eligible student{'s are' if unassigned > 1 else ' is'} not in a Batch."
        )
    for b in offering.batches.annotate(size=Count("members")):  # one query for every Batch's size
        size = b.size
        if size < MIN_SIZE:
            problems.append(
                f"Batch {b.number} has {size} student{'s' if size != 1 else ''} and needs at least {MIN_SIZE}."
            )
        if b.leader_id is None:
            problems.append(f"Batch {b.number} has no Batch Leader.")
    if not offering.mentor_assignments.filter(active=True).exists():
        problems.append("No Mentor is assigned to this Section.")
    return FormationSummary(eligible=len(eligible), assigned=len(assigned), problems=problems)


def pending_mentors(offering):
    """The Section's active Mentors who have not confirmed its Batches yet."""
    from .changes import active_mentors

    confirmed = offering.confirmations.filter(confirmed=True).values("mentor_assignment")
    return list(active_mentors(offering).exclude(pk__in=confirmed).select_related("faculty__user"))


def _formation_lines(offering, recipient_id=None):
    """One instruction per Mentor for the next actionable formation task."""
    from .changes import active_mentors

    if (
        not offering.pk
        or offering.formation_status != Formation.OPEN
        or offering.semester.status != "ACTIVE"
        or _locked(offering)
    ):
        return []
    formation = summary(offering)
    if formation.unassigned:
        noun = "student" if formation.unassigned == 1 else "students"
        kind = "allocate"
        line = f"Place {formation.unassigned} {noun} into Batches in {offering}."
        assignments = active_mentors(offering).select_related("faculty__user")
    elif not formation.problems:
        kind = "confirm"
        line = f"Confirm the Batches of {offering}."
        assignments = pending_mentors(offering)
    else:
        return []
    return [
        (assignment.faculty.user, f"formation-{kind}:{offering.pk}", line, offering)
        for assignment in assignments
        if recipient_id is None or assignment.faculty.user_id == recipient_id
    ]


def _dispatch_reminders(offerings, actor, source, *, recipient_id=None, now=None):
    """One notification per mentor. Returns how many mentors were notified."""
    bundles = {}
    for offering in offerings:
        for user, key, line, section in _formation_lines(offering, recipient_id):
            bundles.setdefault(user, {})[key] = (line, section)
    sent = 0
    touched = set()
    for user, items in bundles.items():
        tasks = {}
        for key, (line, section) in items.items():
            url = reverse("batches:board", args=[section.pk])
            if key.startswith("formation-allocate:"):
                url += "?view=batches#assign-students"
            tasks[key] = (line, url)
        delivered = deliver_bundle(
            user, tasks, "batch.remind", "Batches need your attention", reverse("batches:formation"),
            source=source, now=now,
        )
        if delivered:
            sent += 1
            touched.update(items[key][1] for key in delivered)
    for offering in touched:
        record(actor, "batch.remind", offering, new={"source": source})
    return sent


def remind_mentors(actor, offerings, *, recipient_id=None):
    """Remind all pending Mentors in scope, or the one selected by the sender."""
    require(actor, "batch.remind")
    return _dispatch_reminders(offerings, actor, "manual", recipient_id=recipient_id)


@transaction.atomic
def send_scheduled_formation_reminders(now=None):
    """Automatic formation reminders. Admin sets the days, the hour and the pause."""
    if now is None:
        now = timezone.localtime()
    elif timezone.is_naive(now):
        now = timezone.make_aware(now, timezone.get_current_timezone())
    else:
        now = timezone.localtime(now)
    config = FormationReminderConfig.load()
    if config.paused or now.hour != config.hour:
        return 0
    config = FormationReminderConfig.objects.select_for_update().get(pk=config.pk)
    if config.paused or now.hour != config.hour:
        return 0
    if config.last_sent_on and (now.date() - config.last_sent_on).days < config.frequency_days:
        return 0
    offerings = list(
        SectionOffering.objects.filter(
            semester__status="ACTIVE",
            semester__academic_year__status="ACTIVE",
            formation_status=Formation.OPEN,
        ).select_related("semester", "year", "branch", "section")
    )
    sent = _dispatch_reminders(offerings, None, "scheduled", now=now)
    if sent:
        config.last_sent_on = now.date()
        config.save(update_fields=["last_sent_on"])
    return sent


@transaction.atomic
def confirm_formation(actor, offering):
    """A Mentor confirms; when every Mentor has confirmed, formation is finalised (BR-65, BR-68)."""
    offering = lock_offering(offering)
    require(actor, "batch.confirm", offering)
    sync_enrollments(offering)
    problems = summary(offering).problems
    if problems:
        raise ActionNotAllowed("Cannot confirm yet: " + " ".join(problems))
    assignment = mentor_assignment_for(actor, offering)
    conf, _ = BatchConfirmation.objects.get_or_create(offering=offering, mentor_assignment=assignment)
    conf.confirmed, conf.confirmed_at, conf.reopen_requested = True, timezone.now(), False
    conf.save()
    mentors = list(offering.mentor_assignments.filter(active=True))
    confirmed = set(offering.confirmations.filter(confirmed=True).values_list("mentor_assignment_id", flat=True))
    if all(m.pk in confirmed for m in mentors):
        now = timezone.now()
        offering.formation_status, offering.finalised_at = Formation.FINALISED, now
        offering.save(update_fields=["formation_status", "finalised_at"])
        offering.batches.update(formation_status=Batch.Status.FINALISED, finalised_at=now)
        # Pending student transfers stay decidable after finalisation.
        record(actor, "batch.finalise", offering, new={"batches": offering.batches.count()})
        for hook in formation_finalised:
            hook(offering)
        notify(
            [m.faculty.user for m in mentors],
            "batch.finalised",
            f"Batches for {offering} are final",
            link=reverse("batches:formation"),
        )
        return True
    return False


@transaction.atomic
def request_reopen(actor, offering):
    """Mentors jointly reopen finalised formation before Review 1 (BR-69). Admin reopens directly."""
    offering = lock_offering(offering)
    require(actor, "batch.reopen", offering)
    if offering.formation_status != Formation.FINALISED:
        raise ActionNotAllowed("Only finalised Batches can be reopened.")
    assignment = mentor_assignment_for(actor, offering)
    if assignment is not None:
        BatchConfirmation.objects.filter(offering=offering, mentor_assignment=assignment).update(reopen_requested=True)
    mentors = list(offering.mentor_assignments.filter(active=True))
    agreed = set(offering.confirmations.filter(reopen_requested=True).values_list("mentor_assignment_id", flat=True))
    if assignment is None or all(m.pk in agreed for m in mentors):  # Admin, or every Mentor agreed
        offering.formation_status, offering.finalised_at = Formation.OPEN, None
        offering.save(update_fields=["formation_status", "finalised_at"])
        offering.batches.update(formation_status=Batch.Status.FORMING, finalised_at=None)
        offering.confirmations.update(confirmed=False, confirmed_at=None, reopen_requested=False)
        record(actor, "batch.reopen", offering)
        notify(
            [m.faculty.user for m in mentors],
            "batch.reopened",
            f"Batches for {offering} are open for changes",
            link=reverse("batches:formation"),
        )
        return True
    return False


@transaction.atomic
def lock_formation(offering):
    """Called when Review 1 begins: composition is fixed for the semester (BR-70)."""
    offering = lock_offering(offering)
    if offering.semester.is_closed or offering.formation_status == Formation.LOCKED:
        return False
    now = timezone.now()
    SectionOffering.objects.filter(pk=offering.pk).update(formation_status=Formation.LOCKED, locked_at=now)
    offering.batches.update(formation_status=Batch.Status.LOCKED, locked_at=now)
    # Pending student transfers stay decidable after Review 1. Creating, deleting and
    # rebuilding a Batch stay locked with the formation.
    return True
