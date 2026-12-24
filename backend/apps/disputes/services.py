"""Milestone/TRL challenges (UC-14, BR-195..BR-212)."""

import datetime

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit.services import record
from apps.core.permissions import ActionNotAllowed, can, require
from apps.notifications.services import notify
from apps.projects import services as projects
from apps.projects.models import MilestoneProgress
from apps.reviews.models import Review
from apps.years.services import end_of_day

from .models import Challenge, Proposal
from .policies import side_of

U = Challenge.Status.UNRESOLVED


# ------------------------------------------------------------ current values


def current_values(project):
    """The Mentor's present pair: (highest approved milestone or None, TRL)."""
    approved = (
        project.milestones.filter(status=MilestoneProgress.Status.APPROVED)
        .select_related("definition")
        .order_by("-definition__sequence_no")
        .first()
    )
    return (approved.definition if approved else None), project.current_trl


def milestone_choices(project):
    return list(project.semester.milestones.filter(active=True).order_by("sequence_no"))


def _label(milestone, trl):
    return f"{f'M{milestone.sequence_no}' if milestone else 'no milestone'} · TRL {trl}"


def _check_pair(project, milestone, trl):
    if not 1 <= trl <= 9:
        raise ActionNotAllowed("TRL must be between 1 and 9.")
    if milestone is not None and milestone not in milestone_choices(project):
        raise ActionNotAllowed("Choose an active milestone of this semester.")


def _people(challenge):
    reviewer = challenge.review.reviewer_assignments.filter(batch=challenge.project.batch).first()
    users = [projects.mentor_user(challenge.project)]
    if reviewer:
        users.append(reviewer.reviewer.user)
    return users


def _link(challenge):
    return reverse("disputes:detail", args=[challenge.pk])


# --------------------------------------------------------------- lifecycle


@transaction.atomic
def raise_challenge(actor, review, project, milestone, trl):
    """An assigned Reviewer challenges the Mentor's pair (BR-195..BR-199)."""
    project = projects.lock_milestone_project(project)
    review.refresh_from_db(fields=["status"])
    if review.semester_id != project.semester.pk or project.semester.is_closed or project.is_closed:
        raise ActionNotAllowed("This project is closed to challenges for this review.")
    assignment = review.reviewer_assignments.filter(batch=project.batch, reviewer__user=actor).first()
    if assignment is None:
        raise ActionNotAllowed("Only the Batch's assigned Reviewer for this review can raise a challenge.")
    if review.status == Review.Status.COMPLETED or not review.is_published_for(project.batch.offering_id):
        raise ActionNotAllowed(f"{review} is not open for challenges.")
    _check_pair(project, milestone, trl)
    mentor_milestone, mentor_trl = current_values(project)
    if (getattr(milestone, "pk", None), trl) == (getattr(mentor_milestone, "pk", None), mentor_trl):
        raise ActionNotAllowed("Your values match the Mentor's; there is nothing to challenge.")
    try:
        with transaction.atomic():
            challenge = Challenge.objects.create(
                review=review,
                project=project,
                reviewer=assignment.reviewer,
                original_milestone=mentor_milestone,
                original_trl=mentor_trl,
            )
    except IntegrityError as exc:
        raise ActionNotAllowed(f"Batch {project.batch.number} already has a challenge in {review}.") from exc
    Proposal.objects.create(
        challenge=challenge,
        side="MENTOR",
        faculty=project.batch.mentor_assignment.faculty,
        milestone=mentor_milestone,
        trl=mentor_trl,
    )
    Proposal.objects.create(
        challenge=challenge, side="REVIEWER", faculty=assignment.reviewer, milestone=milestone, trl=trl
    )
    record(
        actor,
        "dispute.raise",
        challenge,
        old={"pair": _label(mentor_milestone, mentor_trl)},
        new={"pair": _label(milestone, trl)},
    )
    notify(
        [projects.mentor_user(project)],
        "dispute.raised",
        f"Reviewer challenged Batch {project.batch.number}'s Milestone/TRL in {review}",
        f"Reviewer proposes {_label(milestone, trl)}; you have {_label(mentor_milestone, mentor_trl)}.",
        related=challenge,
        link=_link(challenge),
    )
    notify(
        projects.members(project),
        "dispute.status",
        f"Milestone/TRL for {review} is under review",
        related=challenge,
        link=projects.url(project),
    )
    return challenge


@transaction.atomic
def propose(actor, challenge, milestone, trl):
    """Mentor or Reviewer proposes a pair; matching pairs resolve the issue (BR-200, BR-202)."""
    project = projects.lock_milestone_project(challenge.project)
    challenge = Challenge.objects.select_for_update().get(pk=challenge.pk)
    challenge.project = project
    require(actor, "dispute.propose", challenge)
    _check_pair(challenge.project, milestone, trl)
    side = side_of(actor, challenge)
    if side is None:
        raise ActionNotAllowed("Only this Batch's Mentor and Reviewer can propose values.")
    challenge.proposals.filter(side=side, active=True).update(active=False)
    faculty = actor.faculty
    Proposal.objects.create(challenge=challenge, side=side, faculty=faculty, milestone=milestone, trl=trl)
    mentor, reviewer = challenge.current("MENTOR"), challenge.current("REVIEWER")
    if mentor and reviewer and mentor.pair == reviewer.pair:
        return _resolve(actor, challenge, mentor.milestone, mentor.trl)
    other = [u for u in _people(challenge) if u.pk != actor.pk]
    notify(
        other,
        "dispute.proposal",
        f"New Milestone/TRL proposal for Batch {challenge.project.batch.number}",
        f"{side.title()} proposes {_label(milestone, trl)}.",
        related=challenge,
        link=_link(challenge),
    )
    return challenge


def accept(actor, challenge):
    """Accept the other side's current pair."""
    side = side_of(actor, challenge)
    other = challenge.current("REVIEWER" if side == "MENTOR" else "MENTOR")
    if other is None:
        raise ActionNotAllowed("There is no proposal to accept.")
    return propose(actor, challenge, other.milestone, other.trl)


def _resolve(actor, challenge, milestone, trl):
    """Both pairs match: fix them for this review and apply them to the project (BR-202, BR-203)."""
    now = timezone.now()
    challenge.status, challenge.resolved_at = Challenge.Status.RESOLVED, now
    challenge.final_milestone, challenge.final_trl = milestone, trl
    challenge.save()
    project = challenge.project
    projects.ensure_progress(project)
    project = projects.lock_milestone_project(project)
    cutoff = milestone.sequence_no if milestone else 0
    reason = f"Agreed during the Milestone/TRL challenge for {challenge.review}."
    approved = []
    changed = {"trl"} if project.current_trl != trl else set()
    for row in project.milestones.select_related("definition").order_by("-definition__sequence_no"):
        if row.definition.sequence_no > cutoff and row.is_approved:
            row.project = project
            projects._clear_approval(actor, row, reason, notify_batch=False)
            changed.add("milestones")
    for row in project.milestones.select_related("definition", "project").order_by("definition__sequence_no"):
        if row.definition.sequence_no <= cutoff and not row.is_approved:
            row.project = project
            projects.settle_milestone(actor, row, now)
            approved.append(row)
    if approved:
        changed.add("milestones")
        projects._maybe_restart_clock(project, approved, now, actor=actor)
    project.current_trl, project.trl_updated_at = trl, now
    project.save(update_fields=["current_trl", "trl_updated_at"])
    record(actor, "dispute.resolve", challenge, new={"pair": _label(milestone, trl)})
    notify(
        _people(challenge) + projects.members(project),
        "dispute.resolved",
        f"Milestone/TRL agreed for Batch {project.batch.number}: {_label(milestone, trl)}",
        related=challenge,
        link=projects.url(project),
    )
    if changed:
        projects.tell_followers(
            actor,
            project,
            changed,
            "Milestone and TRL agreed after a challenge",
            "milestones",
            told=_people(challenge) + projects.members(project),
        )
    return challenge


# ------------------------------------------------------- deadline, reminders


def set_deadline(actor, challenge, date):
    """Head sets or extends the resolution deadline (BR-210)."""
    require(actor, "dispute.manage_deadline", challenge)
    deadline = end_of_day(date)
    if deadline < timezone.now():
        raise ActionNotAllowed("Choose a date in the future.")
    challenge.resolution_deadline, challenge.reminder_sent_at = deadline, None
    challenge.save(update_fields=["resolution_deadline", "reminder_sent_at"])
    record(actor, "dispute.deadline", challenge, new={"deadline": date.isoformat()})
    notify(
        _people(challenge),
        "dispute.deadline",
        f"Resolve Batch {challenge.project.batch.number}'s Milestone/TRL by {date:%d %b %Y}",
        related=challenge,
        link=_link(challenge),
    )


def remind(actor, challenge):
    """Head's manual reminder (BR-212)."""
    require(actor, "dispute.manage_deadline", challenge)
    notify(
        _people(challenge),
        "dispute.reminder",
        f"Reminder: agree Batch {challenge.project.batch.number}'s Milestone/TRL",
        related=challenge,
        link=_link(challenge),
    )


def send_due_reminders(now=None):
    """Automatic reminder one day before the resolution deadline (BR-211). Run by the scheduler."""
    now = timezone.localtime(now or timezone.now())
    tomorrow = now.date() + datetime.timedelta(days=1)
    sent = 0
    for c in Challenge.objects.filter(status=U, reminder_sent_at__isnull=True, resolution_deadline__isnull=False):
        if timezone.localtime(c.resolution_deadline).date() <= tomorrow:
            notify(
                _people(c),
                "dispute.reminder",
                f"Due tomorrow: agree Batch {c.project.batch.number}'s Milestone/TRL",
                related=c,
                link=_link(c),
            )
            c.reminder_sent_at = now
            c.save(update_fields=["reminder_sent_at"])
            sent += 1
    return sent


# ------------------------------------------------------------- effects


def open_challenge_reason(project):
    """projects blockers: the Mentor cannot change the disputed values meanwhile."""
    if Challenge.objects.filter(project=project, status=U).exists():
        return "A Milestone/TRL challenge is open for this Batch. Agree the values on the Issues page first."
    return None


def has_open_challenge(project):
    """Ranking: Milestone and TRL contribute 0 while unresolved (BR-208)."""
    return Challenge.objects.filter(project=project, status=U).exists()


def unresolved_in_offering(offering):
    """Result release is blocked for the Section (BR-216)."""
    return Challenge.objects.filter(project__batch__offering=offering, status=U)


def unresolved_counts(offerings):
    """{offering pk: unresolved challenges} for many Sections in one query (results.readiness)."""
    from django.db.models import Count

    return dict(
        Challenge.objects.filter(project__batch__offering__in=offerings, status=U)
        .values_list("project__batch__offering")
        .annotate(n=Count("pk"))
        .order_by()
    )


def unresolved_in_semester(semester):
    """years.completion_checks: no open Milestone/TRL challenge (BR-261, BR-272)."""
    n = Challenge.objects.filter(project__batch__offering__semester=semester, status=U).count()
    return [f"{n} Milestone/TRL issue{'s are' if n != 1 else ' is'} unresolved."] if n else []


def unresolved_in_year(year):
    """Academic-year archiving is blocked (BR-272)."""
    return Challenge.objects.filter(project__batch__offering__semester__academic_year=year, status=U)


def project_note(user, project):
    """projects.PROJECT_NOTES: students see only the status, never the proposals (BR-205..BR-207)."""
    challenge = project.challenges.order_by("-raised_at").first()
    if challenge is None or project.is_closed:  # a finished project keeps it in its history only (T-17)
        return None
    link = reverse("disputes:detail", args=[challenge.pk]) if can(user, "dispute.view", challenge) else ""
    if challenge.is_open:
        return {"label": f"Milestone/TRL for {challenge.review} is unresolved.", "status": "Unresolved", "link": link}
    return {
        "label": f"Milestone/TRL agreed in {challenge.review}: "
        f"{_label(challenge.final_milestone, challenge.final_trl)}.",
        "status": "Resolved",
        "link": link,
    }


def reviewer_action_note(user, project):
    """projects.PROJECT_NOTES: offers the assigned Reviewer a way to challenge, when possible."""
    from apps.reviews.models import ReviewerAssignment

    if project.is_closed or project.semester.is_closed or project.challenges.filter(status=U).exists():
        return None
    open_reviews = (
        ReviewerAssignment.objects.filter(batch=project.batch, reviewer__user=user)
        .filter(review__publications__offering=project.batch.offering_id)
        .exclude(review__status="COMPLETED")
        .exclude(review__challenges__project=project)
    )
    if not open_reviews.exists():
        return None
    return {
        "label": "You review this Batch. If its Milestone or TRL look wrong, you can challenge them.",
        "status": "Info",
        "link": reverse("disputes:raise", args=[project.pk]),
        "link_label": "Challenge Milestone / TRL",
    }
