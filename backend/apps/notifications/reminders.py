"""Reminders under one rolling 24-hour rule, whoever sends them (Mentor and Head plan, phase 4).

A reminder goes to one recipient about one task. The last delivery for that pair is kept in
ReminderHistory and locked while sending, so manual and scheduled reminders, retries and concurrent
requests share the limit, and clearing the inbox does not reset it. A new version, another recipient or
a different task has its own history.
"""

import datetime

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .models import Reminder, ReminderHistory
from .services import notify

WINDOW = datetime.timedelta(hours=24)


# Task keys shared by manual and scheduled reminders.
def decision_key(submission_id):
    return f"decision:{submission_id}"


def due_key(project_id, definition_id, deadline):
    return f"milestone-due:{project_id}:{definition_id}:{deadline.isoformat() if deadline else ''}"


def proposal_key(submission_id):
    return f"proposal:{submission_id}"


def changes_key(submission_id):
    return f"changes:{submission_id}"


def evaluation_key(review_id, batch_id, kind="MENTOR"):
    return f"evaluation:{review_id}:{batch_id}:{kind}"


def recent(recipient_ids, task_keys, now=None):
    """{(recipient id, task key): last send} for pairs reminded inside the window, one query."""
    now = now or timezone.now()
    rows = ReminderHistory.objects.filter(
        recipient_id__in=set(recipient_ids), task_key__in=set(task_keys), sends__gt=0, last_sent_at__gt=now - WINDOW
    ).values_list("recipient_id", "task_key", "last_sent_at")
    return {(r, k): at for r, k, at in rows}


def _history(recipient, task_key, now):
    try:
        with transaction.atomic():
            ReminderHistory.objects.get_or_create(
                recipient=recipient, task_key=task_key, defaults={"last_sent_at": now, "sends": 0}
            )
    except IntegrityError:  # another sender made the row first; it exists now
        pass
    return ReminderHistory.objects.select_for_update().get(recipient=recipient, task_key=task_key)


@transaction.atomic
def deliver(
    recipient, task_key, notification_type, title, message="", related=None, link="", *, source="manual", now=None
):
    """Send unless this recipient had a reminder about this task in the last 24 hours. True when sent."""
    now = now or timezone.now()
    task_key = task_key[:200]
    row = _history(recipient, task_key, now)
    if row.sends and now - row.last_sent_at < WINDOW:
        return False
    row.last_sent_at, row.last_source, row.sends = now, source, row.sends + 1
    row.save(update_fields=["last_sent_at", "last_source", "sends"])
    notify([recipient], notification_type, title, message, related=related, link=link)
    return True


def deliver_bundle(recipient, tasks, notification_type, title, fallback_link="", *, source="manual", now=None):
    """Send the due tasks only. Each task key maps to its message line and link."""
    told = deliver_bundles({recipient: tasks}, notification_type, title, fallback_link, source=source, now=now)
    return told.get(recipient.pk, set())


@transaction.atomic
def deliver_bundles(bundles, notification_type, title, fallback_link="", *, source="manual", now=None):
    """One notice of the due tasks for each recipient: {recipient: tasks} in, {recipient pk: keys told} out.

    The history takes four queries, however many tasks there are.
    """
    now = now or timezone.now()
    pairs = {(user.pk, key[:200]) for user, tasks in bundles.items() for key in tasks}
    ReminderHistory.objects.bulk_create(
        [ReminderHistory(recipient_id=user, task_key=key, last_sent_at=now, sends=0) for user, key in sorted(pairs)],
        ignore_conflicts=True,
    )
    rows = ReminderHistory.objects.select_for_update().filter(
        recipient_id__in={user for user, _ in pairs}, task_key__in={key for _, key in pairs}
    )
    due = {
        (row.recipient_id, row.task_key): row.pk
        for row in rows.order_by("pk")
        if (row.recipient_id, row.task_key) in pairs and not (row.sends and now - row.last_sent_at < WINDOW)
    }
    ReminderHistory.objects.filter(pk__in=due.values()).update(
        last_sent_at=now, last_source=source, sends=F("sends") + 1
    )
    told = {}
    for user, tasks in bundles.items():
        sending = {key: task for key, task in tasks.items() if (user.pk, key[:200]) in due}
        if not sending:
            continue
        links = {link for _, link in sending.values()}
        notify(
            [user],
            notification_type,
            title,
            "\n".join(dict.fromkeys(line for line, _ in sending.values())),
            link=links.pop() if len(links) == 1 else fallback_link,
        )
        told[user.pk] = set(sending)
    return told


def scheduled(key, recipients, task_key, notification_type, title, message="", related=None, link="", now=None):
    """A scheduled threshold reminder: once per threshold key, and inside the shared 24-hour rule.

    A recipient reminded about the same task in the last 24 hours is skipped. Returns how many were sent.
    """
    _, created = Reminder.objects.get_or_create(key=key[:200])
    if not created:
        return 0
    return sum(
        deliver(r, task_key, notification_type, title, message, related, link, source="scheduled", now=now)
        for r in {u.pk: u for u in recipients if u is not None}.values()
    )
