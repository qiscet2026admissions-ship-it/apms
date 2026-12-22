"""Student photos: who may set, replace, remove and see them (spec 2026-10-09 student photos §1–2)."""

import zipfile
import zlib

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.files import services as files

ADMIN, STUDENT = "ADMIN", "STUDENT"
MAX_BYTES = 2 * 1024 * 1024
SIGNATURES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"))


def is_photo(data):
    """The photo's type from its first bytes ("image/jpeg" or "image/png"), or None for anything else."""
    return next((kind for sig, kind in SIGNATURES if data.startswith(sig)), None)


def _mentors_of(student):
    from apps.batches.models import BatchMember

    return {  # Mentors of the student's Batches in the active academic year only
        m.batch.mentor_assignment.faculty.user_id
        for m in BatchMember.objects.filter(
            enrollment__student=student, batch__offering__semester__academic_year__status="ACTIVE"
        ).select_related("batch__mentor_assignment__faculty")
    }


def set_photo(actor, student, uploaded_file, source):
    """Store a JPEG or PNG of at most 2 MB as the student's photo; a student cannot replace the Admin's photo."""
    if source == ADMIN:
        if not actor.has_role(roles.ADMIN):
            raise ActionNotAllowed("Only the Admin sets official photos.")
    else:
        if actor.pk != student.user_id:
            raise ActionNotAllowed("Students set only their own photo.")
        if student.photo_source == ADMIN:
            raise ActionNotAllowed("Your photo was set by the Admin.")
    if uploaded_file.size > MAX_BYTES:
        raise ActionNotAllowed("Photos can be at most 2 MB.")
    head = uploaded_file.read(16)
    uploaded_file.seek(0)
    kind = is_photo(head)
    if kind is None:
        raise ActionNotAllowed("Choose a JPEG or PNG photo.")
    uploaded_file.content_type = kind  # the type the bytes show, not what the browser claimed
    uploaded_file.name = "photo.jpg" if kind == "image/jpeg" else "photo.png"  # never the browser's file name
    from apps.academics.models import Student

    with transaction.atomic():
        locked = Student.objects.select_for_update().get(pk=student.pk)  # an Admin upload may have just landed
        if source == STUDENT and locked.photo_source == ADMIN:
            raise ActionNotAllowed("Your photo was set by the Admin.")
        old = {"source": locked.photo_source, "file": locked.photo_id}
        locked.photo = files.store(uploaded_file, actor, "profile-photos")
        locked.photo_source, locked.photo_updated_at = source, timezone.now()
        locked.save(update_fields=["photo", "photo_source", "photo_updated_at"])
        record(actor, "student.photo", locked, old=old, new={"source": source, "file": locked.photo_id})
    student.photo, student.photo_source, student.photo_updated_at = locked.photo, source, locked.photo_updated_at
    return student


def remove_photo(actor, student):
    """The Admin, or a Mentor of the student's Batch, removes a photo (for example an unsuitable one)."""
    if not (actor.has_role(roles.ADMIN) or actor.pk in _mentors_of(student)):
        raise ActionNotAllowed("Only the Admin or the student's Mentor removes a photo.")
    old = {"source": student.photo_source, "file": student.photo_id}
    student.photo, student.photo_source, student.photo_updated_at = None, "", None
    student.save(update_fields=["photo", "photo_source", "photo_updated_at"])
    record(actor, "student.photo_remove", student, old=old)


def may_view_photo(user, record_):
    """files.access_rules['profile-photos']: the student, their Mentor and Reviewers, the Head and the Admin."""
    from apps.academics.models import Student
    from apps.reviews.models import ReviewerAssignment

    if user.has_role(roles.ADMIN) or user.has_role(roles.HEAD):
        return True
    student = Student.objects.filter(photo=record_).first()
    if student is None:
        return False
    if student.user_id == user.pk or user.pk in _mentors_of(student):
        return True
    from apps.batches import hod_scope

    if hod_scope.permits_student(user, student):  # the students of a project the HoD may open
        return True
    return ReviewerAssignment.objects.filter(
        reviewer__user=user,
        batch__members__enrollment__student=student,
        review__semester__academic_year__status="ACTIVE",
    ).exists()


# ---------------------------------------------------------------- Admin bulk upload

MAX_ZIP_BYTES = 100 * 1024 * 1024
MAX_ENTRIES = 5000


class Report:
    def __init__(self):
        self.added, self.replaced, self.skipped = 0, 0, []  # skipped: [(file name, reason)]


def import_zip(actor, uploaded_zip):
    """Photos named by Roll No in one ZIP: each matched student gets an official (Admin) photo.

    Only top-level entries are read, each with a 2 MB cap, and nothing is extracted to disk by name.
    """
    from pathlib import PurePosixPath

    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.academics.models import Student

    if not actor.has_role(roles.ADMIN):
        raise ActionNotAllowed("Only the Admin uploads photos.")
    if uploaded_zip.size > MAX_ZIP_BYTES:
        raise ActionNotAllowed("The ZIP can be at most 100 MB.")
    try:
        archive = zipfile.ZipFile(uploaded_zip)
    except zipfile.BadZipFile:
        raise ActionNotAllowed("Choose a ZIP file of photos.") from None
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES:
        raise ActionNotAllowed(f"The ZIP can hold at most {MAX_ENTRIES} photos; split it into smaller ZIPs.")
    report = Report()
    by_roll = {s.roll_number.upper(): s for s in Student.objects.select_related("user")}
    seen = set()
    for info in entries:
        name = info.filename
        if info.is_dir():
            continue
        path = PurePosixPath(name)
        if len(path.parts) > 1:
            report.skipped.append((name, "inside a folder"))
            continue
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            report.skipped.append((name, "not a JPEG or PNG photo"))
            continue
        student = by_roll.get(path.stem.upper())
        if student is None:
            report.skipped.append((name, "no such Roll No"))
            continue
        if student.pk in seen:
            report.skipped.append((name, "Roll No repeated"))
            continue
        if info.file_size > MAX_BYTES:
            report.skipped.append((name, "over 2 MB"))
            continue
        if info.flag_bits & 0x1:  # password-protected
            report.skipped.append((name, "could not be read"))
            continue
        try:
            with archive.open(info) as entry:
                data = entry.read(MAX_BYTES + 1)  # capped read, whatever the entry claims
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error, EOFError, OSError):
            report.skipped.append((name, "could not be read"))
            continue
        if len(data) > MAX_BYTES:
            report.skipped.append((name, "over 2 MB"))
            continue
        kind = is_photo(data)
        if kind is None:
            report.skipped.append((name, "not a JPEG or PNG photo"))
            continue
        seen.add(student.pk)
        had = student.photo_id is not None
        set_photo(actor, student, SimpleUploadedFile(path.name, data, content_type=kind), ADMIN)
        if had:
            report.replaced += 1
        else:
            report.added += 1
    return report
