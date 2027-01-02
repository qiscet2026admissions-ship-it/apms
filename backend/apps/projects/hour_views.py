"""Start project hour: one Section's Batches in a row, Save & next (Mentor dashboard plan, phase 2)."""

import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.batches.models import SectionOffering
from apps.core import roles
from apps.core.permissions import ActionNotAllowed

from . import hours, services, workspace_hour
from .models import ProgressLog
from .views import _progress_form


def _mentor_only(request):
    if roles.current_role(request) != roles.MENTOR:
        raise Http404


@login_required
def start(request):
    """One Section opens its first Batch at once; several ask which Section first."""
    _mentor_only(request)
    offerings = hours.mentor_offerings(request.user)
    if len(offerings) == 1:
        return redirect("projects:hours", offerings[0].pk)
    resume = hours.resumable(request.session, request.user)
    return render(request, "projects/hours_start.html", {"offerings": offerings, "resume": resume})


def _choices(project, current):
    """The optional Milestone and Review links, with the same suggestions as the project page."""
    milestones = list(project.milestones.filter(definition__active=True).select_related("definition"))
    reviews = list(services.progress_reviews(project))
    upcoming, completed = services.progress_review_suggestions(project)
    return (
        (
            "milestones",
            "Milestones",
            [
                {
                    "pk": row.pk,
                    "label": str(row.definition),
                    "suggestion": "Current Milestone" if current and row.pk == current.pk else "",
                }
                for row in milestones
            ],
        ),
        (
            "reviews",
            "Reviews",
            [
                {
                    "pk": review.pk,
                    "label": review.name,
                    "suggestion": "Next scheduled Review"
                    if review.pk == upcoming
                    else "Most recent completed Review"
                    if review.pk == completed
                    else "",
                }
                for review in reviews
            ],
        ),
    )


@login_required
def run(request, offering_pk):
    _mentor_only(request)
    offering = get_object_or_404(
        SectionOffering.objects.select_related("year", "branch", "section", "semester"), pk=offering_pk
    )
    if request.GET.get("new") == "1":
        hours.clear_run(request.session, offering)
        return redirect("projects:hours", offering.pk)
    projects = hours.projects_for(request.user, offering)
    if not projects:  # not this Mentor's Section, or nothing left to record here
        messages.info(request, f"No Batches in {offering} take a project hour from you now.")
        return redirect("dashboard:home")
    data = hours.run(request.session, offering)
    done = hours.covered(data, projects)
    by_pk = {p.pk: p for p in projects}
    asked = by_pk.get(_int(request.POST.get("project") if request.method == "POST" else request.GET.get("batch")))
    bound = None
    error = ""
    if request.method == "POST":
        if asked is None:  # reassigned or closed since the page opened: the save is refused
            messages.error(request, "That Batch no longer takes a project hour from you. Choose another.")
            return redirect("projects:hours", offering.pk)
        try:
            log = done.get(asked.pk)
            if log is not None:  # back on an entry this run already saved: correct it, do not add another
                services.edit_progress(request.user, log, request.POST)
            else:
                log = services.add_progress(request.user, asked, request.POST)
        except ActionNotAllowed as exc:
            error, bound = str(exc), request.POST
        else:
            data["logs"][str(asked.pk)] = log.pk
            hours.save_run(request.session, offering, data)
            done[asked.pk] = log
            following = hours.next_project(projects, done, after=asked.pk)
            if following is None:
                return redirect(reverse("projects:hours", args=[offering.pk]) + "?finished=1")
            return redirect(reverse("projects:hours", args=[offering.pk]) + f"?batch={following.pk}")
    finished = request.GET.get("finished") == "1" or (asked is None and len(done) == len(projects))
    project = asked or (None if finished else hours.next_project(projects, done))
    ctx = {
        "offering": offering,
        "projects": [{"project": p, "covered": p.pk in done} for p in projects],
        "covered_count": len(done),
        "total": len(projects),
        "remaining": [p for p in projects if p.pk not in done],
        "finished": project is None,
        "project": project,
        "error": error,
    }
    if project is not None:
        summary = services.progress_summary(project)
        members = services._batch_students(project)
        log = done.get(project.pk)
        choices = _choices(project, summary["current"])
        if log is not None:
            log = services.prepare_attendance(
                [ProgressLog.objects.prefetch_related("attendance__student__user").get(pk=log.pk)],
                project.batch.leader_id,
            )[0]
            log.project = project
            form = _progress_form(choices, members, workspace_hour.saved(log, bound), log=log, data=bound)
        else:
            previous = project.progress_logs.visible().first()
            hour = workspace_hour.fill(project, request.user, previous, bound)
            form = _progress_form(choices, members, hour, data=bound)
        ctx.update(
            form=form,
            editing=log,
            token=(bound.get("client_token") if bound is not None else "") or uuid.uuid4().hex,
            next_after=hours.next_project(projects, {**done, project.pk: True}, after=project.pk),
            **services.latest_project_hour(project),
        )
    return render(request, "projects/hours.html", ctx)


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
