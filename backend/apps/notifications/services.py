from django.db import models
from django.utils import timezone

from .models import Notification, Reminder


def notify(recipients, notification_type, title, message="", related=None, link=""):
    """Create one notification per recipient. Duplicate recipients are notified once."""
    entity_type, entity_id = "", None
    if isinstance(related, models.Model):
        entity_type, entity_id = related._meta.label_lower, related.pk
    unique = {u.pk: u for u in recipients}.values()
    return Notification.objects.bulk_create(
        Notification(
            user=user,
            notification_type=notification_type,
            title=title,
            message=message,
            related_entity_type=entity_type,
            related_entity_id=entity_id,
            link=link,
        )
        for user in unique
    )


def unread_count(user):
    return Notification.objects.filter(user=user).unread().count()


def mark_read(notification):
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=["read_at"])


def clear_all(user):
    """Remove all of the user's notifications from their own view (BR-292)."""
    return Notification.objects.filter(user=user).visible().update(cleared_at=timezone.now())


def remind_once(key, recipients, notification_type, title, message="", related=None, link=""):
    """Send a scheduled reminder unless one with this key was already sent. Returns True when sent."""
    _, created = Reminder.objects.get_or_create(key=key[:200])
    if created:
        notify(recipients, notification_type, title, message, related=related, link=link)
    return created
