"""One row of the Admin dashboard's task lists: what is wrong, how many, and what to do about it."""

from django.urls import reverse
from django.utils import timezone

from apps.batches import workspace
from apps.notifications import reminders

from . import viz


def row(key, n, tone, text, link, action, detail="", post=False, remind=None):
    """`n` is how many, the same number as the page behind `link`, or None with nothing to count; `text` follows it.

    `remind` is a second button (see `reminder`). `post` makes the row itself a button.
    """
    return {
        "key": key,
        "n": n,
        "tone": tone,
        "text": text,
        "link": link,
        "action": action,
        "detail": detail,
        "post": post,
        "remind": remind,
    }


def red_first(rows):
    return sorted(rows, key=lambda found: found["tone"] != "bad")


def sections(focus):
    return workspace.with_query(reverse("batches:formation"), {"focus": focus, "open": "0"})


def since(moments, now):
    """How long the waiting has lasted: "since 15 Dec", or "the oldest since 15 Dec" when there are several."""
    return f"{'the oldest ' if len(moments) > 1 else ''}since {viz.day(min(moments), now)}"


def reminder(steps, url, action="", now=None, told=None):
    """The Remind button for [(Mentor's user pk, reminder key)], or None when there is nobody to remind.

    {"due": N} when it would reach N Mentors; {"told": N, "when"} when all had theirs in the last 24 hours.
    `told` is reminders.recent() for these steps, when the caller has read it for several buttons at once.
    """
    if not steps:
        return None
    if told is None:
        told = reminders.recent([user for user, _ in steps], [key for _, key in steps], now)
    button = {"url": url, "action": action}
    due = {user for user, key in steps if (user, key) not in told}
    if due:
        return button | {"due": len(due)}
    last = timezone.localtime(max(told[step] for step in steps))
    return button | {"told": len({user for user, _ in steps}), "when": f"{viz.day(last, now)} at {last:%H:%M}"}
