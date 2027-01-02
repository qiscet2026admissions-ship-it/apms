"""Where the Workspace's boxes, ticks and replies are sent, from the home page, the Workspace, its sections and the
Mentor's New work, and where a section's own boxes save themselves."""

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse

from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require

from . import workspace, workspace_mentor, workspace_page, workspace_sections, workspace_todos
from .models import Project, WorkspaceUpdate

K = WorkspaceUpdate.Kind
ACTIONS = {
    "review": lambda user, project, data, files: workspace_todos.review(user, project, data),
    "note": lambda user, project, data, files: workspace.write(user, project, K.NOTE, data, files),
    "ask": lambda user, project, data, files: workspace.write(user, project, K.ASK, data, files),
    "correct": lambda user, project, data, files: workspace.correct(user, project, data.get("entry"), data, files),
    "remove": lambda user, project, data, files: workspace.remove(user, project, data.get("entry")),
    "reply": lambda user, project, data, files: workspace.reply(
        user, project, data.get("entry"), data.get("text", ""), data.get("key", "")
    ),
    "read": lambda user, project, data, files: workspace.mark_read(user, project, data.get("last")),
    "finish": lambda user, project, data, files: workspace_todos.finish(user, project, data.get("todo"), data, files),
    "undo": lambda user, project, data, files: workspace_todos.undo(user, project, data.get("entry")),
    "reopen": lambda user, project, data, files: workspace_todos.reopen(
        user, project, data.get("todo"), data.get("entry")
    ),
    "add_todo": lambda user, project, data, files: workspace_todos.add(
        user, project, data.get("text", ""), data.get("each_student") == "1", section_id=data.get("on")
    ),
    "remove_todo": lambda user, project, data, files: workspace_todos.remove(user, project, data.get("todo")),
    "settle": lambda user, project, data, files: workspace_sections.settle(
        user, project, data.get("section"), data.get("add") == "1"
    ),
}


def _project(request, pk):
    projects = Project.objects.select_related("batch__offering__semester", "batch__mentor_assignment__faculty__user")
    project = get_object_or_404(projects, pk=pk)
    require(request.user, "workspace.view", project)
    return project


@login_required
def section(request, pk, section):
    """Save the boxes a member changed, and answer with the section as it now stands."""
    project = _project(request, pk)
    section, saved = workspace_sections.writable(project, section), {}
    try:
        require(request.user, "workspace.write", project)
        if request.method == "POST":
            saved = workspace_page.save(request, project, section.pk)
    except ActionNotAllowed as exc:
        return JsonResponse({"ok": False, "error": exc.reason}, status=400)
    return JsonResponse({"ok": True, "saved": saved, **workspace_page.state(request, project, section)})


@login_required
def new_work(request):
    """What is new in all of a Mentor's Batches, on one page."""
    if roles.current_role(request) != roles.MENTOR:
        raise Http404
    return render(request, "projects/new_work.html", workspace_mentor.new_work(request.user))


@login_required
def work(request, pk):
    """Run one action and answer with the card as it now stands (X-Work), or go back to the page it came from."""
    project = _project(request, pk)
    asked = request.POST if request.method == "POST" else request.GET
    view = asked.get("view") if asked.get("view") in ("home", "section", "new") else "tab"
    if view == "new" and not can(request.user, "workspace.guide", project):
        view = "tab"
    section = None
    if view == "section":
        section = get_object_or_404(workspace.sections(project), pk=workspace.number(asked.get("on")))
    in_place, error = request.headers.get("X-Work") == "1", ""
    if request.method == "POST":
        try:
            if asked.get("action") not in ACTIONS:
                raise ActionNotAllowed("Choose what to do on the page.")
            if asked["action"] == "add_todo" and not section:
                raise ActionNotAllowed("Open a Workspace section to add a task.")
            ACTIONS[asked["action"]](request.user, project, asked, request.FILES.getlist("files"))
        except ActionNotAllowed as exc:
            if in_place:
                return JsonResponse({"ok": False, "error": exc.reason}, status=400)
            error = exc.reason
    if not in_place and not error:
        back = {"home": reverse("dashboard:home"), "new": f"{reverse('projects:new_work')}#batch-{pk}"}
        return redirect(back.get(view) or workspace.address(pk, asked.get("on")))
    if in_place and view == "new":
        replied = workspace.number(asked.get("entry")) if asked.get("action") == "reply" else None
        week = workspace_mentor.weeks(request.user, [project], replied)[0]
        return JsonResponse({"ok": True, "html": render_to_string("projects/_new_work.html", {"week": week}, request)})
    view = "tab" if view == "new" else view  # a refused form of New work, without scripts
    week = workspace_page.work(request.user, project, view, section, sent=asked if error else None, error=error)
    if error:
        return render(request, "projects/work.html", {"week": week, "project": project})
    return JsonResponse({"ok": True, "html": render_to_string("projects/_this_week.html", {"week": week}, request)})
