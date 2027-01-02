"""One task list for the Workspace and Project Hour. Student submissions and mentor decisions stay separate."""

from contextlib import ExitStack

from django.db import transaction
from django.db.models import Prefetch, Q, prefetch_related_objects
from django.utils import timezone

from apps.core.permissions import ActionNotAllowed, can, require

from . import services, workspace, workspace_files
from .models import WorkspaceUpdate

K = WorkspaceUpdate.Kind
DONE = {"kind": K.DONE, "reopened_at": None}


def _submissions(entries):
    # A legacy tick without evidence on an unfinished mentor task is not a hand-in.
    return entries.exclude(kind=K.DONE, todo__by_mentor=True, todo__finished_at=None, text="", files=None)


def listed(project, *, evidence=False, section=None):
    """Derive waiting status from current members and their active submissions, leaving completed tasks closed."""
    entries = _submissions(WorkspaceUpdate.objects).select_related("author", "section").order_by("pk")
    entries = entries.filter(Q(kind__in=(K.DONE, K.CONFIRM, K.RETURN)) | Q(kind=K.NOTE, hour=None))
    todos = project.todos.filter(removed_at=None).select_related("finished_by", "section")
    if section is not None:
        todos = todos.filter(section=section)
    rows = list(todos.prefetch_related(Prefetch("entries", entries, to_attr="history")))
    members = services.members(project) if rows else []
    current = {member.pk for member in members}
    for todo in rows:
        todo.done = [
            e
            for e in todo.history
            if e.kind == K.DONE
            and not e.reopened_at
            and (not todo.each_student or todo.finished_at or e.author_id in current)
        ]
        todo.missing = _missing(todo, {entry.author_id for entry in todo.done}, members)
        todo.of, todo.count = len(members), len(members) - len(todo.missing)
        todo.is_open = todo.finished_at is None and (todo.by_mentor or bool(todo.missing) or not todo.each_student)
        todo.waiting = todo.by_mentor and todo.is_open and bool(todo.done) and not todo.missing
        todo.decision = next((e for e in reversed(todo.history) if e.kind in (K.RETURN, K.CONFIRM)), None)
        todo.returned = todo.is_open and todo.decision is not None and todo.decision.kind == K.RETURN
        todo.earlier_feedback = [
            e for e in todo.history if e.kind == K.RETURN and (not todo.returned or e != todo.decision)
        ]
        todo.version = ",".join(str(e.pk) for e in todo.done)
        todo.submissions = [e for e in todo.history if e.kind == K.NOTE or e in todo.done]
        todo.previous = [e for e in todo.history if e.kind == K.DONE and e not in todo.done]
    if evidence:
        work = [e for t in rows if t.is_open for e in t.submissions + t.previous]
        replies = WorkspaceUpdate.objects.select_related("author").order_by("pk")
        prefetch_related_objects(work, "files", Prefetch("replies", replies))
    return rows


def _missing(todo, did, members):
    if not todo.each_student or todo.finished_at:
        return []
    return [user.full_name for user in members if user.pk not in did]


def _todo(project, pk):
    todo = project.todos.filter(pk=workspace.number(pk), removed_at=None).first()
    if todo is None:
        raise ActionNotAllowed("This to-do is no longer on the list.")
    return todo


@transaction.atomic
def add(user, project, text, each_student=False, *, section_id):
    project = services.lock_milestone_project(project)
    mentor = can(user, "workspace.guide", project)
    if not mentor:
        require(user, "workspace.write", project)
    section = task_section(project, section_id)
    return create(user, project, text, each_student, section=section, by_mentor=mentor)


def task_section(project, section_id):
    if section_id:
        section = workspace.sections(project).filter(pk=workspace.number(section_id), removed_at=None).first()
        if section:
            return section
    raise ActionNotAllowed("Choose a Workspace section for each task.")


def create(user, project, text, each_student, *, section, by_mentor, hour=None):
    text = workspace.clean({"text": " ".join(text.split())}, "text")
    if not text:
        raise ActionNotAllowed("Write the to-do first.")
    return project.todos.create(
        section=section, author=user, text=text, each_student=each_student, by_mentor=by_mentor, hour=hour
    )


@transaction.atomic
def finish(user, project, todo_pk, data=None, uploads=()):
    """Submit a mentor task for review or finish a student-created task."""
    project = services.lock_milestone_project(project)
    require(user, "workspace.write", project)
    todo = _todo(project, todo_pk)
    data = data or {}
    before = _submissions(todo.entries).filter(**DONE)
    already = (before.filter(author=user) if todo.each_student else before).first()
    if already or todo.finished_at:
        if (data.get("text") or "").strip() or uploads:
            return workspace.create(user, project, K.NOTE, data, uploads, todo=todo)
        return already
    with ExitStack() as stack:
        if todo.by_mentor:
            data, uploads = _evidence(project, data, uploads, stack)
        entry = workspace.create(user, project, K.DONE, data, uploads, todo=todo)
    if todo.by_mentor:
        return entry
    if not _missing(todo, set(before.values_list("author_id", flat=True)), services.members(project)):
        todo.finished_at, todo.finished_by = entry.created_at, user
        todo.save(update_fields=["finished_at", "finished_by"])
    return entry


def _evidence(project, data, uploads, stack):
    source = data.get("source", "")
    if source:
        kind, _, pk = source.partition(":")
        if kind == "file":
            uploads = [*uploads, stack.enter_context(workspace_files.copy_file(project, pk))]
        elif kind == "note":
            note = project.workspace_updates.filter(pk=workspace.number(pk), kind__in=(K.NOTE, K.DONE)).first()
            if not note or not note.text:
                raise ActionNotAllowed("Choose an available Workspace note.")
            data = data.copy()
            data["text"] = "\n".join(filter(None, (note.text, data.get("text"))))
        else:
            raise ActionNotAllowed("Choose a file or note from this Workspace.")
    if not (data.get("text") or "").strip() and not uploads:
        raise ActionNotAllowed("Add a note, link or file, or choose work from the Workspace.")
    return data, uploads


def decide(user, project, todo, action, data, *, hour=None):
    """Called with the project locked. One decision covers the current set of submissions."""
    require(user, "workspace.guide", project)
    if not todo.waiting or data.get(f"version-{todo.pk}") != todo.version:
        raise ActionNotAllowed("The work has changed or is incomplete. Check the submissions again.")
    when = hour.created_at if hour else timezone.now()
    if action == "finish":
        todo.finished_at, todo.finished_by = when, user
        todo.save(update_fields=["finished_at", "finished_by"])
        kind, text = K.CONFIRM, ""
    elif action == "return":
        text = workspace.clean(data, f"feedback-{todo.pk}", name="feedback")
        if not text:
            raise ActionNotAllowed("Describe what needs to change.")
        selected = {str(pk) for pk in services._posted_list(data, f"revise-{todo.pk}")}
        corrections = [e for e in todo.done if not todo.each_student or str(e.pk) in selected]
        if not corrections:
            raise ActionNotAllowed("Choose whose work needs changes.")
        if selected - {str(e.pk) for e in corrections}:
            raise ActionNotAllowed("Check whose work needs changes.")
        todo.entries.filter(pk__in=[e.pk for e in corrections]).update(reopened_at=when)
        kind = K.RETURN
    else:
        raise ActionNotAllowed("Choose Done or Needs changes.")
    return project.workspace_updates.create(
        todo=todo, section_id=todo.section_id, author=user, kind=kind, text=text, hour=hour, created_at=when
    )


@transaction.atomic
def review(user, project, data):
    project = services.lock_milestone_project(project)
    require(user, "workspace.guide", project)
    pk = workspace.number(data.get("todo"))
    todo = next((t for t in listed(project) if t.pk == pk), None)
    if not todo:
        raise ActionNotAllowed("This to-do is no longer on the list.")
    return decide(user, project, todo, data.get("decision"), data)


def _open_again(todo):
    todo.finished_at = todo.finished_by = None
    todo.save(update_fields=["finished_at", "finished_by"])


@transaction.atomic
def undo(user, project, entry_pk):
    """Take back one's own tick. What was written with it stays as a note."""
    project = services.lock_milestone_project(project)
    require(user, "workspace.write", project)
    entry = project.workspace_updates.filter(pk=workspace.number(entry_pk), author=user, **DONE).first()
    if entry is None:
        raise ActionNotAllowed("You can take back only your own tick.")
    if entry.todo.by_mentor and entry.todo.finished_at:
        raise ActionNotAllowed("Your Mentor has already confirmed this work.")
    if entry.hour_id:
        raise ActionNotAllowed("This is part of a Project Hour already. Ask your Mentor to reopen it.")
    if entry.text or entry.files.exists():
        entry.kind = K.NOTE
        entry.save(update_fields=["kind"])
    elif entry.replies.exists():
        entry.reopened_at = timezone.now()
        entry.save(update_fields=["reopened_at"])
    else:
        entry.delete()
    _open_again(entry.todo)


@transaction.atomic
def reopen(user, project, todo_pk, entry_pk=None):
    """The Mentor asks for a finished to-do again, or for one student's part of it. The record keeps the entry."""
    project = services.lock_milestone_project(project)
    require(user, "workspace.guide", project)
    todo = _todo(project, todo_pk)
    if todo.by_mentor and not todo.finished_at:
        raise ActionNotAllowed("Use Needs changes to return submitted work with feedback.")
    entries = todo.entries.filter(**DONE)
    if entry_pk:
        entries = entries.filter(pk=workspace.number(entry_pk))
    elif todo.each_student:
        entries = entries.none()  # the parts that are in stay in
    entries.update(reopened_at=timezone.now())
    _open_again(todo)
    return todo


@transaction.atomic
def remove(user, project, todo_pk):
    project = services.lock_milestone_project(project)
    mentor = can(user, "workspace.guide", project)
    if not mentor:
        require(user, "workspace.write", project)
    todo = _todo(project, todo_pk)
    if todo.by_mentor != mentor:
        raise ActionNotAllowed(
            "Only your Mentor removes this to-do." if todo.by_mentor else "Only the Batch removes its own to-do."
        )
    todo.removed_at = timezone.now()
    todo.save(update_fields=["removed_at"])
