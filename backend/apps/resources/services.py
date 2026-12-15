from urllib.parse import urlparse

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.services import record
from apps.batches.models import MentorAssignment, StudentEnrollment
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require
from apps.files import services as files
from apps.notifications.services import notify

from .models import Resource, ResourceLink

FILE_AREA = "resource-files"
MAX_LINKS = 10
MAX_FILES = 10

_AUDIENCES_BY_ROLE = {
    roles.MENTOR: (Resource.Audience.MENTORS, Resource.Audience.BOTH),
    roles.STUDENT: (Resource.Audience.STUDENTS, Resource.Audience.BOTH),
}


def _semester_memberships(role, user_id):
    if role == roles.MENTOR:
        return MentorAssignment.objects.filter(faculty__user_id=user_id, active=True)
    return StudentEnrollment.objects.filter(student__user_id=user_id)


def visible_to(user):
    """Catalog access follows held roles and current assignments or enrollments."""
    resources = Resource.objects.all()
    if not user.is_authenticated or not user.is_active:
        return resources.none()
    held_roles = user.role_codes()
    if held_roles.intersection((roles.HEAD, roles.ADMIN)):
        return resources

    reader_access = Q()
    for role, audiences in _AUDIENCES_BY_ROLE.items():
        if role in held_roles:
            semester_ids = _semester_memberships(role, user.pk).values("offering__semester_id")
            reader_access |= Q(audience__in=audiences) & (Q(semester__isnull=True) | Q(semester_id__in=semester_ids))
    if not reader_access:
        return resources.none()
    return resources.filter(reader_access, status=Resource.Status.PUBLISHED)


def may_open_file(user, file_record):
    return visible_to(user).filter(attachments=file_record).exists()


def latest_for_dashboard(user, limit=3):
    return visible_to(user)[:limit]


def recipients_for(resource, actor):
    """Active audience members who can read the resource, excluding the publisher."""
    users = User.objects.filter(is_active=True).exclude(pk=actor.pk)
    if resource.status != Resource.Status.PUBLISHED:
        return users.none()

    reader_access = Q()
    for role, audiences in _AUDIENCES_BY_ROLE.items():
        if resource.audience in audiences:
            role_access = Q(roles__code=role)
            if resource.semester_id is not None:
                memberships = _semester_memberships(role, OuterRef("pk")).filter(
                    offering__semester_id=resource.semester_id
                )
                role_access &= Q(Exists(memberships))
            reader_access |= role_access
    if not reader_access:
        return users.none()
    return users.filter(reader_access).distinct()


def _clean_link(label, url):
    label, url = label.strip(), url.strip()
    if not label and not url:
        return None
    if not label or not url:
        raise ActionNotAllowed("Each link needs a label and an address.")
    if len(label) > 200:
        raise ActionNotAllowed("A link label is at most 200 characters.")
    if len(url) > 2000:
        raise ActionNotAllowed("That link is too long.")
    try:
        parts = urlparse(url)
    except ValueError:
        raise ActionNotAllowed("Links must be http or https addresses.") from None
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ActionNotAllowed("Links must be http or https addresses.")
    return label, url


def _audit_snapshot(resource):
    return {
        "title": resource.title,
        "audience": resource.audience,
        "status": resource.status,
        "semester_id": resource.semester_id,
        "pinned": resource.pinned,
        "attachment_count": resource.attachments.count(),
        "links": [{"label": link.label, "hostname": urlparse(link.url).hostname} for link in resource.links.all()],
    }


@transaction.atomic
def save(actor, resource, *, title, summary, audience, semester, pinned, links, new_files=(), remove_files=()):
    """Create or edit a resource. Link pairs are supplied in display order."""
    creating = resource is None
    action = "resource.create" if creating else "resource.edit"
    require(actor, action, resource)
    if creating:
        resource = Resource(published_by=actor)
    else:
        # Serialize attachment changes and visibility transitions on the same resource.
        resource = Resource.objects.select_for_update().get(pk=resource.pk)

    title = title.strip()
    if not title:
        raise ActionNotAllowed("Enter a title.")
    if len(title) > 300:
        raise ActionNotAllowed("The title is at most 300 characters.")
    if audience not in Resource.Audience.values:
        raise ActionNotAllowed("Choose who should see this resource.")

    cleaned_links = [cleaned for label, url in links if (cleaned := _clean_link(label, url)) is not None]
    new_files, remove_files = tuple(new_files), tuple(remove_files)
    file_count = len(new_files)
    if not creating:
        file_count += resource.attachments.exclude(pk__in=[attachment.pk for attachment in remove_files]).count()
    if len(cleaned_links) > MAX_LINKS or file_count > MAX_FILES:
        raise ActionNotAllowed("A resource can have at most 10 links and 10 files.")
    if not cleaned_links and not file_count:
        raise ActionNotAllowed("Add a file or a link.")

    resource.title = title
    resource.summary = summary.strip()
    resource.audience = audience
    resource.semester = semester
    resource.pinned = bool(pinned)
    resource.save()
    resource.links.all().delete()
    ResourceLink.objects.bulk_create(
        ResourceLink(resource=resource, label=label, url=url, position=position)
        for position, (label, url) in enumerate(cleaned_links)
    )
    resource.attachments.remove(*remove_files)
    for upload in new_files:
        resource.attachments.add(files.store(upload, actor, FILE_AREA))

    record(actor, action, resource, new=_audit_snapshot(resource))
    if creating:
        notify(
            recipients_for(resource, actor),
            "resource",
            resource.title,
            related=resource,
            link=reverse("resources:detail", args=[resource.pk]),
        )
    return resource


@transaction.atomic
def _change_status(actor, resource, status, action):
    require(actor, "resource.edit", resource)
    resource = Resource.objects.select_for_update().get(pk=resource.pk)
    if resource.status != status:
        resource.status = status
        resource.withdrawn_at = timezone.now() if status == Resource.Status.WITHDRAWN else None
        resource.save(update_fields=["status", "withdrawn_at", "updated_at"])
        record(actor, action, resource, new=_audit_snapshot(resource))
    return resource


def withdraw(actor, resource):
    return _change_status(actor, resource, Resource.Status.WITHDRAWN, "resource.withdraw")


def restore(actor, resource):
    return _change_status(actor, resource, Resource.Status.PUBLISHED, "resource.restore")
