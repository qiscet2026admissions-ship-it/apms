"""Venues, sessions, Reviewer assignment and publication (BR-124..BR-147, Interface §27–28)."""

import datetime

from django.db import transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Faculty, offering_sort_key
from apps.audit.services import record
from apps.batches.models import Batch, SectionOffering
from apps.batches.services import lock_formation
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.notifications.services import notify

from .models import Review, ReviewerAssignment, ReviewSession, SectionPublication, SessionBatch, Venue
from .policies import allow_timetable, coordinator_year_ids
from .services import lock_review, review_problems

DEFAULT_MINUTES = 120  # BR-124

# Other modules register fn(review, batch) raising ActionNotAllowed when the Reviewer
# may no longer change (e.g. the Reviewer's evaluation is already submitted).
reviewer_change_checks = []
R = Review.Status


def review_batches(review):
    """Every Batch of the review's semester."""
    return Batch.objects.filter(offering__semester=review.semester).select_related(
        "offering__year", "offering__branch", "offering__section", "mentor_assignment__faculty__user"
    )


def reviewer_for(review, batch):
    a = ReviewerAssignment.objects.filter(review=review, batch=batch).select_related("reviewer__user").first()
    return a.reviewer if a else None


# ---------------------------------------------------------------- venues


def save_venue(actor, venue, name, capacity=None, active=True):
    require(actor, "venue.manage")
    venue = venue or Venue()
    venue.name, venue.capacity, venue.active = name.strip(), capacity, active
    venue.save()
    return venue


# ------------------------------------------------------- clash detection


def _people(review, batches):
    """Faculty who must attend: each Batch's Mentor and its Reviewer for this review."""
    people = {}
    for b in batches:
        mentor = b.mentor_assignment.faculty
        people[mentor.pk] = mentor.user.full_name
        reviewer = reviewer_for(review, b)
        if reviewer:
            people[reviewer.pk] = reviewer.user.full_name
    return people


def clashes(review, date, start, end, venue, batches, exclude_session=None):
    """Problems if this sitting overlaps another scheduled session (BR-133)."""
    overlapping = (
        ReviewSession.objects.filter(
            status=ReviewSession.Status.SCHEDULED, date=date, start_time__lt=end, end_time__gt=start
        )
        .exclude(pk=getattr(exclude_session, "pk", None))
        .select_related("venue", "review", "offering__year", "offering__branch", "offering__section")
        .prefetch_related("batches__mentor_assignment__faculty__user")
    )
    mine = _people(review, batches)
    problems = []
    for other in overlapping:
        when = f"{other.start_time:%H:%M}–{other.end_time:%H:%M}"
        if other.venue_id == venue.pk:
            problems.append(f"{venue} is already booked {when} for {other.review} · {other.offering}.")
        theirs = _people(other.review, other.batches.all())
        for pk in mine.keys() & theirs.keys():
            problems.append(f"{mine[pk]} is already in {other.review} · {other.offering} {when}.")
    return problems


def check_session_clashes(sessions):
    sessions = sessions.select_related("review", "venue").prefetch_related("batches__mentor_assignment__faculty__user")
    for session in sessions:
        problems = clashes(
            session.review,
            session.date,
            session.start_time,
            session.end_time,
            session.venue,
            list(session.batches.all()),
            exclude_session=session,
        )
        if problems:
            raise ActionNotAllowed(" ".join(problems))


def _persist_started_formation(offering, review):
    # Preserve BR-70 if a started Review 1 session is rescheduled or cancelled before the next tick.
    unlocked = offering.formation_status != SectionOffering.Status.LOCKED
    if review.number == 1 and unlocked and review_one_started(offering):
        lock_formation(offering)


# --------------------------------------------------------------- sessions


def _check_batches(review, offering, batches, session=None):
    if not batches:
        raise ActionNotAllowed("Choose at least one Batch.")
    for b in batches:
        if b.offering_id != offering.pk:
            raise ActionNotAllowed(f"Batch {b.number} is not in {offering}.")  # BR-125, BR-130
        taken = (
            SessionBatch.objects.filter(batch=b, session__review=review, session__status=ReviewSession.Status.SCHEDULED)
            .exclude(session=session)
            .exists()
        )
        if taken:
            raise ActionNotAllowed(f"Batch {b.number} already has a {review} session.")


def _notify_session(session, title):
    users = set()
    for b in session.batches.select_related("mentor_assignment__faculty__user").prefetch_related(
        "members__enrollment__student__user"
    ):
        users.add(b.mentor_assignment.faculty.user)
        users.update(m.enrollment.student.user for m in b.members.all())
        reviewer = reviewer_for(session.review, b)
        if reviewer:
            users.add(reviewer.user)
    notify(
        list(users),
        "review.session",
        title,
        f"{session.date:%d %b %Y} · {session.start_time:%H:%M}–{session.end_time:%H:%M} · {session.venue}",
        related=session.review,
        link=reverse("reviews:sessions") + f"?review={session.review_id}",
    )


@transaction.atomic
def save_session(actor, review, offering, *, date, start_time, venue, batches, minutes=DEFAULT_MINUTES, session=None):
    """Create or change a session; changes after publication notify everyone involved (BR-132)."""
    review = lock_review(review)
    if not venue.active:
        raise ActionNotAllowed(f"{venue} is not in use.")
    if offering.semester_id != review.semester_id:
        raise ActionNotAllowed("This Section is not in the review's semester.")
    offering = SectionOffering.objects.select_for_update(no_key=True).get(pk=offering.pk)
    allow_timetable(actor, review, offering, "review.schedule")
    if session is not None:
        _persist_started_formation(offering, review)
    batch_ids = [batch.pk for batch in batches]
    current = Batch.objects.select_related("mentor_assignment__faculty__user").in_bulk(batch_ids)
    if len(current) != len(set(batch_ids)):
        raise ActionNotAllowed("A selected Batch was deleted. Choose the Batches for this session again.")
    batches = [current[pk] for pk in batch_ids]
    end_time = (datetime.datetime.combine(date, start_time) + datetime.timedelta(minutes=minutes)).time()
    if end_time <= start_time:
        raise ActionNotAllowed("A session must end on the same day it starts.")
    _check_batches(review, offering, batches, session)
    # Section and Faculty locks also protect single-Batch Mentor reassignments.
    list(Faculty.objects.select_for_update(no_key=True).filter(pk__in=_people(review, batches)).order_by("pk"))
    problems = clashes(review, date, start_time, end_time, venue, batches, exclude_session=session)
    if problems:
        raise ActionNotAllowed(" ".join(problems))
    creating = session is None
    session = session or ReviewSession(review=review, offering=offering)
    session.date, session.start_time, session.end_time, session.venue = date, start_time, end_time, venue
    session.status = ReviewSession.Status.SCHEDULED
    session.save()
    session.batches.set(batches)
    record(
        actor,
        "review.session_" + ("create" if creating else "change"),
        session,
        new={
            "date": date.isoformat(),
            "start": start_time.isoformat(),
            "venue": venue.name,
            "batches": sorted(b.number for b in batches),
        },
    )
    if review.is_published_for(offering):
        _notify_session(session, f"{review} {'scheduled' if creating else 'rescheduled'} for {offering}")
    return session


@transaction.atomic
def cancel_session(actor, session):
    """Cancelled sessions stay visible; no reason is required (BR-134..BR-136)."""
    review = lock_review(session.review)
    offering = SectionOffering.objects.select_for_update(no_key=True).get(pk=session.offering_id)
    allow_timetable(actor, review, offering, "review.schedule")
    _persist_started_formation(offering, session.review)
    session.status = ReviewSession.Status.CANCELLED
    session.save(update_fields=["status"])
    record(actor, "review.session_cancel", session)
    if session.review.is_published_for(session.offering_id):
        _notify_session(session, f"{session.review} session cancelled for {session.offering}")


# ------------------------------------------------------ reviewer assignment


def _check_reviewer(batch, reviewer):
    if reviewer.status != Faculty.Status.ACTIVE or not reviewer.user.has_role(roles.REVIEWER):
        raise ActionNotAllowed(f"{reviewer.user.full_name} is not an active Reviewer.")  # BR-143
    if batch.mentor_assignment.faculty_id == reviewer.pk:
        raise ActionNotAllowed(f"{reviewer.user.full_name} mentors Batch {batch.number} and cannot review it.")


@transaction.atomic
def assign_reviewer(actor, review, batch, reviewer):
    review = lock_review(review)
    offering = SectionOffering.objects.select_for_update(no_key=True).get(pk=batch.offering_id)
    allow_timetable(actor, review, offering, "review.assign_reviewers")
    try:
        batch.refresh_from_db()
    except Batch.DoesNotExist as exc:
        raise ActionNotAllowed("This Batch no longer exists.") from exc
    if batch.offering.semester_id != review.semester_id:
        raise ActionNotAllowed("This Batch is not in the review's semester.")
    reviewer = Faculty.objects.select_for_update(no_key=True).get(pk=reviewer.pk)
    _check_reviewer(batch, reviewer)
    previous = reviewer_for(review, batch)
    if previous and previous.pk == reviewer.pk:
        return
    for check in reviewer_change_checks:
        check(review, batch)
    assignment, _ = ReviewerAssignment.objects.update_or_create(
        review=review, batch=batch, defaults={"reviewer": reviewer, "assigned_by": actor}
    )
    sessions = ReviewSession.objects.filter(review=review, batches=batch, status=ReviewSession.Status.SCHEDULED)
    check_session_clashes(sessions)
    record(
        actor,
        "review.reviewer_assign",
        assignment,
        old={"reviewer": previous.employee_id if previous else None},
        new={"reviewer": reviewer.employee_id},
    )
    if review.is_published_for(batch.offering_id):
        notify(
            [reviewer.user],
            "review.reviewer_assigned",
            f"You review Batch {batch.number} of {batch.offering} in {review}",
            link=reverse("projects:detail", args=[batch.project.pk]),
        )
    return assignment


def assign_by_mentor(actor, review, mentor, reviewer):
    """Give every Batch of one Mentor in this semester the same Reviewer (BR-141).

    A coordinator's write covers only unpublished Batches in the years they coordinate.
    """
    batches = list(review_batches(review).filter(mentor_assignment__faculty=mentor, mentor_assignment__active=True))
    if not batches:
        raise ActionNotAllowed(f"{mentor.user.full_name} has no Batches this semester.")
    if not can(actor, "review.assign_reviewers", review):
        published = set(review.publications.values_list("offering_id", flat=True))
        years = coordinator_year_ids(actor)
        batches = [b for b in batches if b.offering.year_id in years and b.offering_id not in published]
        if not batches:
            raise ActionNotAllowed(
                f"No unpublished Batch of {mentor.user.full_name} is in a year you coordinate."
            )
    with transaction.atomic():
        for b in batches:
            assign_reviewer(actor, review, b, reviewer)
    return len(batches)


def copy_assignments(actor, review, source):
    """Copy Reviewer assignments from another review, then adjust (BR-142).

    Head and Admin only. A coordinator prepares Reviewers Batch by Batch.

    From the same semester the Batch-by-Batch assignments are copied. From the other semester
    (Semester II starts with new Batches) the pattern is copied instead: each Mentor's Batches
    get the Reviewer that Mentor's Batches had in the source review (BR-268).
    """
    require(actor, "review.assign_reviewers", review)
    if source.semester.academic_year_id != review.semester.academic_year_id:
        raise ActionNotAllowed("Copy Reviewers only within the same academic year.")
    if source.semester_id == review.semester_id:
        pairs = [(a.batch, a.reviewer) for a in source.reviewer_assignments.select_related("batch", "reviewer__user")]
    else:
        pairs = [(b, reviewer) for b, reviewer in _pattern_pairs(review, source)]
    copied, skipped = 0, []
    with transaction.atomic():
        for batch, reviewer in pairs:
            try:
                assign_reviewer(actor, review, batch, reviewer)
                copied += 1
            except ActionNotAllowed as exc:
                skipped.append(exc.reason)
    return copied, skipped


def _pattern_pairs(review, source):
    """(Batch of this review, Reviewer) from the Mentor → Reviewer pattern of the source review."""
    from collections import Counter

    votes = {}
    for a in source.reviewer_assignments.select_related("batch__mentor_assignment__faculty", "reviewer__user"):
        votes.setdefault(a.batch.mentor_assignment.faculty_id, Counter())[a.reviewer] += 1
    pattern = {mentor: counter.most_common(1)[0][0] for mentor, counter in votes.items()}
    for batch in review_batches(review).filter(mentor_assignment__active=True):
        reviewer = pattern.get(batch.mentor_assignment.faculty_id)
        if reviewer is not None:
            yield batch, reviewer


def reviewer_duties(faculty):
    """faculty_duty_checks: open review assignments block deactivation (BR-43)."""
    open_ = (
        ReviewerAssignment.objects.filter(reviewer=faculty)
        .exclude(review__status=R.COMPLETED)
        .exclude(review__semester__academic_year__status="ARCHIVED")
        .select_related("review", "batch__offering__year", "batch__offering__branch", "batch__offering__section")
    )
    return [f"Reviewer of Batch {a.batch.number}, {a.batch.offering} in {a.review}" for a in open_]


def is_assigned_reviewer(user, project):
    """projects.project_viewers: an assigned Reviewer can open the Batch's project (SRS §26)."""
    return ReviewerAssignment.objects.filter(
        batch=project.batch, reviewer__user=user, review__semester__academic_year__status="ACTIVE"
    ).exists()


# ------------------------------------------------------------ publication


def section_readiness(review):
    """Per Section: what blocks publication, and whether it is published (BR-145, BR-146, D-06)."""
    rows = []
    published = {p.offering_id: p for p in review.publications.select_related("published_by")}
    # Every Section's Batches, scheduled sessions and Reviewers in three queries, not three per Section.
    by_offering = {}
    for b in (
        Batch.objects.filter(offering__semester=review.semester)
        .select_related("mentor_assignment", "offering__year", "offering__branch", "offering__section")
        .order_by("offering_id", "number")
    ):
        by_offering.setdefault(b.offering_id, []).append(b)
    all_scheduled = set(
        SessionBatch.objects.filter(
            session__review=review,
            session__status=ReviewSession.Status.SCHEDULED,
            batch__offering__semester=review.semester,
        ).values_list("batch_id", flat=True)
    )
    all_assigned = set(
        review.reviewer_assignments.filter(batch__offering__semester=review.semester).values_list("batch_id", flat=True)
    )
    for batches in sorted(by_offering.values(), key=lambda bs: offering_sort_key(bs[0].offering)):
        offering = batches[0].offering
        scheduled = {b.pk for b in batches if b.pk in all_scheduled}
        assigned = {b.pk for b in batches if b.pk in all_assigned}
        problems, needs = [], []  # `needs`: one key per problem, so pages can count Sections by problem
        if offering.formation_status == SectionOffering.Status.OPEN:
            problems.append("Batches are not finalised.")
            needs.append("formation")
        no_mentor = [b.number for b in batches if not b.mentor_assignment.active]
        if no_mentor:
            problems.append(f"No active Mentor for Batch {', '.join(map(str, no_mentor))}.")  # BR-146
            needs.append("mentor")
        unscheduled = [b.number for b in batches if b.pk not in scheduled]
        if len(unscheduled) == len(batches):
            problems.append("No Batch has a session yet.")
            needs.append("sessions_none")
        elif unscheduled:
            problems.append(f"No session for Batch {', '.join(map(str, unscheduled))}.")
            needs.append("sessions_some")
        if review.reviewer_evaluates:
            missing = [b.number for b in batches if b.pk not in assigned]
            if len(missing) == len(batches):
                problems.append("No Batch has a Reviewer yet.")
                needs.append("reviewers_none")
            elif missing:
                problems.append(f"No Reviewer for Batch {', '.join(map(str, missing))}.")
                needs.append("reviewers_some")
        rows.append(
            {
                "offering": offering,
                "batches": len(batches),
                "scheduled": len(scheduled),
                "assigned": len(assigned),
                "problems": problems,
                "needs": needs,
                "publication": published.get(offering.pk),
            }
        )
    return rows


def publish_problems(review, offering=None, rows=None):
    """What blocks publishing the review for one Section, or for any Section when none is given."""
    problems = list(review_problems(review)) if review.is_configurable else []
    rows = section_readiness(review) if rows is None else rows
    if not rows:
        problems.append("No Section has Batches yet.")
    for row in rows:
        if offering is None or row["offering"].pk == offering.pk:
            problems.extend(f"{row['offering']}: {p}" for p in row["problems"])
    return problems


def ready_sections(review, rows=None):
    """Sections that can be published now."""
    if review.is_configurable and review_problems(review):
        return []
    rows = section_readiness(review) if rows is None else rows
    return [r["offering"] for r in rows if not r["problems"] and not r["publication"]]


@transaction.atomic
def publish(actor, review, offering, rows=None):
    """Publish schedule and rubric for one Section and notify its people (BR-137, BR-147, D-06).

    The first Section's publication fixes the review's scoring and rubric for every Section.
    `rows` is a section_readiness() result computed in this transaction (publish_ready reuses one).
    """
    lock_review(review)
    require(actor, "review.publish", review)
    if review.is_published_for(offering):
        raise ActionNotAllowed(f"{review} is already scheduled for {offering}.")
    problems = publish_problems(review, offering, rows)
    if problems:
        raise ActionNotAllowed("Not ready to schedule: " + " ".join(problems))
    SectionPublication.objects.create(review=review, offering=offering, published_by=actor)
    if review.status == R.CONFIGURATION:
        review.status, review.published_at = R.PUBLISHED, timezone.now()
        review.save(update_fields=["status", "published_at"])
    record(actor, "review.publish", review, new={"section": str(offering)})
    for session in review.sessions.filter(offering=offering, status=ReviewSession.Status.SCHEDULED):
        _notify_session(session, f"{review} scheduled for {offering}")
    return review


def publish_ready(actor, review):
    """Publish every Section that is ready; returns them.

    Readiness is computed once: publishing one Section changes no other Section's sessions, Reviewers or
    Batches, and publish() still checks each Section's own row and its publication.
    """
    with transaction.atomic():
        lock_review(review)
        rows = section_readiness(review)
        sections = ready_sections(review, rows)
        if not sections:
            raise ActionNotAllowed("No Section is ready to schedule: " + " ".join(publish_problems(review, rows=rows)))
        for offering in sections:
            publish(actor, review, offering, rows=rows)
    return sections


# ------------------------------------------------------- review start


def batch_session(review, batch):
    """The Batch's scheduled session for this review, or None."""
    return (
        ReviewSession.objects.filter(review=review, batches=batch, status=ReviewSession.Status.SCHEDULED)
        .order_by("date", "start_time")
        .first()
    )


def started_batches(review, batch_ids, now=None):
    """The Batches whose first scheduled session of this review has started, in one query (see marking_closed)."""
    now = now or timezone.now()
    first = {}
    for batch_id, date, start in (
        ReviewSession.objects.filter(review=review, batches__in=batch_ids, status=ReviewSession.Status.SCHEDULED)
        .values_list("batches", "date", "start_time")
        .order_by("date", "start_time")
    ):
        first.setdefault(batch_id, timezone.make_aware(datetime.datetime.combine(date, start)))
    return {b for b, starts in first.items() if starts <= now}


def marking_closed(review, batch, now=None):
    """Why marks cannot be entered yet, or None once the Batch's session has started (T-01)."""
    session = batch_session(review, batch)
    if session is None:
        return f"Batch {batch.number} has no {review} session yet. Marks open when its session starts."
    starts = timezone.make_aware(datetime.datetime.combine(session.date, session.start_time))
    if starts > (now or timezone.now()):
        return f"Marks open when Batch {batch.number}'s {review} session starts ({starts:%a %d %b, %H:%M})."
    return None


def sections_started(offering_ids, now=None):
    """Which of these Sections have had a published Review 1 session begin (BR-70)."""
    now = timezone.localtime(now or timezone.now())
    sessions = ReviewSession.objects.filter(
        review__number=1,
        review__publications__offering=F("offering"),
        offering__in=offering_ids,
        status=ReviewSession.Status.SCHEDULED,
        date__lte=now.date(),
    ).values_list("offering", "date", "start_time")
    return {pk for pk, date, start in sessions if date < now.date() or start <= now.time()}


def review_one_started(offering, now=None):
    """batches.policies.review_one_started, for one Section."""
    return offering.pk in sections_started([offering.pk], now)


def lock_started_formations(now=None):
    """Review 1 has begun for a Section once its first session starts: lock its Batches (BR-70)."""
    now = timezone.localtime(now or timezone.now())
    locked = 0
    sessions = (
        ReviewSession.objects.filter(review__number=1, status=ReviewSession.Status.SCHEDULED, date__lte=now.date())
        .exclude(offering__formation_status=SectionOffering.Status.LOCKED)
        .filter(review__publications__offering=F("offering"))
        .select_related("offering")
    )
    for s in sessions:
        if (s.date < now.date() or s.start_time <= now.time()) and lock_formation(s.offering):
            locked += 1
    return locked
