import hashlib
import mimetypes
import re
import uuid
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.http import FileResponse, Http404
from django.utils import timezone

from .models import FileRecord

# Top-level folders (Architecture §36). New areas are added here deliberately.
AREAS = {
    "review-files",
    "final-submissions",
    "announcement-files",
    "feedback-files",
    "resource-files",
    "help-files",
    "profile-photos",
    "exports",
    "achievement-proofs",
    "milestone-files",
    "milestone-templates",
    "workspace-files",
}

_SAFE_EXT = re.compile(r"^\.[a-z0-9]{1,10}$")


def _root():
    return Path(settings.PROTECTED_FILE_ROOT).resolve()


def absolute(record):
    path = (_root() / record.storage_path).resolve()
    if _root() not in path.parents:  # never follow a path outside the root
        raise Http404("File not found.")
    return path


def store(uploaded_file, user, area):
    """Save an upload under a generated name and return its FileRecord.

    No file-type restriction is applied (BR-287); size is limited by the server (BR-288).
    """
    if area not in AREAS:
        raise ValueError(f"Unknown file area: {area}")
    original = Path(uploaded_file.name).name[:500] or "file"
    ext = Path(original).suffix.lower()
    stored_name = uuid.uuid4().hex + (ext if _SAFE_EXT.match(ext) else "")
    now = timezone.now()
    relative = Path(area) / f"{now:%Y}" / f"{now:%m}" / stored_name
    target = _root() / relative
    target.parent.mkdir(parents=True, exist_ok=True)

    digest, size = hashlib.sha256(), 0
    with open(target, "xb") as out:
        for chunk in uploaded_file.chunks():
            out.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    try:
        return FileRecord.objects.create(
            area=area,
            original_file_name=original,
            stored_file_name=stored_name,
            storage_path=str(relative),
            mime_type=getattr(uploaded_file, "content_type", "") or mimetypes.guess_type(original)[0] or "",
            file_size_bytes=size,
            sha256=digest.hexdigest(),
            uploaded_by=user,
            uploaded_at=now,
        )
    except Exception:
        target.unlink(missing_ok=True)
        raise


def discard(record):
    """Delete a committed, unreferenced FileRecord and then unlink its bytes."""
    root = _root()
    path = (root / record.storage_path).resolve()
    if root not in path.parents:
        raise ValueError("File path escapes the protected root.")
    record.delete()  # PROTECT keeps both the record and bytes when the file is still referenced.
    path.unlink(missing_ok=True)


# Types a browser can show without running anything; everything else is downloaded.
VIEWABLE = {"application/pdf", "image/png", "image/jpeg", "image/webp", "text/plain"}


def viewable(mime_type):
    return (mime_type or "").split(";")[0].strip().lower() in VIEWABLE


def view_response(record):
    """Show viewable files in the browser with the existing sandbox rules."""
    if not viewable(record.mime_type):
        return response(record)
    path = absolute(record)
    if not path.is_file():
        raise Http404("File not found.")
    resp = FileResponse(
        open(path, "rb"),
        as_attachment=False,
        filename=record.original_file_name,
        content_type=record.mime_type.split(";")[0].strip().lower(),
    )
    resp["X-Content-Type-Options"] = "nosniff"
    resp["X-Frame-Options"] = "SAMEORIGIN"
    if resp["Content-Type"].startswith("image/"):
        resp["Cache-Control"] = "private, max-age=3600"  # student photos: one fetch per hour, not per page
    # Browsers refuse to show a PDF under a sandbox; their PDF viewer is isolated already.
    if resp["Content-Type"] != "application/pdf":
        resp["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    return resp


def response(record):
    """Stream a stored file as a download with its original name."""
    path = absolute(record)
    if not path.is_file():
        raise Http404("File not found.")
    resp = FileResponse(open(path, "rb"), as_attachment=True, filename=record.original_file_name)
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


@transaction.atomic
def add_version(version_model, owner_field, owner, record, user):
    """Create the next numbered version of `owner`'s file history.

    Locks the owner's existing versions so two uploads cannot get the same number.
    """
    existing = version_model.objects.select_for_update().filter(**{owner_field: owner})
    list(existing.values_list("pk", flat=True))  # acquire the lock
    last = existing.aggregate(n=Max("version_no"))["n"] or 0
    return version_model.objects.create(
        **{owner_field: owner}, file=record, version_no=last + 1, uploaded_by=user, uploaded_at=record.uploaded_at
    )


# Modules that own files register who may download them, per area:
#   access_rules["review-files"] = lambda user, record: <bool>
access_rules = {}
