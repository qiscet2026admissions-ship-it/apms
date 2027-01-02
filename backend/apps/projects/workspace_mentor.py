"""The new work of all a mentor’s batches on one page (BR-360)."""

import secrets

from django.db.models import Max, Q

from apps.academics.models import offering_sort_key
from apps.dashboard.services import active_semester

from . import workspace
from .models import ProgressLog, Project, WorkspaceUpdate

K = WorkspaceUpdate.Kind


# ------------------------------------------------------------------ new work


def new_work(user):
    """The page: Batches with something new by Section, those with a question first, then the Batches that have done
    nothing since their last Project Hour."""
    projects = _open_projects(user)
    sections, shown = {}, set()
    for week in weeks(user, projects):
        if not week["done"]:
            sections.setdefault(week["project"].batch.offering, []).append(week)
            shown.add(week["project"].pk)
    for found in sections.values():
        found.sort(key=lambda week: not week["open"])
    waiting = WorkspaceUpdate.objects.filter(project__in=projects, kind__in=workspace.BATCH, hour=None)
    shown.update(waiting.order_by().values_list("project", flat=True))
    logs = ProgressLog.objects.visible().filter(project__in=projects).order_by()
    last = dict(logs.values_list("project").annotate(Max("created_at")))
    quiet = [project for project in projects if project.pk not in shown]
    for project in quiet:
        project.last_hour = last.get(project.pk)
    return {"sections": list(sections.items()), "quiet": quiet}


def _open_projects(user):
    """The Mentor's projects of this semester that are not closed, by Section and Batch."""
    projects = Project.objects.filter(
        batch__offering__semester=active_semester(),
        batch__mentor_assignment__active=True,
        batch__mentor_assignment__faculty__user=user,
    ).exclude(status__in=Project.CLOSED_STATUSES)
    projects = projects.select_related(*(f"batch__offering__{name}" for name in ("year", "branch", "section")))
    return sorted(projects, key=lambda project: (*offering_sort_key(project.batch.offering), project.batch.number))


def weeks(user, projects, replied=None):
    """What is new in each Batch, as _new_work.html shows it, in the same number of queries for one Batch and for
    thirty. The entry the Mentor has just `replied` to stays in sight."""
    newest = workspace.show(user, projects)
    unread = set(workspace.unread(projects, user).values_list("pk", flat=True))
    since = workspace.since_read(projects, user).values("pk")
    found, suggested, key = {}, {}, secrets.token_hex(8)
    for entry in workspace.stream(*projects).filter(Q(pk__in=since) | Q(kind=K.ASK, replies=None)).order_by("pk"):
        found.setdefault(entry.project_id, []).append(entry)
    for section in workspace.suggested(projects):
        suggested.setdefault(section.project_id, []).append(section)

    def to_show(entries):
        return [entry for entry in entries if entry.pk in unread or entry.pk == replied or _is_open(entry)]

    rows = []
    for project in projects:
        entries, students = found.get(project.pk, []), {}
        # What was written and taken back later comes to nothing: then each step is shown.
        entries = to_show(workspace.present(entries, net=True)) or to_show(workspace.present(entries))
        for entry in entries:
            if entry.kind != K.ASK:
                students.setdefault(entry.author_id, []).append(entry)
        week = {"project": project, "view": "new", "guide": True, "key": key, "newest": newest.get(project.pk, 0)}
        week |= {
            "open": any(map(_is_open, entries)),
            "unread": any(entry.pk in unread for entry in entries),
            "asked": [entry for entry in entries if entry.kind == K.ASK],
            "students": list(students.values()),
            "suggested": suggested.get(project.pk, []),
        }
        week["done"] = not (week["open"] or week["unread"] or week["suggested"])
        rows.append(week)
    return rows


def _is_open(entry):
    return entry.kind == K.ASK and not entry.replies.all()
