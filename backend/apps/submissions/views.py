from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect

from apps.core.permissions import ActionNotAllowed, can, decide
from apps.projects.policies import is_own_mentor
from apps.projects.services import url
from apps.years.models import ChecklistItem

from . import services
from .models import FinalSubmission, PreviousFinalFile


def project_final_tab(request, project):
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "upload":
                item = get_object_or_404(ChecklistItem, pk=request.POST.get("item"), semester=project.semester)
                if request.POST.get("source"):
                    from apps.projects.deliverable_models import DeliverableSubmissionItem
                    from apps.projects.deliverables import use_in_final

                    source = get_object_or_404(DeliverableSubmissionItem, pk=request.POST.get("source"))
                    use_in_final(request.user, project, item, source)
                elif "file" not in request.FILES:
                    raise ActionNotAllowed("Choose a file to upload.")
                else:
                    services.upload(request.user, project, item, request.FILES["file"])
                messages.success(request, f"{item.item_name} uploaded.")
            elif action == "submit":
                submission = services.submit(request.user, project)
                messages.success(request, "Submitted late." if submission.is_late else "Submitted to your mentor.")
            elif action == "send_back":
                services.send_back(request.user, project, request.POST.get("comment", ""))
                messages.success(request, "Submission returned.")
            elif action == "approve":
                services.approve(request.user, project, request.POST.get("remarks", ""))
                messages.success(request, "Project approved and locked.")
            elif action == "mark_incomplete":
                services.mark_incomplete(request.user, project, request.POST.get("reason", ""))
                messages.success(request, "Project marked Incomplete.")
            elif action == "reopen":
                services.reopen(request.user, project, request.POST.get("reason", ""))
                messages.success(request, "Project reopened.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect(url(project, "final"))
    from apps.projects.deliverables import completion_blockers, reusable_files

    submission = getattr(project, "final_submission", None) or FinalSubmission(project=project)
    items = services.checklist(submission)
    may_review = can(request.user, "final.review", submission)
    incomplete = decide(request.user, "final.mark_incomplete", submission)
    previous_files = (
        PreviousFinalFile.objects.filter(item_file__submission=submission).select_related("file", "item_file__item")
        if submission.pk
        else []
    )
    return {
        "final": submission,
        "final_items": items,
        "final_missing": services.missing_items(items),
        "closure_blocker": services.closure_blocker(project) if may_review or incomplete.allowed else "",
        "final_deadline": project.semester.final_submission_deadline,
        "may_upload": can(request.user, "final.upload", submission),
        "may_review": may_review,
        "may_mark_incomplete": incomplete.allowed,
        "incomplete_note": incomplete.reason
        if is_own_mentor(request.user, project) and not project.is_closed and submission.editable_by_students
        else "",
        "may_reopen": can(request.user, "final.reopen", submission),
        "previous_files": previous_files,
        "reusable": reusable_files(project) if can(request.user, "final.upload", submission) else [],
        "milestone_blockers": completion_blockers(project) if may_review else [],
    }
