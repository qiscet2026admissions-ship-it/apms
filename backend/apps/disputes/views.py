import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.projects.models import Project
from apps.reviews.models import Review
from apps.years.access import closed_semesters
from apps.years.models import MilestoneDefinition

from . import services
from .models import Challenge
from .policies import side_of


def _pair(request, project):
    milestone_id = request.POST.get("milestone") or None
    milestone = (
        get_object_or_404(MilestoneDefinition, pk=milestone_id, semester=project.semester) if milestone_id else None
    )
    try:
        trl = int(request.POST.get("trl", ""))
    except ValueError:
        raise ActionNotAllowed("Choose a TRL.") from None
    return milestone, trl


@login_required
def challenge_list(request):
    user = request.user
    if user.has_role(roles.HOD):
        raise ActionNotAllowed("Your role does not allow this action.")
    qs = Challenge.objects.filter(review__semester__academic_year__status="ACTIVE").select_related(
        "review",
        "project__batch__offering__year",
        "project__batch__offering__branch",
        "project__batch__offering__section",
        "project__batch__mentor_assignment__faculty__user",
        "reviewer__user",
    )
    if not (user.has_role(roles.HEAD) or user.has_role(roles.ADMIN)):
        closed = closed_semesters("review__semester__")
        current = Q(reviewer__user=user) | Q(
            project__batch__mentor_assignment__faculty__user=user, project__batch__mentor_assignment__active=True
        )
        visible = ~closed & current
        if user.has_role(roles.MENTOR):
            visible |= closed & Q(project__batch__mentor_assignment__faculty__user=user)
        qs = qs.filter(visible)
    challenges = list(qs)
    for c in challenges:
        c.mentor_pair, c.reviewer_pair = c.current("MENTOR"), c.current("REVIEWER")
    return render(
        request,
        "disputes/list.html",
        {"open": [c for c in challenges if c.is_open], "resolved": [c for c in challenges if not c.is_open]},
    )


@login_required
def challenge_detail(request, pk):
    challenge = get_object_or_404(
        Challenge.objects.select_related(
            "review", "project__batch__offering", "reviewer__user", "original_milestone", "final_milestone"
        ),
        pk=pk,
    )
    require(request.user, "dispute.view", challenge)
    project = challenge.project
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "propose":
                services.propose(request.user, challenge, *_pair(request, project))
            elif action == "accept":
                services.accept(request.user, challenge)
            elif action == "cite":
                from apps.projects.deliverable_models import DeliverableSubmissionItem
                from apps.projects.deliverables import cite

                source = get_object_or_404(DeliverableSubmissionItem, pk=request.POST.get("source"))
                cite(request.user, challenge, source)
                messages.success(request, "Evidence cited.")
            elif action in ("deadline", "remind"):
                if action == "remind":
                    services.remind(request.user, challenge)
                    messages.success(request, "Reminder sent to the Mentor and Reviewer.")
                else:
                    services.set_deadline(
                        request.user, challenge, datetime.date.fromisoformat(request.POST.get("date", ""))
                    )
                    messages.success(request, "Resolve-by date saved.")
            challenge.refresh_from_db()
            if action in ("propose", "accept"):
                messages.success(
                    request,
                    "Values agreed. The issue is resolved." if not challenge.is_open else "Your proposal is recorded.",
                )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        except ValueError:
            messages.error(request, "Choose a date.")
        return redirect("disputes:detail", challenge.pk)
    side = side_of(request.user, challenge)
    mentor, reviewer = challenge.current("MENTOR"), challenge.current("REVIEWER")
    mine = mentor if side == "MENTOR" else reviewer if side == "REVIEWER" else None
    theirs = reviewer if side == "MENTOR" else mentor if side == "REVIEWER" else None
    return render(
        request,
        "disputes/detail.html",
        {
            "c": challenge,
            "project": project,
            "mentor": mentor,
            "reviewer": reviewer,
            "side": side,
            "mine": mine,
            "theirs": theirs,
            "choices": services.milestone_choices(project),
            "history": challenge.proposals.select_related("faculty__user", "milestone").order_by("-proposed_at"),
            "may_propose": can(request.user, "dispute.propose", challenge),
            "may_manage": can(request.user, "dispute.manage_deadline", challenge),
            "evidence": _evidence(project) if challenge.is_open else [],
        },
    )


def _evidence(project):
    from apps.projects.deliverables import citation_sources

    return list(citation_sources(project))


@login_required
def raise_challenge(request, project_id):
    project = get_object_or_404(Project.objects.select_related("batch__offering__semester"), pk=project_id)
    require(request.user, "project.view", project)
    if project.is_closed or project.semester.is_closed:
        raise ActionNotAllowed("This project is closed to new challenges.")
    reviews = [
        a.review
        for a in project.batch.reviewer_assignments.filter(reviewer__user=request.user).select_related("review")
        if a.review.status != "COMPLETED"
        and a.review.is_published_for(project.batch.offering_id)
        and not a.review.challenges.filter(project=project).exists()
    ]
    if not reviews:
        messages.error(request, "You have no open review of this Batch to challenge.")
        return redirect("projects:detail", project.pk)
    if request.method == "POST":
        try:
            review = get_object_or_404(Review, pk=request.POST.get("review"), pk__in=[r.pk for r in reviews])
            challenge = services.raise_challenge(request.user, review, project, *_pair(request, project))
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        else:
            messages.success(request, "Challenge raised. The Mentor has been notified.")
            return redirect("disputes:detail", challenge.pk)
    milestone, trl = services.current_values(project)
    return render(
        request,
        "disputes/raise.html",
        {
            "project": project,
            "reviews": reviews,
            "choices": services.milestone_choices(project),
            "current_milestone": milestone,
            "current_trl": trl,
        },
    )
