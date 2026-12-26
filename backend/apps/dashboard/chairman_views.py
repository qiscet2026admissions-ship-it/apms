"""The Chairman's three pages, which the Head of Projects, the Principal and Admin may open too, and the Principal's
own two: APMS's list of projects and the page of each, at the addresses every role has (BR-346)."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET

from apps.core.permissions import require
from apps.saved import controls as saved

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
    return _list(request, listed.CHAIRMANS)


@login_required
@require_GET
def project(request, pk):
    require(request.user, "chairman.view")
    return _page(request, _found(request, pk), listed.CHAIRMANS)


def principals_projects(request):
    return _list(request, listed.PRINCIPALS)


def principals_project(request, pk):
    found = _found(request, pk)
    if part := chairman_project.PART_OF_TAB.get(request.GET.get("tab")):
        return redirect(f"{request.path}#{part}")
    state = saved.states(request.user, [found])[found.pk]
    return _page(request, found, listed.PRINCIPALS, project=found, saved_state=state)


def _list(request, pages):
    semester = listed.semester_in(request.GET)
    context = listed.projects_page(semester, request.GET, pages) if semester else {}
    return render(request, "dashboard/chairman_projects.html", context)


def _found(request, pk):
    found = get_object_or_404(chairman_project.projects(), pk=pk)
    require(request.user, "project.view", found)
    return found


def _page(request, found, pages, **more):
    context = chairman_project.project_page(request.user, found, request.GET, pages=pages)
    return render(request, "dashboard/chairman_project.html", context | more)
