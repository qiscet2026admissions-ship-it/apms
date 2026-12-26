from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse

from apps.audit.services import record
from apps.batches.models import MentorAssignment
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, require
from apps.files import services as files
from apps.notifications.services import notify

from .models import Announcement, Read, Target

T = Target.Kind


def visible_to(user):
    """Announcements whose audience includes this user (BR-295). Head and Admin see all."""
    qs = Announcement.objects.all()
    if user.has_role(roles.HEAD) or user.has_role(roles.ADMIN):
        return qs
    q = Q(targets__kind=T.ALL)
    if user.has_role(roles.MENTOR):
        q |= Q(targets__kind=T.MENTORS)
        mentored = MentorAssignment.objects.filter(faculty__user=user, active=True)
        q |= Q(targets__kind=T.SECTION, targets__offering__in=mentored.values("offering"))
        q |= Q(targets__kind=T.BRANCH, targets__branch__in=mentored.values("offering__branch"))
    if user.has_role(roles.REVIEWER):
        q |= Q(targets__kind=T.REVIEWERS)
    student = getattr(user, "student", None)
    if student is not None:
        q |= Q(targets__kind=T.BRANCH, targets__branch=student.branch)
        q |= Q(targets__kind=T.SECTION, targets__offering__in=student.enrollments.current().values("offering"))
    return qs.filter(q).distinct()


def with_read_flag(qs, user):
    return qs.annotate(is_read=Exists(Read.objects.filter(announcement=OuterRef("pk"), user=user)))


def unread_count(user):
    return visible_to(user).exclude(reads__user=user).count()


def mark_read(announcement, user):
    Read.objects.get_or_create(announcement=announcement, user=user)


def _audience(targets):
    """Users to notify for the given targets."""
    from apps.accounts.models import User

    users = User.objects.none()
    for t in targets:
        if t.kind == T.ALL:
            return list(User.objects.filter(is_active=True).exclude(roles__code=roles.CHAIRMAN))
        if t.kind == T.MENTORS:
            users |= User.objects.filter(userrole__role__code=roles.MENTOR, is_active=True)
        elif t.kind == T.REVIEWERS:
            users |= User.objects.filter(userrole__role__code=roles.REVIEWER, is_active=True)
        elif t.kind == T.BRANCH:
            users |= User.objects.filter(student__branch=t.branch, is_active=True)
        elif t.kind == T.SECTION:
            users |= User.objects.filter(student__in=t.offering.enrollments.current().values("student"), is_active=True)
            users |= User.objects.filter(
                faculty__mentor_assignments__offering=t.offering, faculty__mentor_assignments__active=True
            )
    return list(users.distinct())


@transaction.atomic
def save(actor, announcement, *, title, message, targets, new_files=(), remove_files=()):
    """Create or edit an announcement. targets: list of (kind, branch or None, offering or None)."""
    if announcement is None:
        require(actor, "announcement.create")
        announcement = Announcement(created_by=actor)
    else:
        require(actor, "announcement.edit", announcement)
    if not targets:
        raise ActionNotAllowed("Choose who should see this announcement.")
    creating = announcement.pk is None
    announcement.title, announcement.message = title.strip(), message.strip()
    announcement.save()
    announcement.targets.all().delete()
    created = [Target.objects.create(announcement=announcement, kind=k, branch=b, offering=o) for k, b, o in targets]
    for f in remove_files:
        announcement.attachments.remove(f)
    for upload in new_files:
        announcement.attachments.add(files.store(upload, actor, "announcement-files"))
    record(
        actor,
        "announcement.create" if creating else "announcement.edit",
        announcement,
        new={"title": announcement.title, "audience": [str(t) for t in created]},
    )
    if creating:
        notify(
            [u for u in _audience(created) if u.pk != actor.pk],
            "announcement",
            announcement.title,
            related=announcement,
            link=reverse("announcements:detail", args=[announcement.pk]),
        )
    return announcement


@transaction.atomic
def delete(actor, announcement):
    require(actor, "announcement.edit", announcement)
    record(actor, "announcement.delete", announcement, old={"title": announcement.title})
    announcement.delete()


def may_open_attachment(user, record_):
    """files.access_rules['announcement-files']: anyone in the announcement's audience."""
    return visible_to(user).filter(attachments=record_).exists()
