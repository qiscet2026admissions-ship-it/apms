"""Student Transfers and Batch Reassignment."""

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.academics.models import Faculty
from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require
from apps.projects.models import Project
from apps.reviews.models import ReviewSession

from . import services
from .models import BatchChangeRequest, StudentEnrollment

Kind = BatchChangeRequest.Kind
Status = BatchChangeRequest.Status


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
    member = source.members.select_related("enrollment").filter(enrollment_id=enrollment_id).first()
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
    """Move the membership. Marks stay on the evaluation that recorded them.

    The Section's formation status and confirmations stay as they are.
    """
    if source.leader_id != leader.pk:
        source.leader = leader
        source.save(update_fields=["leader"])
    member.batch = destination
    member.joined_at = timezone.now()
    member.save(update_fields=["batch", "joined_at"])
    services.expire_invalid_transfers(source)
    record(actor, "batch.student_transfer", member, old={"batch": source.pk}, new={"batch": destination.pk})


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
    """Make leader and Move for one roster. `enrollments` are this Batch's current members."""
    from apps.core.permissions import can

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
        raise ActionNotAllowed("This student already has a pending transfer request.")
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
        raise ActionNotAllowed("This student already has a pending transfer request.") from exc
    record(actor, "batch.transfer_request", change, new={"from": source.pk, "to": destination.pk})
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
    return change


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
    if approve and change.kind == Kind.REASSIGNMENT:
        _apply_reassignment(actor, offering, change)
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
    return change
