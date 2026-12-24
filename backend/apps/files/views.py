from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse

from apps.core.permissions import require

from . import previews, services
from .models import FileRecord


@login_required
def download(request, pk):
    """All file downloads go through here so permissions are always checked (Architecture §37)."""
    record = get_object_or_404(FileRecord, pk=pk)
    require(request.user, "file.download", record)
    return services.response(record)


@login_required
def view(request, pk):
    """Open a file in the browser when it is safe to; same permission as downloading."""
    record = get_object_or_404(FileRecord, pk=pk)
    require(request.user, "file.download", record)
    return services.view_response(record)


@login_required
def preview(request, pk):
    """How the in-app viewer shows this file: ready, being prepared, or not possible. Same permission as downloading."""
    record = get_object_or_404(FileRecord, pk=pk)
    require(request.user, "file.download", record)
    found = previews.describe(record)
    if found.get("kind") in ("pdf", "image"):
        found["url"] = reverse("files:preview_content", args=[record.pk])
    return JsonResponse(found, headers={"Cache-Control": "no-store"})


@login_required
def preview_content(request, pk):
    """The PDF or image itself. Permission is checked again: the address alone opens nothing."""
    record = get_object_or_404(FileRecord, pk=pk)
    require(request.user, "file.download", record)
    return previews.content_response(record)
