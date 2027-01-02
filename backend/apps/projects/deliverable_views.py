"""Student deliverable saves, and the assigned Mentor's review queue."""

import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_http_methods, require_POST

from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.years.models import SemesterProject

from . import deliverables, services, workspace_files
from .deliverable_models import DeliverableSubmission, WorkspacePlace
from .models import MilestoneProgress
from .policies import is_assigned_mentor


def _autosave(request):
    return request.headers.get("X-Autosave") == "1"


def _progress(request, project_id):
    project_progress = get_object_or_404(MilestoneProgress, pk=request.POST.get("progress"), project_id=project_id)
    return project_progress


def _key(request, name):
    posted = (request.POST.get("request_key") or "").strip()[:64]
    if posted:
        return posted
    stored = request.session.get(name)
    if not stored:
        stored = uuid.uuid4().hex
        request.session[name] = stored
    return stored


def _forget(request, name):
    request.session.pop(name, None)


def _back(progress):
    base = services.url(progress.project, "milestones")
    return redirect(f"{base}&milestone={progress.pk}#deliverable-work")


def _json_error(exc):
    return JsonResponse({"ok": False, "error": exc.reason}, status=400)


def _with_primary(progress, payload):
    label, action, state = deliverables.primary_action(progress)
    payload["primary_label"] = label
    payload["primary_action"] = action
    payload["state"] = payload.get("state") or state
    return payload


def _fragments(request, progress, requirement_id):
    """The saved item's row, the status line and the strip's step, rendered exactly as the page renders them."""
    project = progress.project
    rows = services.milestone_rows(project)
    deliverables.annotate_rows(rows)
    row = next((r for r in rows if r.pk == progress.pk), None)
    if row is None:
        return {}
    work = deliverables.student_panel(row, for_member=True, may_edit=can(request.user, "milestone.note", project))
    current = next((r for r in rows if r.is_current), None)
    context = {
        "project": project,
        "work": work,
        "status": deliverables.status_line(row, work, member=True, current=current),
        "entry": next((e for e in work["items"] if str(e["requirement"].pk) == str(requirement_id)), None),
    }
    return {
        "row_html": render_to_string("projects/_deliverable_item.html", context, request) if context["entry"] else "",
        "status_html": render_to_string("projects/_milestone_status.html", context, request),
        "step_html": render_to_string("projects/_milestone_step.html", {"r": row, "selected": row}, request),
    }


@login_required
@require_POST
def save_item(request, pk):
    progress = _progress(request, pk)
    note = request.POST.get("note") if "note" in request.POST else None
    revision = request.POST.get("revision")
    try:
        workspace_files.take(request, progress.project)
        upload = request.FILES.get("file")
        url = request.POST.get("url", "").strip() or None if upload is None else None
        result = deliverables.save_item(
            request.user,
            progress,
            request.POST.get("requirement"),
            note=note,
            url=url,
            upload=upload,
            revision=int(revision) if revision not in (None, "") else None,
            request_key=request.POST.get("request_key", ""),
        )
    except (ActionNotAllowed, ValueError) as exc:
        if _autosave(request):
            return _json_error(exc if isinstance(exc, ActionNotAllowed) else ActionNotAllowed("Enter a valid value."))
        messages.error(request, getattr(exc, "reason", "Enter a valid value."))
        return _back(progress)
    if _autosave(request):
        payload = _with_primary(progress, result)
        if not result.get("conflict"):  # a conflict reloads the page to ask which edit to keep
            payload.update(_fragments(request, progress, request.POST.get("requirement")))
        return JsonResponse(payload)
    if result.get("conflict"):
        messages.warning(request, "A teammate edited this item too. Choose which edit to keep.")
    else:
        messages.success(request, "Saved.")
    return _back(progress)


@login_required
@require_POST
def resolve_conflict(request, pk):
    progress = _progress(request, pk)
    try:
        deliverables.resolve_conflict(
            request.user, progress, request.POST.get("conflict"), request.POST.get("keep", "current")
        )
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    else:
        messages.success(request, "Edit kept.")
    return _back(progress)


@login_required
@require_POST
def submit_version(request, pk):
    progress = _progress(request, pk)
    name = f"deliverable-submit:{progress.pk}"
    key = _key(request, name)
    expected = request.POST.get("expected_revision")
    try:
        submission = deliverables.submit_version(
            request.user,
            progress,
            request_key=key,
            expected_revision=int(expected) if expected not in (None, "") else None,
        )
    except (ActionNotAllowed, ValueError) as exc:
        if _autosave(request):
            return _json_error(exc if isinstance(exc, ActionNotAllowed) else ActionNotAllowed("Enter a valid value."))
        messages.error(request, getattr(exc, "reason", "Enter a valid value."))
        return _back(progress)
    _forget(request, name)
    messages.success(request, f"V{submission.version_no} submitted.")  # the status line says who is next
    return _back(progress)


@login_required
@require_POST
def save_guidance(request, pk):
    progress = _progress(request, pk)
    try:
        deliverables.save_guidance(request.user, progress, request.POST.get("guidance", ""))
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    else:
        messages.success(request, "Guidance saved.")
    return _back(progress)


def _semesters(user):
    return (
        SemesterProject.objects.filter(
            offerings__batches__mentor_assignment__faculty__user=user,
            offerings__batches__mentor_assignment__active=True,
        )
        .distinct()
        .select_related("academic_year")
        .order_by("-academic_year__start_year", "semester_no")
    )


def _chosen_semester(request, semesters):
    chosen = next((item for item in semesters if str(item.pk) == request.GET.get("semester")), None)
    if chosen is not None:
        return chosen
    active = next((item for item in semesters if item.status == "ACTIVE"), None)
    return active or (semesters[0] if semesters else None)


def _filters(request, semester, user):
    place = WorkspacePlace.objects.filter(user=user, semester=semester, kind=WorkspacePlace.Kind.INBOX).first()
    section = request.GET.get("section", "")
    definition = request.GET.get("milestone", "")
    if request.GET.get("clear"):
        section, definition = "", ""
    else:
        if "section" not in request.GET and place is not None and place.section_filter:
            section = str(place.section_filter)
        if "milestone" not in request.GET and place is not None and place.definition_filter:
            definition = str(place.definition_filter)
    section_id = int(section) if str(section).isdigit() else None
    definition_id = int(definition) if str(definition).isdigit() else None
    WorkspacePlace.objects.update_or_create(
        user=user,
        semester=semester,
        kind=WorkspacePlace.Kind.INBOX,
        defaults={"project": None, "section_filter": section_id, "definition_filter": definition_id},
    )
    return section_id, definition_id


@login_required
def inbox(request):
    if roles.is_viewer(request.user):
        raise ActionNotAllowed("Your role does not allow this action.")
    semesters = list(_semesters(request.user))
    semester = _chosen_semester(request, semesters)
    rows = []
    sections = []
    definitions = []
    skipped = False
    section_id = definition_id = None
    if semester is not None:
        section_id, definition_id = _filters(request, semester, request.user)
        skipped = request.GET.get("skipped") == "1"
        only = deliverables.skipped_ids(request.user, semester) if skipped else None
        rows = deliverables.queue_rows(
            request.user,
            semester,
            section_id=section_id,
            definition_id=definition_id,
            only_ids=only,
            skip_ids=() if skipped else deliverables.skipped_ids(request.user, semester),
        )
        sections = list(  # only the Sections where this Mentor has Batches
            semester.offerings.filter(
                batches__mentor_assignment__faculty__user=request.user, batches__mentor_assignment__active=True
            )
            .distinct()
            .select_related("year", "branch", "section")
            .order_by("section__code")
        )
        definitions = list(semester.milestones.filter(active=True))
    return render(
        request,
        "projects/approvals.html",
        {
            "semester": semester,
            "semesters": semesters,
            "rows": rows,
            "sections": sections,
            "definitions": definitions,
            "skipped": skipped,
            "section_id": section_id if semester is not None else None,
            "definition_id": definition_id if semester is not None else None,
            "session": _session_line(deliverables.session_counts(request.user, semester) if semester else {}),
            # A filter shows only when the rows span more than one choice, or while it is set, so it can be cleared.
            "filter_section": bool(section_id) or len({row["batch"].offering.section_id for row in rows}) > 1,
            "filter_milestone": bool(definition_id) or len({row["submission"].progress.definition for row in rows}) > 1,
            "several_sections": len({row["batch"].offering_id for row in rows}) > 1,
        },
    )


def _session_line(counts):
    """The open review session in a few words, such as "2 approved, 1 skipped"; empty before any decision."""
    return ", ".join(f"{counts[kind]} {kind}" for kind in ("approved", "returned", "skipped") if counts.get(kind))


def _queue(actor, submission, skipped_only=False):
    """The Mentor's inbox, including the Section and milestone filters saved with it."""
    semester = submission.progress.project.semester
    place = WorkspacePlace.objects.filter(user=actor, semester=semester, kind=WorkspacePlace.Kind.INBOX).first()
    section_id = place.section_filter if place is not None else None
    definition_id = place.definition_filter if place is not None else None
    only = deliverables.skipped_ids(actor, semester) if skipped_only else None
    return deliverables.queue_rows(
        actor,
        semester,
        section_id=section_id,
        definition_id=definition_id,
        only_ids=only,
        skip_ids=() if skipped_only else deliverables.skipped_ids(actor, semester),
    )


def _next_review(actor, submission, queue):
    ids = [row["submission"].pk for row in queue if row["submission"].pk != submission.pk]
    if not ids:
        fresh = _queue(actor, submission)
        ids = [row["submission"].pk for row in fresh]
    if not ids:
        return redirect("projects:session")
    return redirect("projects:review", ids[0])


@login_required
@require_http_methods(["GET", "POST"])
def review(request, pk):
    if roles.is_viewer(request.user):
        raise ActionNotAllowed("Your role does not allow this action.")
    submission = get_object_or_404(
        DeliverableSubmission.objects.select_related(
            "progress__definition",
            "progress__project__batch__offering__section",
            "progress__project__batch__mentor_assignment__faculty__user",
            "submitted_by",
        ),
        pk=pk,
    )
    project = submission.progress.project
    if not is_assigned_mentor(request.user, project):
        messages.error(request, "Only the Batch's Mentor can review these deliverables.")
        return redirect("projects:inbox")
    name = f"deliverable-decision:{submission.pk}"
    if request.method == "POST":
        action = request.POST.get("action", "")
        if _autosave(request):
            try:
                result = deliverables.save_private(
                    request.user,
                    submission,
                    request.POST.get("requirement"),
                    request.POST.get("outcome", ""),
                    request.POST.get("feedback"),
                    request_key=request.POST.get("request_key", ""),
                )
            except ActionNotAllowed as exc:
                return _json_error(exc)
            return JsonResponse(result)
        outcomes = {}
        for item in submission.items.all():
            choice = request.POST.get(f"outcome-{item.requirement_id}", "")
            if choice:
                outcomes[item.requirement_id] = {
                    "outcome": choice,
                    "feedback": request.POST.get(f"feedback-{item.requirement_id}", ""),
                }
        try:
            deliverables.decide(
                request.user,
                submission,
                action,
                outcomes=outcomes,
                reason=request.POST.get("reason", ""),
                request_key=_key(request, name),
            )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
            return redirect("projects:review", submission.pk)
        _forget(request, name)
        if action == "approve":
            messages.success(request, f"M{submission.progress.definition.sequence_no} approved.")
        elif action == "return":
            messages.success(request, f"M{submission.progress.definition.sequence_no} returned for changes.")
        elif action == "exception":
            messages.success(request, f"M{submission.progress.definition.sequence_no} approved with an exception.")
        else:
            messages.success(request, "Skipped for now.")
        return _next_review(request.user, submission, _queue(request.user, submission))
    panel = deliverables.review_panel(request.user, submission, _queue(request.user, submission))
    panel["request_key"] = _key(request, name)
    panel["earlier"] = _earlier(project, submission)
    # The Section is named only for a Mentor with Batches in more than one.
    panel["several_sections"] = (
        project.semester.offerings.filter(
            batches__mentor_assignment__faculty__user=request.user, batches__mentor_assignment__active=True
        )
        .distinct()
        .count()
        > 1
    )
    # A PDF opens at page width without the viewer's toolbar, so it reads as a page on the desk. Chrome fits the width
    # with view=FitH once its thumbnail strip is closed. Edge's viewer ignores view= and fits zoom=page-width to the
    # whole window, not the frame, so there the script sets a numeric zoom that fits the frame.
    panel["pdf_open"] = "toolbar=0&navpanes=0&view=FitH"
    panel["pdf_fit_by_width"] = "Edg/" in request.headers.get("User-Agent", "")
    return render(request, "projects/review.html", panel)


def _earlier(project, submission):
    seen = set()
    rows = []
    versions = (
        DeliverableSubmission.objects.filter(
            progress__project=project,
            progress__status="APPROVED",
            progress__definition__sequence_no__lt=submission.progress.definition.sequence_no,
        )
        .select_related("progress__definition")
        .order_by("-progress__definition__sequence_no", "-version_no")
    )
    for version in versions:
        if version.progress_id in seen:
            continue
        seen.add(version.progress_id)
        rows.append(version)
    return rows


@login_required
def session_summary(request):
    if roles.is_viewer(request.user):
        raise ActionNotAllowed("Your role does not allow this action.")
    semesters = list(_semesters(request.user))
    semester = _chosen_semester(request, semesters)
    if request.method == "POST" and semester is not None:
        deliverables.close_session(request.user, semester)
        messages.success(request, "Review session closed.")
        return redirect("projects:inbox")
    counts = deliverables.session_counts(request.user, semester) if semester else {}
    marks = deliverables.session_marks(request.user, semester) if semester else []
    return render(
        request,
        "projects/review_session.html",
        {
            "semester": semester,
            "counts": counts,
            "session": _session_line(counts),
            "marks": marks,
            "several_sections": len({mark.submission.progress.project.batch.offering_id for mark in marks}) > 1,
        },
    )
