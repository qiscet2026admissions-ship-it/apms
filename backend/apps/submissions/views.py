from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse

from apps.core.permissions import ActionNotAllowed, can
from apps.years.models import ChecklistItem

from . import services


def project_final_tab(request, project):
    here = f"{reverse('projects:detail', args=[project.pk])}?tab=final"
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "upload":
                item = get_object_or_404(ChecklistItem, pk=request.POST.get("item"), semester=project.semester)
                if "file" not in request.FILES:
                    raise ActionNotAllowed("Choose a file to upload.")
                services.upload(request.user, project, item, request.FILES["file"])
                messages.success(request, f"{item.item_name} uploaded.")
            elif action == "submit":
                s = services.submit(request.user, project)
                messages.success(request, "Submitted to your Mentor." + (" It is marked Late." if s.is_late else ""))
            elif action == "send_back":
                services.send_back(request.user, project, request.POST.get("comment", ""))
                messages.success(request, "Sent back to the students.")
            elif action == "approve":
                services.approve(request.user, project)
                messages.success(
                    request, "Final submission approved. The project is complete and its ranking is fixed."
                )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect(here)
    submission = services.submission_for(project)
    return {
        "final": submission,
        "final_items": services.checklist(submission),
        "final_missing": services.missing_items(submission),
        "approval_problems": services.approval_problems(project),
        "final_opens_after": services.opens_after(project),
        "final_deadline": project.semester.final_submission_deadline,
        "may_upload": can(request.user, "final.upload", submission),
        "may_review": can(request.user, "final.review", submission),
    }
