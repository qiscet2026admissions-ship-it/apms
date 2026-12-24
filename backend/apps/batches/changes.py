"""Student Transfers and Batch Reassignment."""

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Faculty
from apps.accounts.models import User
from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.notifications import reminders
from apps.notifications.services import notify
from apps.projects.models import Project
from apps.reviews.models import ReviewSession

from . import services
from .models import BatchChangeRequest, BatchMember, StudentEnrollment

Kind = BatchChangeRequest.Kind
Status = BatchChangeRequest.Status
Cause = BatchChangeRequest.Cause
Eligibility = StudentEnrollment.Eligibility


def active_mentors(offering):
    return offering.mentor_assignments.filter(
        active=True,
        faculty__status=Faculty.Status.ACTIVE,
        faculty__user__is_active=True,
        faculty__user__roles__code=roles.MENTOR,
    )


def reassignment_candidates(batch):
    # BR-144 keeps the Mentor and Reviewer of a Batch independent.
    return (
        active_mentors(batch.offering)
        .exclude(pk=batch.mentor_assignment_id)
        .exclude(faculty__reviewer_assignments__batch=batch)
    )


def visible_requests(user):
    requests = BatchChangeRequest.objects.all()
    if user.has_role(roles.HEAD) or user.has_role(roles.ADMIN):
        return requests
    return requests.filter(Q(outgoing__faculty__user=user) | Q(incoming__faculty__user=user))


def reminder_key(change):
    return f"batch-change:{change.pk}"


def deciders(change):
    """Who a request is addressed to: the other Mentor (BR-71), or the Head for anything else."""
    if change.kind == Kind.TRANSFER:
        return [change.transfer_decider]
    return list(User.objects.filter(is_active=True, roles__code=roles.HEAD).distinct())


def _change_link(change):
    board = reverse("batches:board", args=[change.offering_id])
    return f"{board}?view=requests&request={change.pk}#request-{change.pk}"


def _describe(change):
    if change.kind == Kind.TRANSFER:
        student = change.enrollment.student.user.full_name
        return f"{student}: Batch {change.batch_number} to Batch {change.destination_number}"
    if change.kind == Kind.ADD:
        return f"{change.enrollment.student.user.full_name}: add to Batch {change.batch_number}"
    if change.kind == Kind.REMOVE:
        return f"{change.enrollment.student.user.full_name}: remove from Batch {change.batch_number}"
    return f"Batch {change.batch_number}: {change.outgoing.faculty.user} to {change.incoming.faculty.user}"


def _tell_deciders(change, title):
    """How many people were told; each hears about one request at most once in 24 hours."""
    message = f"{_describe(change)}, {change.offering}. {change.why}"
    return sum(
        reminders.deliver(user, reminder_key(change), "batch.change", title, message, change, _change_link(change))
        for user in deciders(change)
    )


@transaction.atomic
def remind_deciders(actor, change):
    require(actor, "batch.remind_change", change)
    if not _tell_deciders(change, f"{change.get_kind_display()} is waiting for your decision"):
        raise ActionNotAllowed("Already notified in the last 24 hours.")
    record(actor, "batch.change_remind", change)


@transaction.atomic
def withdraw_change(actor, change):
    """The Mentor who asked takes it back, before anyone decides."""
    offering = services.lock_offering(change.offering)
    change = offering.change_requests.get(pk=change.pk)
    change.offering = offering
    require(actor, "batch.withdraw_change", change)
    change.status, change.decided_by, change.decided_at = Status.EXPIRED, actor, timezone.now()
    change.save(update_fields=["status", "decided_by", "decided_at"])
    record(actor, "batch.change_withdraw", change)


def _batch_in(offering, pk):
    batch = offering.batches.select_related("mentor_assignment__faculty__user").filter(pk=pk).first()
    if batch is None:
        raise ActionNotAllowed("Choose a Batch in this Section.")
    return batch


def _check_transfer(offering, source, destination, enrollment_id, replacement_id):
    if source.pk == destination.pk:
        raise ActionNotAllowed("Choose a different destination Batch.")
    if source.project.is_closed or destination.project.is_closed:
        raise ActionNotAllowed("Students cannot move into or out of a Batch with a closed project.")
    member = source.members.select_related("enrollment__student__user").filter(enrollment_id=enrollment_id).first()
    if member is None:
        raise ActionNotAllowed("The student no longer belongs to this Batch.")

    services.sync_enrollments(offering)
    source_roster = dict(source.members.exclude(pk=member.pk).values_list("enrollment__student_id", "enrollment_id"))
    destination_roster = dict(destination.members.values_list("enrollment__student_id", "enrollment_id"))
    source_leader = source_roster.get(source.leader_id)
    if source.leader_id == member.enrollment.student_id:
        source_leader = replacement_id
    _, leader = services._check_members(offering, source_roster.values(), source_leader, source)
    services._check_members(
        offering,
        [*destination_roster.values(), enrollment_id],
        destination_roster.get(destination.leader_id),
        destination,
        moving_member=member,
    )
    return member, leader


def _apply_transfer(actor, offering, source, destination, member, leader):
    """Move the membership. A review whose session has started stays with the Batch that assessed it (BR-71).

    The Section's formation status and confirmations stay as they are.
    """
    from apps.evaluations.seats import apply_seats, review_plan

    student = member.enrollment.student
    _, pins = review_plan(student, source, destination)
    apply_seats(student, member, pins)
    new_leader = source.leader_id != leader.pk
    if new_leader:
        source.leader = leader
        source.save(update_fields=["leader"])
    member.batch = destination
    member.joined_at = timezone.now()
    member.save(update_fields=["batch", "joined_at"])
    services.expire_invalid_transfers(source)
    record(actor, "batch.student_transfer", member, old={"batch": source.pk}, new={"batch": destination.pk})
    notify(
        [student.user],
        "batch.move",
        f"You are in Batch {destination.number}, {offering}.",
        link=reverse("projects:detail", args=[destination.project.pk]),
    )
    if new_leader:
        notify(
            [leader.user],
            "batch.leader",
            f"You are the Leader of Batch {source.number}.",
            link=reverse("projects:detail", args=[source.project.pk]),
        )


def _request_reason(reason):
    reason = reason.strip()
    if not reason or len(reason) > 300:
        raise ActionNotAllowed("Enter a reason of up to 300 characters.")
    return reason


def _require_batch_mentor(actor, batch, action):
    require(actor, action, batch)
    if not batch.mentor_assignment.active or batch.mentor_assignment.faculty.user_id != actor.pk:
        raise ActionNotAllowed("Only the Batch's current Mentor can request this change.")


def move_targets(batch):
    """Other Batches in this Section a student can move to. A closed project is not a destination."""
    return list(
        batch.offering.batches.filter(mentor_assignment__in=active_mentors(batch.offering))
        .exclude(pk=batch.pk)
        .exclude(project__status__in=Project.CLOSED_STATUSES)
        .select_related("mentor_assignment__faculty__user", "project")
    )


def roster_controls(user, batch, enrollments):
    """Make leader and Move for one roster. `enrollments` are this Batch's current members.

    Each enrolment gets `may_move`, and `waiting` when a request about the student is undecided.
    """
    enrollments = list(enrollments)
    destinations = []
    replacements = []
    if can(user, "batch.move_member", batch) and len(enrollments) > services.MIN_SIZE:
        destinations = move_targets(batch)
        replacements = [
            e
            for e in enrollments
            if e.eligibility == StudentEnrollment.Eligibility.ELIGIBLE and e.student_id != batch.leader_id
        ]
    if destinations:
        waiting = {
            change.enrollment_id: change
            for change in BatchChangeRequest.objects.filter(enrollment__in=enrollments, status=Status.PENDING)
        }
        for e in enrollments:
            e.waiting = waiting.get(e.pk)
            e.may_move = (
                e.waiting is None
                and e.eligibility == Eligibility.ELIGIBLE
                and (e.student_id != batch.leader_id or bool(replacements))
            )
    return {
        "may_set_leader": can(user, "batch.set_leader", batch),
        "destinations": destinations,
        "needs_reason": any(other.mentor_assignment_id != batch.mentor_assignment_id for other in destinations),
        "replacements": replacements,
    }


@transaction.atomic
def transfer_student(actor, source, destination, enrollment_id, replacement_id, reason=""):
    """Move a student within a Mentor's own Batches, or request approval from the receiving Mentor.

    Allowed while the semester is running, including after finalisation and Review 1.
    The Section status and confirmations stay as they are.
    """
    offering = services.lock_offering(source.offering)
    source = _batch_in(offering, source.pk)
    destination = _batch_in(offering, destination.pk)
    _require_batch_mentor(actor, source, "batch.move_member")
    if not active_mentors(offering).filter(pk=destination.mentor_assignment_id).exists():
        raise ActionNotAllowed("Choose a Batch with an active Mentor in this Section.")
    member, leader = _check_transfer(offering, source, destination, enrollment_id, replacement_id)
    if source.mentor_assignment_id == destination.mentor_assignment_id:
        _apply_transfer(actor, offering, source, destination, member, leader)
        return None

    reason = _request_reason(reason)
    if offering.change_requests.filter(enrollment_id=enrollment_id, status=Status.PENDING).exists():
        raise ActionNotAllowed("This student already has a pending request.")
    try:
        change = offering.change_requests.create(
            kind=Kind.TRANSFER,
            batch=source,
            batch_number=source.number,
            destination=destination,
            destination_number=destination.number,
            outgoing=source.mentor_assignment,
            incoming=destination.mentor_assignment,
            enrollment_id=enrollment_id,
            replacement_id=replacement_id if member.enrollment.student_id == source.leader_id else None,
            reason=reason,
        )
    except IntegrityError as exc:
        raise ActionNotAllowed("This student already has a pending request.") from exc
    record(actor, "batch.transfer_request", change, new={"from": source.pk, "to": destination.pk})
    _tell_deciders(change, "Student transfer needs your decision")
    return change


def _reassignment_target(batch, assignment_id):
    incoming = reassignment_candidates(batch).filter(pk=assignment_id).first()
    if incoming is None:
        raise ActionNotAllowed("Choose an eligible Mentor assigned to this Section.")
    return incoming


@transaction.atomic
def request_reassignment(actor, batch, assignment, reason):
    offering = services.lock_offering(batch.offering)
    batch = _batch_in(offering, batch.pk)
    _require_batch_mentor(actor, batch, "batch.request_reassignment")
    incoming = _reassignment_target(batch, assignment.pk)
    reason = _request_reason(reason)
    if offering.change_requests.filter(batch=batch, kind=Kind.REASSIGNMENT, status=Status.PENDING).exists():
        raise ActionNotAllowed("This Batch already has a pending reassignment request.")
    change = offering.change_requests.create(
        kind=Kind.REASSIGNMENT,
        batch=batch,
        batch_number=batch.number,
        outgoing=batch.mentor_assignment,
        incoming=incoming,
        reason=reason,
    )
    record(actor, "batch.reassignment_request", change, new={"batch": batch.pk, "incoming": incoming.pk})
    _tell_deciders(change, "Batch reassignment needs your decision")
    return change


def students_without_batch(offering):
    """Eligible students of this Section who are in no Batch this semester."""
    placed = BatchMember.objects.filter(batch__offering__semester=offering.semester_id)
    return services.cohort_students(offering).exclude(pk__in=placed.values("enrollment__student_id"))


def members_with_marks(batches):
    """Member pks a review already counts. Removing one would lose those marks."""
    from apps.evaluations.models import Absence, Evaluation, EvaluationMark, ReviewSeat

    found = set()
    for model in (EvaluationMark, Absence, ReviewSeat):
        found.update(model.objects.filter(member__batch__in=batches).values_list("member_id", flat=True))
    found.update(Evaluation.objects.filter(roster__batch__in=batches).values_list("roster", flat=True))
    return found


def _check_removal(batch, enrollment_id, replacement_id):
    """The member and the Leader once they have left."""
    if batch.project.is_closed:
        raise ActionNotAllowed("This Batch's project is closed and locked.")
    member = batch.members.select_related("enrollment__student").filter(enrollment_id=enrollment_id).first()
    if member is None:
        raise ActionNotAllowed("The student no longer belongs to this Batch.")
    others = batch.members.exclude(pk=member.pk)
    if others.count() < services.MIN_SIZE:
        raise ActionNotAllowed(f"A Batch keeps at least {services.MIN_SIZE} students. Add a student first.")
    if member.pk in members_with_marks([batch]):
        raise ActionNotAllowed(
            f"{member.enrollment.student.roll_number} already has review marks here, which removing would lose."
        )
    if batch.leader_id != member.enrollment.student_id:
        return member, batch.leader
    heir = others.select_related("enrollment__student").filter(
        enrollment_id=replacement_id, enrollment__eligibility=Eligibility.ELIGIBLE
    ).first()
    if heir is None:
        raise ActionNotAllowed("Choose a new Leader who stays in this Batch.")
    return member, heir.enrollment.student


def _check_addition(offering, batch, student_id):
    if batch.project.is_closed:
        raise ActionNotAllowed("This Batch's project is closed and locked.")
    student = students_without_batch(offering).filter(pk=student_id).first()
    if student is None:
        raise ActionNotAllowed("Choose an Active student of this Section who has no Batch.")
    return student


def _may_change_members(actor, batch):
    """True when the change applies at once; a Mentor's waits for the Head or Admin."""
    if can(actor, "batch.change_member", batch):
        return True
    _require_batch_mentor(actor, batch, "batch.request_member_change")
    return False


@transaction.atomic
def request_pull(actor, destination, enrollment_id, reason, replacement_id=None):
    """Bring a student in from another Batch of the Section.

    The student's current Mentor decides. It applies at once for the Head, for Admin and between a Mentor's own Batches.
    """
    offering = services.lock_offering(destination.offering)
    destination = _batch_in(offering, destination.pk)
    direct = _may_change_members(actor, destination)
    member = BatchMember.objects.filter(batch__offering=offering, enrollment_id=enrollment_id).first()
    if member is None:
        raise ActionNotAllowed("The student is no longer in a Batch of this Section.")
    source = _batch_in(offering, member.batch_id)
    if not direct and source.mentor_assignment_id == destination.mentor_assignment_id:
        transfer_student(actor, source, destination, enrollment_id, replacement_id)
        return None
    member, _ = _check_transfer(offering, source, destination, enrollment_id, replacement_id)
    return _request_member_change(
        actor, offering, source, Kind.TRANSFER, direct=direct,
        enrollment=member.enrollment, reason=_request_reason(reason), requested_by=actor,
        destination=destination, destination_number=destination.number, incoming=destination.mentor_assignment,
        replacement_id=replacement_id if source.leader_id == member.enrollment.student_id else None,
    )


@transaction.atomic
def ask_admin(actor, batch, roll, finding, link, note):
    """Tell Admin about a student whose record keeps them out of this Batch."""
    if not can(actor, "batch.change_member", batch):
        _require_batch_mentor(actor, batch, "batch.request_member_change")
    note = _request_reason(note)
    message = f"{actor.full_name} is looking for {roll} for Batch {batch.number}, {batch.offering}. {finding} {note}"
    admins = User.objects.filter(is_active=True, roles__code=roles.ADMIN).distinct()
    key = f"student-record:{batch.pk}:{roll.upper()}"
    sent = [
        reminders.deliver(user, key, "student.record", "Student record needs checking", message, batch, link)
        for user in admins
    ]
    if not any(sent):
        raise ActionNotAllowed("Admin was already told in the last 24 hours." if sent else "There is no active Admin.")
    record(actor, "batch.ask_admin", batch, new={"student": roll, "note": note})


def _request_member_change(actor, offering, batch, kind, *, direct, **fields):
    if offering.change_requests.filter(enrollment=fields["enrollment"], status=Status.PENDING).exists():
        raise ActionNotAllowed("This student already has a pending request. Decide or withdraw it first.")
    values = {"incoming": batch.mentor_assignment, "requested_by": actor if direct else None, **fields}
    change = offering.change_requests.create(
        kind=kind,
        batch=batch,
        batch_number=batch.number,
        outgoing=batch.mentor_assignment,
        **values,
    )
    record(
        actor,
        "batch.member_change_request",
        change,
        new={"kind": kind, "batch": batch.pk, "student": change.enrollment.student.roll_number, "why": change.why},
    )
    if direct:
        return decide_change(actor, change, approve=True)
    _tell_deciders(change, f"{change.get_kind_display()} needs your decision")
    return change


@transaction.atomic
def request_removal(actor, batch, enrollment_id, cause, note="", replacement_id=None):
    offering = services.lock_offering(batch.offering)
    batch = _batch_in(offering, batch.pk)
    direct = _may_change_members(actor, batch)
    if cause not in Cause.values:
        raise ActionNotAllowed("Choose why the student is leaving.")
    note = _request_reason(note) if note.strip() or cause == Cause.OTHER else ""
    member, _ = _check_removal(batch, enrollment_id, replacement_id)
    return _request_member_change(
        actor, offering, batch, Kind.REMOVE, direct=direct,
        enrollment=member.enrollment, cause=cause, reason=note,
        replacement_id=replacement_id if batch.leader_id == member.enrollment.student_id else None,
    )


@transaction.atomic
def request_addition(actor, batch, student_id, reason):
    offering = services.lock_offering(batch.offering)
    batch = _batch_in(offering, batch.pk)
    direct = _may_change_members(actor, batch)
    reason = _request_reason(reason)
    student = _check_addition(offering, batch, student_id)
    enrollment, _ = StudentEnrollment.objects.get_or_create(offering=offering, student=student)
    return _request_member_change(
        actor, offering, batch, Kind.ADD, direct=direct, enrollment=enrollment, reason=reason
    )


def _apply_removal(actor, offering, change):
    batch = _batch_in(offering, change.batch_id)
    member, leader = _check_removal(batch, change.enrollment_id, change.replacement_id)
    if leader != batch.leader:
        batch.leader = leader
        batch.save(update_fields=["leader"])
    enrollment = member.enrollment
    member.delete()
    if change.cause in BatchChangeRequest.INELIGIBLE_CAUSES:
        enrollment.eligibility = Eligibility.INELIGIBLE
        enrollment.save(update_fields=["eligibility"])
    services.expire_invalid_transfers(batch)
    record(
        actor, "batch.member_remove", batch,
        old={"student": enrollment.student.roll_number}, new={"why": change.why, "leader": batch.leader_id},
    )


def _apply_addition(actor, offering, change):
    batch = _batch_in(offering, change.batch_id)
    student = _check_addition(offering, batch, change.enrollment.student_id)
    if change.enrollment.eligibility != Eligibility.ELIGIBLE:
        change.enrollment.eligibility = Eligibility.ELIGIBLE
        change.enrollment.save(update_fields=["eligibility"])
    BatchMember.objects.create(batch=batch, enrollment=change.enrollment)
    record(actor, "batch.member_add", batch, new={"student": student.roll_number, "why": change.why})


def _apply_reassignment(actor, offering, change):
    from apps.evaluations.services import reassign_mentor_drafts
    from apps.reviews.scheduling import check_session_clashes

    batch = _batch_in(offering, change.batch_id)
    if batch.mentor_assignment_id != change.outgoing_id:
        raise ActionNotAllowed("The Batch Mentor changed. Submit a new reassignment request.")
    Faculty.objects.select_for_update(no_key=True).get(pk=change.incoming.faculty_id)
    incoming = _reassignment_target(batch, change.incoming_id)
    batch.mentor_assignment = incoming
    batch.save(update_fields=["mentor_assignment"])
    now = timezone.localtime()
    sessions = ReviewSession.objects.filter(batches=batch, status=ReviewSession.Status.SCHEDULED).filter(
        Q(date__gt=now.date()) | Q(date=now.date(), end_time__gt=now.time())
    )
    check_session_clashes(sessions)
    reassign_mentor_drafts(batch, incoming.faculty)
    services.expire_change_requests(offering.change_requests.filter(Q(batch=batch) | Q(destination=batch)))
    record(actor, "batch.reassign", batch, old={"mentor": change.outgoing_id}, new={"mentor": incoming.pk})


@transaction.atomic
def decide_change(actor, change, *, approve):
    offering = services.lock_offering(change.offering)
    change = offering.change_requests.get(pk=change.pk)
    change.offering = offering
    require(actor, "batch.decide_change", change)
    change.status = Status.APPROVED if approve else Status.DECLINED
    change.decided_by = actor
    change.decided_at = timezone.now()
    change.save(update_fields=["status", "decided_by", "decided_at"])
    apply = {Kind.REASSIGNMENT: _apply_reassignment, Kind.ADD: _apply_addition, Kind.REMOVE: _apply_removal}
    if approve and change.kind in apply:
        apply[change.kind](actor, offering, change)
        if change.kind != Kind.REASSIGNMENT and offering.formation_status == offering.Status.OPEN:
            services._reset_confirmations(offering)
    elif approve:
        source = _batch_in(offering, change.batch_id)
        destination = _batch_in(offering, change.destination_id)
        if source.mentor_assignment_id != change.outgoing_id or destination.mentor_assignment_id != change.incoming_id:
            raise ActionNotAllowed("The Batch Mentor changed. Submit a new transfer request.")
        if active_mentors(offering).filter(pk__in=[change.outgoing_id, change.incoming_id]).count() != 2:
            raise ActionNotAllowed("Both Batches need active Mentors before the transfer can be approved.")
        member, leader = _check_transfer(offering, source, destination, change.enrollment_id, change.replacement_id)
        _apply_transfer(actor, offering, source, destination, member, leader)
    record(actor, "batch.change_approve" if approve else "batch.change_decline", change)
    # The receiving Mentor hears too when the Head or Admin decided, or when a Batch becomes theirs.
    told = [change.outgoing.faculty.user]
    if approve or change.kind == Kind.TRANSFER:
        told.append(change.incoming.faculty.user)
    title = f"{change.get_kind_display()} {change.get_status_display().lower()}"
    message = f"{_describe(change)}. Decided by {actor.full_name}."
    notify([u for u in told if u.pk != actor.pk], "batch.change", title, message, change, _change_link(change))
    return change
