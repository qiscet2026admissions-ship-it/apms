"""Files of the Workspace used again in Milestones and Reviews (BR-362)."""

from django.core.files.uploadedfile import UploadedFile

from apps.core.permissions import ActionNotAllowed
from apps.files import services as files

from . import workspace
from .models import WorkspaceFile


def of(project):
    """What a Batch has in its Workspace, newest first, each file with the entry that brought it."""
    rows = WorkspaceFile.objects.filter(update__project=project, removed_at=None)
    return rows.select_related("file", "update__author").order_by("-pk")


def take(request, project):
    """A file picked "From Workspace" joins the request as an upload, so it is checked like one and stored as a copy."""
    if not request.POST.get("workspace_file"):
        return
    request.FILES["file"] = copy_file(project, request.POST["workspace_file"])


def copy_file(project, file_pk):
    """Reuse the bytes, keeping the hand-in independent of changes to the original."""
    row = of(project).filter(file=workspace.number(file_pk)).first()
    if row is None or not files.absolute(row.file).is_file():
        raise ActionNotAllowed("This file is no longer in the Workspace.")
    file, source = row.file, files.absolute(row.file).open("rb")  # Django closes it with the request
    return UploadedFile(source, file.original_file_name, file.mime_type, file.file_size_bytes)
