import logging
import re
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.services import record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.files import services as files
from apps.files.models import FileRecord
from apps.notifications.models import Notification
from apps.notifications.services import notify

from .models import Attachment, Note, Report
from .policies import OPEN_FOR_COMMENT

MAX_REPORTS_PER_DAY = 5
MAX_NOTES_PER_DAY = 20
MAX_FILES = 3
MAX_FILE_BYTES = 2 * 1024 * 1024
FILE_AREA = "feedback-files"
ALLOWED_EXT = {".png", ".jpg", ".jpeg", ".webp", ".pdf"}
ALLOWED_MIME = {"image/png", "image/jpeg", "image/webp", "application/pdf"}

logger = logging.getLogger(__name__)
Status = Report.Status
Visibility = Note.Visibility

_TITLE_CONTROLS = re.compile(r"[\x00-\x1f\x7f]")
_BODY_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_NEXT_STATUS = {
    Status.OPEN: (
        Status.ACKNOWLEDGED,
        Status.NEEDS_INFO,
        Status.ACCEPTED,
        Status.DONE,
        Status.DECLINED,
        Status.DUPLICATE,
    ),
    Status.ACKNOWLEDGED: (Status.NEEDS_INFO, Status.ACCEPTED, Status.DONE, Status.DECLINED, Status.DUPLICATE),
    Status.NEEDS_INFO: (Status.ACKNOWLEDGED, Status.ACCEPTED, Status.DONE, Status.DECLINED, Status.DUPLICATE),
    Status.ACCEPTED: (Status.NEEDS_INFO, Status.DONE, Status.DECLINED, Status.DUPLICATE),
    Status.DONE: (Status.ACKNOWLEDGED,),
    Status.DECLINED: (Status.ACKNOWLEDGED,),
    Status.DUPLICATE: (Status.ACKNOWLEDGED,),
    Status.WITHDRAWN: (),
    Status.REDACTED: (),
}


def enabled():
    return settings.APMS_FEEDBACK_ENABLED


def reports_for(user):
    reports = Report.objects.select_related("submitted_by")
    return reports if user.has_role(roles.ADMIN) else reports.filter(submitted_by=user)


def status_options(report):
    return [(status, Status(status).label) for status in (report.status, *_NEXT_STATUS[report.status])]


def can_withdraw(user, report):
    return can(user, "feedback.withdraw", report)


def may_open_file(user, file_record):
    reports = Report.objects.filter(attachments__file=file_record)
    if not user.has_role(roles.ADMIN):
        reports = reports.filter(submitted_by=user)
    return reports.exists()


def clean_page_path(value):
    if not isinstance(value, str):
        return ""
    path = value.split("?", 1)[0]
    if (
        not path.startswith("/")
        or path.startswith("//")
        or "\\" in path
        or ".." in path
        or len(path) > 300
        or _TITLE_CONTROLS.search(path)
    ):
        return ""
    return path


def _clean_body(body):
    if _BODY_CONTROLS.search(body):
        raise ActionNotAllowed("The text contains an unsupported control character.")
    return body.strip()


def _validate_uploads(uploads):
    if len(uploads) > MAX_FILES:
        raise ActionNotAllowed("You can attach up to 3 files.")
    for upload in uploads:
        suffix = Path(upload.name).suffix.lower()
        mime_type = (upload.content_type or "").lower()
        if suffix not in ALLOWED_EXT or mime_type not in ALLOWED_MIME:
            raise ActionNotAllowed("Attach only PNG, JPEG, WEBP, or PDF files.")
        if upload.size > MAX_FILE_BYTES:
            raise ActionNotAllowed("Each attachment must be 2 MB or smaller.")


def _unlink_under_root(storage_paths):
    root = Path(settings.PROTECTED_FILE_ROOT).resolve()
    for storage_path in storage_paths:
        path = (root / storage_path).resolve()
        if root not in path.parents:
            raise ValueError("File path escapes the protected root.")
        path.unlink(missing_ok=True)


def _detail_link(report):
    return reverse("feedback:detail", args=[report.pk])


def _notify_admins(actor, report, notification_type, title, message=""):
    admins = User.objects.filter(userrole__role__code=roles.ADMIN, is_active=True).exclude(pk=actor.pk)
    notify(admins, notification_type, title, message, related=report, link=_detail_link(report))


def create(user, *, kind, title, body, page_path, active_role, user_agent, uploads=()) -> Report:
    require(user, "feedback.submit")
    if kind not in Report.Kind.values:
        raise ActionNotAllowed("Choose Bug or Suggestion.")
    if _TITLE_CONTROLS.search(title):
        raise ActionNotAllowed("Use a single line for the title, without control characters.")
    title, body = title.strip(), _clean_body(body)
    if not 10 <= len(title) <= 120:
        raise ActionNotAllowed("Enter a title between 10 and 120 characters.")
    if not 20 <= len(body) <= 4000:
        raise ActionNotAllowed("Enter a description between 20 and 4,000 characters.")
    uploads = tuple(uploads)
    _validate_uploads(uploads)

    now = timezone.now()
    stored_paths = []
    try:
        with transaction.atomic():
            own_reports = Report.objects.filter(submitted_by=user)
            existing = own_reports.filter(
                kind=kind,
                title=title,
                body=body,
                created_at__gte=now - timedelta(minutes=10),
                status__in=OPEN_FOR_COMMENT,
            ).first()
            if existing is not None:
                existing.already_submitted = True
                return existing
            # Two concurrent submissions can both pass the rolling cap before either inserts.
            if own_reports.filter(created_at__gte=now - timedelta(hours=24)).count() >= MAX_REPORTS_PER_DAY:
                raise ActionNotAllowed("You can send 5 reports in a rolling 24 hours. Try again later.")

            report = Report.objects.create(
                submitted_by=user,
                kind=kind,
                title=title,
                body=body,
                page_path=clean_page_path(page_path),
                active_role=active_role or "",
                user_agent=user_agent[:400],
                created_at=now,
            )
            for upload in uploads:
                attachment_file = files.store(upload, user, FILE_AREA)
                stored_paths.append(attachment_file.storage_path)
                Attachment.objects.create(report=report, file=attachment_file)
            _notify_admins(user, report, "feedback.submitted", f"{report.get_kind_display()}: {title}", user.full_name)
    except Exception:
        if stored_paths:
            _unlink_under_root(stored_paths)
        raise

    logger.info("feedback submitted id=%s kind=%s user=%s", report.pk, kind, user.login_id)
    return report


def _duplicate_target(report, target_id):
    try:
        target = Report.objects.filter(pk=target_id).exclude(pk=report.pk).first()
    except (TypeError, ValueError):
        target = None
    if target is None:
        raise ActionNotAllowed("Enter the number of a different feedback report for a duplicate.")
    return target


@transaction.atomic
def reply(user, report, *, body="", visibility=Visibility.PUBLIC, status=None, duplicate_of_id=None) -> Report:
    # Serialize the decision with withdraw and redact, including writes from a stale detail page.
    report = Report.objects.select_for_update().get(pk=report.pk)
    admin = user is not None and user.is_authenticated and user.has_role(roles.ADMIN)
    old_status = report.status
    if admin:
        require(user, "feedback.triage", report)
        new_status = old_status if status is None else status
        if visibility not in Visibility.values:
            raise ActionNotAllowed("Choose a visibility for this reply.")
    else:
        require(user, "feedback.comment", report)
        new_status = old_status
        visibility = Visibility.PUBLIC

    changing = new_status != old_status
    if changing and new_status not in _NEXT_STATUS[old_status]:
        if old_status in (Status.WITHDRAWN, Status.REDACTED):
            raise ActionNotAllowed(f"{report.get_status_display()} feedback cannot be reopened.")
        raise ActionNotAllowed("That status change is not available.")

    body = _clean_body(body)
    if not body and not changing:
        raise ActionNotAllowed("Enter a reply or change the status.")
    public_note = bool(body) and visibility == Visibility.PUBLIC
    if public_note and not changing and old_status not in OPEN_FOR_COMMENT:
        raise ActionNotAllowed("Reopen this feedback to reply in public, or use an internal note.")
    if body:
        if not 2 <= len(body) <= 2000:
            raise ActionNotAllowed("Enter a reply between 2 and 2,000 characters.")
        recent = Note.objects.filter(author=user, created_at__gte=timezone.now() - timedelta(hours=24))
        if recent.count() >= MAX_NOTES_PER_DAY:
            raise ActionNotAllowed("You can send 20 replies in a rolling 24 hours. Try again later.")

    if changing:
        report.duplicate_of = _duplicate_target(report, duplicate_of_id) if new_status == Status.DUPLICATE else None
        report.status = new_status
        report.closed_at = None if new_status in OPEN_FOR_COMMENT else timezone.now()
        report.save(update_fields=["status", "duplicate_of", "closed_at", "updated_at"])
        record(
            user,
            "feedback.status",
            report,
            old={"status": old_status},
            new={"status": new_status, "duplicate_of": report.duplicate_of_id},
        )
    if body:
        Note.objects.create(report=report, author=user, body=body, visibility=visibility)
    if not admin:
        _notify_admins(user, report, "feedback.replied", f"Reply on feedback #{report.pk}", report.title)
    elif (changing or public_note) and user.pk != report.submitted_by_id:
        notify(
            [report.submitted_by],
            "feedback.updated",
            f"Feedback update: {report.get_status_display()}",
            report.title,
            related=report,
            link=_detail_link(report),
        )
    if changing:
        logger.info("feedback status id=%s from=%s to=%s", report.pk, old_status, new_status)
    return report


@transaction.atomic
def withdraw(user, report) -> Report:
    report = Report.objects.select_for_update().get(pk=report.pk)
    require(user, "feedback.withdraw", report)
    old_status = report.status
    report.status = Status.WITHDRAWN
    report.closed_at = timezone.now()
    report.save(update_fields=["status", "closed_at", "updated_at"])
    record(user, "feedback.withdraw", report, old={"status": old_status}, new={"status": report.status})
    _notify_admins(user, report, "feedback.withdrawn", f"Withdrawn: {report.title}")
    logger.info("feedback status id=%s from=%s to=%s", report.pk, old_status, report.status)
    return report


def _discard_files(file_ids):
    for file_record in FileRecord.objects.filter(pk__in=file_ids):
        files.discard(file_record)


@transaction.atomic
def redact(user, report) -> Report:
    report = Report.objects.select_for_update().get(pk=report.pk)
    require(user, "feedback.redact", report)
    report.status = Status.REDACTED
    report.redacted_at = timezone.now()
    report.closed_at = report.closed_at or report.redacted_at
    report.title = "Removed report"
    report.body = "[Removed by an administrator.]"
    report.page_path = ""
    report.user_agent = ""
    report.duplicate_of = None
    report.save()
    report.notes.update(body="[Removed.]")
    Notification.objects.filter(
        Q(related_entity_type=report._meta.label_lower, related_entity_id=report.pk) | Q(link=_detail_link(report))
    ).update(title="Feedback removed", message="")
    file_ids = list(report.attachments.values_list("file_id", flat=True))
    if file_ids:
        report.attachments.all().delete()
        transaction.on_commit(lambda: _discard_files(file_ids))
    record(user, "feedback.redact", report, new={"redacted": True})
    logger.info("feedback redacted id=%s", report.pk)
    return report
