"""The Chairman's three pages. The Head of Projects, the Principal and Admin may open them too (BR-346)."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.core.permissions import require

from . import chairman, chairman_project
from . import chairman_projects as listed


@login_required
@require_GET
def home(request):
    require(request.user, "chairman.view")
    return render(request, "dashboard/chairman.html", chairman.context())


@login_required
@require_GET
def projects(request):
    require(request.user, "chairman.view")
    semester = listed.semester_in(request.GET)
    context = listed.projects_page(semester, request.GET) if semester else {}
    return render(request, "dashboard/chairman_projects.html", context)


@login_required
@require_GET
def project(request, pk):
    require(request.user, "chairman.view")
    found = get_object_or_404(chairman_project.projects(), pk=pk)
    require(request.user, "project.view", found)
    context = chairman_project.project_page(request.user, found, request.GET)
    return render(request, "dashboard/chairman_project.html", context)
