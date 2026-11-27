from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404

from apps.core.permissions import require

from . import services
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
