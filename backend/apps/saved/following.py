"""Following a project: which updates a person wants, and telling them as each event happens."""

import logging

from django.db import transaction
from django.utils import timezone

from apps.core.permissions import can
from apps.notifications.services import notify, remind_once

from .models import Follow

logger = logging.getLogger(__name__)

# key: (label, on by default)
CATEGORIES = {
    "milestones": ("Milestone approvals", True),
    "trl": ("TRL changes", True),
    "achievements": ("Verified achievements", True),
    "completion": ("Project completion", True),
    "hours": ("Project Hour updates", False),
    "submissions": ("Submissions", False),
    "overdue": ("Overdue milestones", False),
    "results": ("Review result releases", False),
    "discussion": ("Discussions and document updates", False),
}
DEFAULTS = [key for key, (_, on) in CATEGORIES.items() if on]


def wanted(follow, defaults):
    """Categories this follow reports: the project's own choice, else the person's defaults (None: never changed)."""
    if follow.categories is not None:
        return set(follow.categories)
    return set(DEFAULTS if defaults is None else defaults.categories)


def name(project):
    title = project.title.strip()
    if len(title) > 80:
        title = title[:79].rstrip() + "…"
    return f"{title or 'Untitled project'} (Batch {project.batch.number}, {project.batch.offering})"


def _defaults(user):
    return getattr(user, "follow_defaults", None)


def _follows(**filters):
    return (
        Follow.objects.filter(user__is_active=True, **filters)
        .select_related("user__follow_defaults")
        .prefetch_related("user__roles")
    )


def tell(categories, projects, title, link, *, actor=None, told=(), action="project.view", obj=None):
    """Tell followers once the current action is saved. A failure here is logged and undoes nothing.

    `categories` is one key or several, any of which is enough. `title` and `link` may be functions of the
    projects that person follows. `told` are people APMS already notified about this event: a list, or
    {project pk: people} when one action covers several projects. Each follower must pass `action` on `obj`,
    or on the project: the rule of the page the notice opens.
    """
    keys = {categories} if isinstance(categories, str) else set(categories)
    projects = {p.pk: p for p in projects}

    def send():
        try:
            with transaction.atomic():
                _send(keys, projects, title, link, actor, told, action, obj)
        except Exception:
            logger.exception("Followers were not told: %s", ", ".join(sorted(keys)))

    transaction.on_commit(send)


def _send(keys, projects, title, link, actor, told, action, obj):
    already = {pk: {u.pk for u in (told.get(pk, ()) if isinstance(told, dict) else told)} for pk in projects}
    mine = {}
    for follow in _follows(project__in=projects):
        user, project = follow.user, projects[follow.project_id]
        if user == actor or user.pk in already[project.pk] or not keys & wanted(follow, _defaults(user)):
            continue
        if can(user, action, obj or project):
            mine.setdefault(user, []).append(project)
    category = next(key for key in CATEGORIES if key in keys)
    for user, followed in mine.items():
        notify(
            [user],
            f"follow.{category}",
            title(followed) if callable(title) else title,
            related=followed[0] if len(followed) == 1 else None,
            link=link(followed) if callable(link) else link,
        )


def send_overdue(now=None):
    """Half-hourly job: a followed project's current milestone passed its deadline with nothing submitted."""
    from apps.projects import deliverables
    from apps.projects import services as projects
    from apps.projects.models import MilestoneProgress, Project

    now = now or timezone.now()
    follows = [
        f
        for f in _follows(
            project__batch__offering__semester__status="ACTIVE",
            project__batch__offering__semester__academic_year__status="ACTIVE",
        ).exclude(project__status__in=Project.CLOSED_STATUSES)
        if "overdue" in wanted(f, _defaults(f.user))
    ]
    current = {}
    pending = MilestoneProgress.objects.filter(
        project__in={f.project_id for f in follows},
        status=MilestoneProgress.Status.PENDING,
        definition__active=True,
        submissions_suspended=False,
    ).select_related(
        "definition",
        "project__batch__offering__semester__academic_year",
        "project__batch__offering__year",
        "project__batch__offering__branch",
        "project__batch__offering__section",
    )
    for row in pending.order_by("definition__sequence_no"):
        current.setdefault(row.project_id, row)
    late = {}
    for pk, row in current.items():
        if row.effective_deadline < now:
            latest = row.submissions.order_by("-version_no").first()
            if latest is None or not deliverables.is_awaiting(latest):
                late[pk] = row
    sent = 0
    for follow in follows:
        row = late.get(follow.project_id)
        if (
            row is None
            or row.effective_deadline <= follow.created_at
            or not can(follow.user, "project.view", row.project)
        ):
            continue
        sent += remind_once(
            f"follow-overdue:{follow.pk}:{row.pk}:{row.effective_deadline.isoformat()}",
            [follow.user],
            "follow.overdue",
            f"{name(row.project)}: M{row.definition.sequence_no} is overdue",
            related=row.project,
            link=projects.url(row.project, "milestones"),
        )
    return sent
