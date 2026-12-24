"""Admin corrections to one Batch: Mentor, Leader and student move.

Mentor requests and approvals are unchanged. These actions apply immediately
and do not reopen formation.
"""

from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Faculty, Student
from apps.audit.services import record
from apps.core import roles
from apps.core.corrections import clean_reason, token_for
from apps.core.permissions import ActionNotAllowed, require
from apps.evaluations.seats import apply_seats, review_plan
from apps.notifications.services import notify
from apps.projects.models import Project

from .changes import _reassignment_target, active_mentors
from .models import Batch, BatchChangeRequest, BatchMember, StudentEnrollment
from .services import MIN_SIZE, expire_change_requests, expire_invalid_transfers, lock_offering


def _running(batch):
    require_batch = batch
    from .policies import semester_closed

    reason = semester_closed(require_batch.offering)
    if reason:
        raise ActionNotAllowed(reason)


def _open_project(batch, label):
    project = getattr(batch, "project", None)
    if project is not None and project.is_closed:
        raise ActionNotAllowed(f"{label} has a closed project.")


def _same_year(source, destination, student):
    offering = destination.offering
    same_term = source.offering.semester_id == offering.semester_id and source.offering.year_id == offering.year_id
    if not same_term:
        raise ActionNotAllowed("Choose a Batch in the same Year and semester.")
    placed = student.current_year_id == offering.year_id and student.current_semester_no == offering.student_semester_no
    if not placed:
        raise ActionNotAllowed("Choose a Batch in the student's Year and semester.")


def preview_mentor(batch, assignment, raw_reason):
    reason = clean_reason(raw_reason)
    _running(batch)
    incoming = _reassignment_target(batch, assignment.pk)
    current = batch.mentor_assignment
    payload = {
        "kind": "mentor",
        "batch": batch.pk,
        "mentor": current.pk,
        "incoming": incoming.pk,
        "reason": reason,
    }
    return {
        "token": token_for(payload),
        "reason": reason,
        "assignment_id": incoming.pk,
        "old_mentor": current.pk,
        "rows": [
            {
                "label": "Mentor",
                "current": current.faculty.user.full_name,
                "proposed": incoming.faculty.user.full_name,
            },
            {"label": "Reason", "current": "—", "proposed": reason},
        ],
        "effects": [
            "Draft and reopened Mentor evaluations follow the new Mentor.",
            "Submitted evaluations keep the original evaluator.",
            "Other Batches stay with their current Mentor.",
        ],
        "hidden": [("mentor", str(incoming.pk))],
    }


@transaction.atomic
def admin_reassign_mentor(actor, batch, assignment, reason, old_mentor):
    from apps.evaluations.services import reassign_mentor_drafts
    from apps.reviews.models import ReviewSession
    from apps.reviews.scheduling import check_session_clashes

    reason = clean_reason(reason)
    offering = lock_offering(batch.offering)
    batch = offering.batches.select_related("mentor_assignment__faculty__user", "project").get(pk=batch.pk)
    require(actor, "batch.correct", batch)
    if batch.mentor_assignment_id != old_mentor:
        raise ActionNotAllowed("This record changed. Review the updated correction.")
    Faculty.objects.select_for_update(no_key=True).get(pk=assignment.faculty_id)
    incoming = _reassignment_target(batch, assignment.pk)
    previous = batch.mentor_assignment
    batch.mentor_assignment = incoming
    batch.save(update_fields=["mentor_assignment"])
    now = timezone.localtime()
    sessions = ReviewSession.objects.filter(batches=batch, status=ReviewSession.Status.SCHEDULED).filter(
        Q(date__gt=now.date()) | Q(date=now.date(), end_time__gt=now.time())
    )
    check_session_clashes(sessions)
    reassign_mentor_drafts(batch, incoming.faculty)
    expire_change_requests(offering.change_requests.filter(Q(batch=batch) | Q(destination=batch)))
    record(
        actor,
        "batch.admin_reassign",
        batch,
        old={"mentor": previous.pk},
        new={"mentor": incoming.pk, "reason": reason},
    )
    link = reverse("projects:detail", args=[batch.project.pk])
    notify(
        [previous.faculty.user],
        "batch.mentor",
        f"You no longer mentor Batch {batch.number}, {offering}.",
        link=link,
    )
    notify(
        [incoming.faculty.user],
        "batch.mentor",
        f"You now mentor Batch {batch.number}, {offering}.",
        link=link,
    )
    notify(
        [member.enrollment.student.user for member in batch.members.select_related("enrollment__student__user")],
        "batch.mentor",
        f"Your Mentor is now {incoming.faculty.user.full_name}.",
        link=link,
    )
    return batch


def preview_leader(batch, enrollment_id, raw_reason):
    reason = clean_reason(raw_reason)
    _running(batch)
    member = batch.members.select_related("enrollment__student__user").filter(enrollment_id=enrollment_id).first()
    if member is None:
        raise ActionNotAllowed("Choose a student in this Batch.")
    student = member.enrollment.student
    if batch.leader_id == student.pk:
        raise ActionNotAllowed(f"{student.user.full_name} is already the Leader.")
    current = batch.leader.user.full_name if batch.leader_id else "None"
    payload = {
        "kind": "leader",
        "batch": batch.pk,
        "leader": batch.leader_id,
        "enrollment": member.enrollment_id,
        "status": batch.offering.formation_status,
        "reason": reason,
    }
    return {
        "token": token_for(payload),
        "reason": reason,
        "enrollment_id": member.enrollment_id,
        "old_leader": batch.leader_id,
        "rows": [
            {"label": "Leader", "current": current, "proposed": student.user.full_name},
            {"label": "Reason", "current": "—", "proposed": reason},
        ],
        "effects": [
            f"{student.user.full_name} can submit the project proposal.",
            "Formation status and confirmations stay as they are.",
        ],
        "hidden": [("leader", str(member.enrollment_id))],
    }


@transaction.atomic
def admin_set_leader(actor, batch, enrollment_id, reason, old_leader):
    reason = clean_reason(reason)
    offering = lock_offering(batch.offering)
    batch = offering.batches.select_related("leader__user", "project").get(pk=batch.pk)
    require(actor, "batch.correct", batch)
    if batch.leader_id != old_leader:
        raise ActionNotAllowed("This record changed. Review the updated correction.")
    member = batch.members.select_related("enrollment__student__user").filter(enrollment_id=enrollment_id).first()
    if member is None:
        raise ActionNotAllowed("Choose a student in this Batch.")
    student = member.enrollment.student
    if batch.leader_id == student.pk:
        raise ActionNotAllowed(f"{student.user.full_name} is already the Leader.")
    previous = batch.leader
    batch.leader = student
    batch.save(update_fields=["leader"])
    expire_invalid_transfers(batch)
    record(
        actor,
        "batch.admin_leader",
        batch,
        old={"leader": previous.pk if previous else None},
        new={"leader": student.pk, "reason": reason},
    )
    link = reverse("projects:detail", args=[batch.project.pk])
    if previous is not None and previous.pk != student.pk:
        notify([previous.user], "batch.leader", f"You are no longer the Leader of Batch {batch.number}.", link=link)
    notify([student.user], "batch.leader", f"You are the Leader of Batch {batch.number}.", link=link)
    return batch


def move_destinations(batch, student, branch=None):
    """Open Batches in the same Year and semester. Branch stays unless `branch` is an admission correction."""
    branch_id = branch.pk if branch is not None else student.branch_id
    return list(
        Batch.objects.filter(
            offering__semester_id=batch.offering.semester_id,
            offering__year_id=batch.offering.year_id,
            mentor_assignment__active=True,
            mentor_assignment__faculty__status=Faculty.Status.ACTIVE,
            mentor_assignment__faculty__user__is_active=True,
            mentor_assignment__faculty__user__roles__code=roles.MENTOR,
        )
        .filter(Q(offering__branch_id=branch_id) | Q(offering__branch__isnull=True))
        .exclude(pk=batch.pk)
        .exclude(project__status__in=Project.CLOSED_STATUSES)
        .select_related(
            "offering__year",
            "offering__branch",
            "offering__section",
            "mentor_assignment__faculty__user",
            "project",
        )
        .order_by("offering__branch__code", "offering__section__code", "number")
    )


def _lock_pair(source, destination):
    from .models import SectionOffering

    for pk in sorted({source.offering_id, destination.offering_id}):
        lock_offering(SectionOffering.objects.get(pk=pk))
    source = Batch.objects.select_related(
        "offering__semester",
        "offering__year",
        "offering__branch",
        "offering__section",
        "project",
        "leader",
        "mentor_assignment__faculty__user",
    ).get(pk=source.pk)
    destination = Batch.objects.select_related(
        "offering__semester",
        "offering__year",
        "offering__branch",
        "offering__section",
        "project",
        "mentor_assignment__faculty__user",
        "leader",
    ).get(pk=destination.pk)
    return source, destination


def _retarget(member, offering):
    """Point the membership at the destination Section.

    A spare enrolment is kept when a past request still names it. Deleting that row would fail.
    """
    enrollment = member.enrollment
    if enrollment.offering_id == offering.pk:
        return
    other = (
        StudentEnrollment.objects.filter(student_id=enrollment.student_id, offering=offering)
        .exclude(pk=enrollment.pk)
        .first()
    )
    if other is None:
        enrollment.offering = offering
        enrollment.eligibility = StudentEnrollment.Eligibility.ELIGIBLE
        enrollment.save(update_fields=["offering", "eligibility"])
        return
    if BatchMember.objects.filter(enrollment=other).exclude(pk=member.pk).exists():
        raise ActionNotAllowed("This student already belongs to a Batch in that Section.")
    other.eligibility = StudentEnrollment.Eligibility.ELIGIBLE
    other.save(update_fields=["eligibility"])
    enrollment.eligibility = StudentEnrollment.Eligibility.INELIGIBLE
    enrollment.save(update_fields=["eligibility"])
    member.enrollment = other
    member.save(update_fields=["enrollment"])


def preview_move(source, destination, enrollment_id, replacement_id, raw_reason, branch=None):
    reason = clean_reason(raw_reason)
    _running(source)
    if source.pk == destination.pk:
        raise ActionNotAllowed("Choose a different destination Batch.")
    _open_project(source, f"Batch {source.number}")
    _open_project(destination, f"Batch {destination.number}")
    if not active_mentors(destination.offering).filter(pk=destination.mentor_assignment_id).exists():
        raise ActionNotAllowed("Choose a Batch with an active Mentor.")
    member = (
        source.members.select_related("enrollment__student__user", "enrollment__student__branch")
        .filter(enrollment_id=enrollment_id)
        .first()
    )
    if member is None:
        raise ActionNotAllowed("The student no longer belongs to this Batch.")
    student = member.enrollment.student
    if student.status != Student.Status.ACTIVE:
        raise ActionNotAllowed(f"{student.roll_number} is {student.get_status_display()} and cannot move.")
    _same_year(source, destination, student)
    home = branch or student.branch
    if destination.offering.branch_id not in (None, home.pk):
        raise ActionNotAllowed(
            f"Batch {destination.number} is in {destination.offering.branch.code}. "
            f"{student.user.full_name}'s Branch is {home.code}."
        )
    others = source.members.exclude(pk=member.pk)
    if others.count() < MIN_SIZE:
        raise ActionNotAllowed(f"Batch {source.number} would have fewer than {MIN_SIZE} students.")
    replacement = None
    if source.leader_id == student.pk:
        replacement = (
            others.select_related("enrollment__student__user")
            .filter(enrollment_id=replacement_id, enrollment__eligibility=StudentEnrollment.Eligibility.ELIGIBLE)
            .first()
        )
        if replacement is None:
            raise ActionNotAllowed("Choose a Leader who stays in this Batch.")
    pending = list(
        BatchChangeRequest.objects.filter(enrollment=member.enrollment, status=BatchChangeRequest.Status.PENDING)
    )
    lines, pins = review_plan(student, source, destination)
    effects = list(lines)
    for change in pending:
        if change.kind == BatchChangeRequest.Kind.REMOVE:
            effects.append(f"The pending removal from Batch {change.batch_number} expires.")
        else:
            effects.append(f"The pending transfer to Batch {change.destination_number} expires.")
    rows = [
        {"label": "Student", "current": student.user.full_name, "proposed": student.user.full_name},
        {"label": "Batch", "current": str(source), "proposed": str(destination)},
    ]
    if branch is not None and branch.pk != student.branch_id:
        rows.append({"label": "Branch", "current": student.branch.code, "proposed": branch.code})
    if replacement is not None:
        rows.append(
            {
                "label": f"Leader of Batch {source.number}",
                "current": student.user.full_name,
                "proposed": replacement.enrollment.student.user.full_name,
            }
        )
    rows.append({"label": "Reason", "current": "—", "proposed": reason})
    payload = {
        "kind": "move",
        "student": student.pk,
        "source": source.pk,
        "destination": destination.pk,
        "enrollment": member.enrollment_id,
        "leader": source.leader_id,
        "replacement": replacement.enrollment_id if replacement else None,
        "branch": student.branch_id,
        "proposed_branch": branch.pk if branch is not None else student.branch_id,
        "size": source.members.count(),
        "pending": [change.pk for change in pending],
        "pins": [(review.pk, batch.pk if batch else None) for review, batch in pins],
        "reason": reason,
    }
    hidden = [("student", str(member.enrollment_id)), ("destination", str(destination.pk))]
    if replacement is not None:
        hidden.append(("replacement", str(replacement.enrollment_id)))
    return {
        "token": token_for(payload),
        "token_payload": payload,
        "reason": reason,
        "enrollment_id": member.enrollment_id,
        "destination_id": destination.pk,
        "replacement_id": replacement.enrollment_id if replacement else None,
        "old_leader": source.leader_id,
        "old_branch": student.branch_id,
        "rows": rows,
        "effects": effects,
        "hidden": hidden,
    }


@transaction.atomic
def admin_move_student(actor, source, destination, enrollment_id, replacement_id, reason, branch=None):
    reason = clean_reason(reason)
    source, destination = _lock_pair(source, destination)
    require(actor, "batch.correct", source)
    if source.pk == destination.pk:
        raise ActionNotAllowed("Choose a different destination Batch.")
    _running(source)
    _open_project(source, f"Batch {source.number}")
    _open_project(destination, f"Batch {destination.number}")
    if not active_mentors(destination.offering).filter(pk=destination.mentor_assignment_id).exists():
        raise ActionNotAllowed("Choose a Batch with an active Mentor.")
    member = (
        source.members.select_related("enrollment__student__user", "enrollment__student__branch")
        .filter(enrollment_id=enrollment_id)
        .first()
    )
    if member is None:
        raise ActionNotAllowed("The student no longer belongs to this Batch.")
    student = Student.objects.select_for_update().select_related("user", "branch").get(pk=member.enrollment.student_id)
    if student.status != Student.Status.ACTIVE:
        raise ActionNotAllowed(f"{student.roll_number} is {student.get_status_display()} and cannot move.")
    if BatchMember.objects.filter(enrollment__student=student).exclude(pk=member.pk).exists():
        raise ActionNotAllowed("This student already belongs to another Batch.")
    home = branch or student.branch
    if destination.offering.branch_id not in (None, home.pk):
        raise ActionNotAllowed(f"Choose a Batch in {home.code}, or a Prime Section.")
    _same_year(source, destination, student)
    others = list(source.members.exclude(pk=member.pk).select_related("enrollment__student__user"))
    if len(others) < MIN_SIZE:
        raise ActionNotAllowed(f"Batch {source.number} would have fewer than {MIN_SIZE} students.")
    previous_leader_id = source.leader_id
    new_leader = source.leader
    if previous_leader_id == student.pk:
        eligible = StudentEnrollment.Eligibility.ELIGIBLE
        replacement = next(
            (row for row in others if row.enrollment_id == replacement_id and row.enrollment.eligibility == eligible),
            None,
        )
        if replacement is None:
            raise ActionNotAllowed("Choose a Leader who stays in this Batch.")
        new_leader = replacement.enrollment.student
    lines, pins = review_plan(student, source, destination)
    apply_seats(student, member, pins)
    pending = BatchChangeRequest.objects.filter(enrollment=member.enrollment, status=BatchChangeRequest.Status.PENDING)
    expired = list(pending.values_list("pk", flat=True))
    expire_change_requests(pending)
    previous_branch = student.branch.code
    if branch is not None and student.branch_id != branch.pk:
        student.branch = branch
    if source.offering_id != destination.offering_id:
        _retarget(member, destination.offering)
        student.current_section = destination.offering.section
        expire_change_requests(
            BatchChangeRequest.objects.filter(status=BatchChangeRequest.Status.PENDING).filter(
                Q(enrollment_id=member.enrollment_id) | Q(replacement_id=member.enrollment_id)
            )
        )
    student.save(update_fields=["branch", "current_section"])
    if previous_leader_id != new_leader.pk:
        source.leader = new_leader
        source.save(update_fields=["leader"])
    member.batch = destination
    member.joined_at = timezone.now()
    member.save(update_fields=["batch", "joined_at"])
    expire_invalid_transfers(source)
    expire_invalid_transfers(destination)
    record(
        actor,
        "batch.admin_move",
        member,
        old={
            "batch": source.pk,
            "section": source.offering.section_id,
            "branch": previous_branch,
            "leader": previous_leader_id,
        },
        new={
            "batch": destination.pk,
            "section": destination.offering.section_id,
            "branch": student.branch.code,
            "leader": new_leader.pk,
            "expired": expired,
            "reviews": lines,
            "reason": reason,
        },
    )
    link = reverse("projects:detail", args=[destination.project.pk])
    student_message = f"You are in Batch {destination.number}, {destination.offering}."
    if previous_branch != student.branch.code:
        student_message = f"Your Branch is now {student.branch.code}. " + student_message
    notify([student.user], "batch.move", student_message, link=link)
    source_mentor = source.mentor_assignment.faculty.user
    if destination.mentor_assignment_id == source.mentor_assignment_id:
        notify(
            [source_mentor],
            "batch.move",
            f"{student.user.full_name} moved from Batch {source.number} to Batch {destination.number}.",
            link=link,
        )
    else:
        notify(
            [source_mentor],
            "batch.move",
            f"{student.user.full_name} left Batch {source.number}.",
            link=reverse("projects:detail", args=[source.project.pk]),
        )
        notify(
            [destination.mentor_assignment.faculty.user],
            "batch.move",
            f"{student.user.full_name} joined Batch {destination.number}.",
            link=link,
        )
    if previous_leader_id == student.pk:
        notify([new_leader.user], "batch.leader", f"You are the Leader of Batch {source.number}.")
    return member
