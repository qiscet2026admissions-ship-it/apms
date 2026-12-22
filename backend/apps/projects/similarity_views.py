"""Project → Problem: the similarity panel's own requests. Each checks the Batch and the viewer again, renders only what
that viewer may see, and is never cached: a shared cache must not hand one viewer's panel to another."""

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from apps.core.permissions import ActionNotAllowed

from . import similarity, similarity_panel, similarity_worker
from .models import Project


def _project(request, pk):
    if not similarity_panel.enabled():
        raise Http404("The similarity check is not switched on.")
    project = get_object_or_404(
        Project.objects.select_related(
            "batch__offering__semester__academic_year", "batch__mentor_assignment__faculty__user", "batch__leader"
        ),
        pk=pk,
    )
    return project, similarity_panel.require_audience(request.user, project)


def _panel(request, project, who, kind):
    context = similarity_panel.panel(request.user, project, kind, who=who)
    if context is None:
        return HttpResponse(status=204)
    return render(request, "projects/_similar.html", {"similar": context})


@never_cache
@login_required
@require_GET
def panel(request, pk):
    project, who = _project(request, pk)
    return _panel(request, project, who, request.GET.get("kind"))


@never_cache
@login_required
@require_POST
def retry(request, pk):
    project, who = _project(request, pk)
    kind = request.POST.get("kind", "")
    if similarity.retry(project, kind):
        similarity_worker.get().kick()
    if request.headers.get("X-Requested-With") == "fetch":
        return _panel(request, project, who, kind)
    return redirect(f"{reverse('projects:detail', args=[pk])}?tab=problem&similar={kind}#pd-similar")


@never_cache
@login_required
@require_POST
def check(request, pk):
    """Start a private check of unsaved text. It is read in memory and kept only while its owner keeps looking."""
    project, _ = _project(request, pk)
    fields = similarity_panel.preview_fields(request.user, project, request.POST)
    if fields is None:
        raise ActionNotAllowed("Only those who may edit this text can check it before it is saved.")
    found = similarity.Preview(project, fields, user_id=request.user.pk)
    if not similarity.settle_preview(found):
        similarity_worker.get().add_preview(found)
    return render(request, "projects/_similar_check.html", {"check": similarity_panel.preview(project, found)})


@never_cache
@login_required
@require_GET
def preview(request, pk, token):
    project, _ = _project(request, pk)
    worker = similarity_worker.get()
    found = worker.preview(token, request.user.pk) if worker is not None else None
    if found is None or found.project_id != project.pk or not similarity_panel.may_check(request.user, project):
        raise Http404("This check has ended. Check again.")
    return render(request, "projects/_similar_check.html", {"check": similarity_panel.preview(project, found)})
