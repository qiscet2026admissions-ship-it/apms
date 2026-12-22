"""Which Batch assesses a student for one review after an Admin move.

A row exists only when that Batch is no longer the student's current Batch.
Mentor transfers do not create rows. A later move keeps a row whose session
had already started.
"""

from django.db.models import Q
from django.utils import timezone

from apps.batches.models import BatchMember
from apps.results.models import ResultRelease
from apps.reviews.models import ReviewSession

from .models import ReviewSeat


def seat_split(review_id, batch_id, current_ids, evaluation=None):
    """Members pinned to this Batch who have left, and current members pinned to another Batch."""
    if not review_id or not batch_id:
        return [], set()
    current_ids = set(current_ids)
    key = (review_id, batch_id, frozenset(current_ids))
    cached = getattr(evaluation, "_seat_split", None)
    if cached is not None and cached[0] == key:
        return cached[1]
    here, away = [], set()
    for seat in _seat_rows(evaluation, review_id, batch_id, current_ids):
        if seat.batch_id == batch_id and seat.member_id not in current_ids:
            here.append(seat.member)
        elif seat.batch_id != batch_id and seat.member_id in current_ids:
            away.add(seat.member_id)
    here.sort(key=lambda member: member.enrollment.student.roll_number)
    result = (here, away)
    if evaluation is not None:
        evaluation._seat_split = (key, result)
    return result


def _seat_rows(evaluation, review_id, batch_id, current_ids):
    review = None if evaluation is None else evaluation._state.fields_cache.get("review")
    prefetched = getattr(review, "_prefetched_objects_cache", {}) if review is not None else {}
    if "seats" in prefetched:
        return [seat for seat in review.seats.all() if seat.batch_id == batch_id or seat.member_id in current_ids]
    query = Q(batch_id=batch_id)
    if current_ids:
        query |= Q(member_id__in=current_ids)
    return (
        ReviewSeat.objects.filter(review_id=review_id).filter(query).select_related("member__enrollment__student__user")
    )


def _started(review, batch, now):
    from apps.reviews.scheduling import started_batches

    return batch.pk in started_batches(review, [batch.pk], now)


def _when(review, batch):
    session = (
        ReviewSession.objects.filter(review=review, batches=batch, status=ReviewSession.Status.SCHEDULED)
        .order_by("date", "start_time")
        .first()
    )
    if session is None:
        return "No session is scheduled."
    return f"Session {session.date:%a %d %b} {session.start_time:%H:%M}, {session.venue.name}."


def review_plan(student, source, destination, now=None):
    """Per review: the Batch that will assess the student, and the lines for the preview.

    `batch` is None when the destination assesses that review and any old row should be removed.
    """
    now = now or timezone.now()
    reviews = list(source.offering.semester.reviews.order_by("number"))
    existing = {
        seat.review_id: seat
        for seat in ReviewSeat.objects.filter(student=student, review__in=reviews).select_related("batch")
    }
    lines, pins = [], []
    for review in reviews:
        seat = existing.get(review.pk)
        # A seat already records the original Batch. A later move or a rescheduled
        # session must not hand that review to the destination.
        if seat is not None:
            responsible = seat.batch
            keep = True
        else:
            responsible = source
            keep = _started(review, source, now) or _started(review, destination, now)
        if keep:
            released = ResultRelease.objects.filter(review=review, offering_id=responsible.offering_id).exists()
            if released:
                lines.append(
                    f"{review.name} stays with {responsible.offering} · Batch {responsible.number}. "
                    "The released marks stay there."
                )
            else:
                lines.append(
                    f"{review.name} stays with {responsible.offering} · Batch {responsible.number}. "
                    f"{_when(review, responsible)}"
                )
            pins.append((review, responsible))
        else:
            lines.append(
                f"{review.name} is assessed with {destination.offering} · Batch {destination.number}. "
                f"{_when(review, destination)}"
            )
            pins.append((review, None))
    return lines, pins


def apply_seats(student, member, pins):
    for review, batch in pins:
        if batch is None:
            ReviewSeat.objects.filter(student=student, review=review).delete()
            continue
        ReviewSeat.objects.update_or_create(
            student=student,
            review=review,
            defaults={"batch": batch, "member": member},
        )


def personal_released(member, current_batch):
    """Released reviews this student still owns on another Batch, oldest first."""
    seats = (
        ReviewSeat.objects.filter(member=member)
        .exclude(batch=current_batch)
        .select_related("batch__offering__year", "batch__offering__branch", "batch__offering__section", "review")
        .order_by("review__number")
    )
    released = set(
        ResultRelease.objects.filter(
            review_id__in=[seat.review_id for seat in seats],
            offering_id__in=[seat.batch.offering_id for seat in seats],
        ).values_list("review_id", "offering_id")
    )
    return [seat for seat in seats if (seat.review_id, seat.batch.offering_id) in released]


def student_next_session(project, user):
    """The next session this student attends. An Admin move can leave a review on the previous Batch."""
    member = BatchMember.objects.filter(batch=project.batch, enrollment__student__user=user).first()
    if member is None:
        return None
    today = timezone.localdate()
    seated = {
        seat.review_id: seat
        for seat in ReviewSeat.objects.filter(member=member)
        .exclude(batch=project.batch)
        .select_related("batch", "review")
    }
    sessions = [
        session
        for session in ReviewSession.objects.filter(
            batches=project.batch,
            review__publications__offering=project.batch.offering,
            status=ReviewSession.Status.SCHEDULED,
            date__gte=today,
        )
        .exclude(review__releases__offering=project.batch.offering)
        .select_related("review", "venue")
        if session.review_id not in seated
    ]
    for seat in seated.values():
        if ResultRelease.objects.filter(review_id=seat.review_id, offering_id=seat.batch.offering_id).exists():
            continue
        session = (
            ReviewSession.objects.filter(
                batches=seat.batch,
                review_id=seat.review_id,
                review__publications__offering=seat.batch.offering,
                status=ReviewSession.Status.SCHEDULED,
                date__gte=today,
            )
            .select_related("review", "venue")
            .order_by("date", "start_time")
            .first()
        )
        if session is not None:
            sessions.append(session)
    sessions.sort(key=lambda session: (session.date, session.start_time))
    return sessions[0] if sessions else None
