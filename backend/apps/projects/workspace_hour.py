"""The Project Hour filled from the Batch's work: what the Mentor sees, and what a save, a correction and a withdrawal
do to the work and the to-dos (BR-357, BR-358)."""

import re

from django.db.models import Count
from django.utils import timezone

from apps.core.permissions import ActionNotAllowed, can

from . import services, workspace, workspace_todos
from .models import WorkspaceUpdate

K = WorkspaceUpdate.Kind
LINE = 200  # letters of one line in a box; the full text stays in the Workspace
EACH = " (each student)"
ROW = re.compile(r"todo-(\d{1,4})-text")


# ------------------------------------------------------------------ what the form shows


def fill(project, user, previous=None, data=None):
    """A new entry: the Batch's work since the last Project Hour by student, its questions, and the boxes filled from
    them. A refused form (`data`) comes back with what it showed; work that arrived meanwhile waits."""
    seen = workspace.show(user, [project]).get(project.pk, 0) if data is None else _seen(data)
    work = workspace.stream(project).filter(hour=None, pk__lte=seen).order_by("pk")
    work = workspace.present(work, net=True)
    asked = [entry for entry in workspace.open_questions([project]).get(project.pk, []) if entry.pk <= seen]
    asked = workspace.present(asked)
    for entry in asked:
        entry.line = _question(entry)
        entry.answer = data.get(f"answer-{entry.pk}", "") if data is not None else ""
    members = [student.user for student in services._batch_students(project)]
    tasks = workspace_todos.listed(project, evidence=True)
    todos = _open(tasks, data)
    confirmed = [t for t in tasks if t.finished_at and t.decision and not t.decision.hour_id]
    grouped = {t.pk for t in todos}
    done = [entry for entry in work if entry.kind != K.ASK]
    pending = "\n".join(todo.line for todo in todos)
    if not pending:
        kept = "" if tasks else getattr(previous, "pending_work", "")
        pending = kept or "None"
    lines = [_line(t.text) for t in confirmed] + _completed(done, members)
    other = [entry for entry in done if entry.todo_id not in grouped]
    values = {
        "work_completed": "\n".join(lines) or "None",
        "pending_work": pending,
        "issues_blockers": "\n".join(entry.line for entry in asked) or "None",
        "next_action": "",
    }
    return {
        "seen": seen,
        "bound": data is not None,
        "work": _by_author(other),
        "confirmed": confirmed,
        "questions": asked,
        "answers": can(user, "workspace.guide", project),
        "ready": [todo for todo in todos if todo.waiting],
        "pending": [todo for todo in todos if not todo.waiting],
        "started": project.todos.filter(by_mentor=True).exists(),
        "values": _typed(data) if data is not None else values,
        "rows": _shown_rows(data),
        "sections": workspace.sections(project).filter(removed_at=None),
    }


def saved(log, data=None):
    """An entry being corrected: its own work and to-dos. Nothing new is taken up."""
    work = workspace.present(workspace.stream(log.project).filter(hour=log).order_by("pk"), net=True)
    given = _given(log)
    own = [_action(todo) for todo in given]
    values = {field: getattr(log, field) for field in services.PROGRESS_FIELDS}
    values["next_action"] = "\n".join(line for line in _split(log.next_action) if line not in own)
    if data is not None:
        for todo in given:
            todo.text = data.get(f"given-{todo.pk}-text", todo.text)
            if not todo.stays:
                todo.each_student = data.get(f"given-{todo.pk}-each") == "1"
    return {
        "work": _by_author(work),
        "given": given,
        "values": _typed(data) if data is not None else values,
        "rows": _shown_rows(data),
        "sections": workspace.sections(log.project).filter(removed_at=None),
    }


def handed_in(logs):
    """Give each saved entry the files and links its work came with, by student."""
    work = WorkspaceUpdate.objects.filter(hour__in=logs).select_related("author").prefetch_related("files")
    rows = {log.pk: {} for log in logs}
    for entry in work.order_by("pk"):
        files, links = entry.files.all(), workspace.links_in(entry)
        if files or links:
            name = entry.author.full_name
            row = rows[entry.hour_id].setdefault(entry.author_id, {"name": name, "files": [], "links": []})
            row["files"] += files
            row["links"] += [link for link in links if link not in row["links"]]
    for log in logs:
        order = [row.student.user_id for row in log.attendance_rows]
        by_place = sorted(rows[log.pk], key=lambda pk: order.index(pk) if pk in order else len(order))
        log.handed_in = [rows[log.pk][pk] for pk in by_place]


def _by_author(entries):
    """{user pk: their entries}."""
    rows = {}
    for entry in entries:
        rows.setdefault(entry.author_id, []).append(entry)
    return rows


def students(attendance, work):
    """The attendance list with what each student did. People who have left the Batch since come last."""
    left = dict(work)
    rows = [
        {**row, "name": row["student"].user.full_name, "entries": left.pop(row["student"].user_id, [])}
        for row in attendance
    ]
    return rows + [{"name": entries[0].author.full_name, "entries": entries} for entries in left.values()]


def _open(tasks, data=None):
    """The open to-dos with their line in Pending work, the one in Work completed, and what the Mentor ticked:
    finished, or dropped, which is for the Mentor's own only."""
    finish, drop, returned = (
        {str(pk) for pk in services._posted_list(data, name)} if data is not None else set()
        for name in ("finish", "drop", "return")
    )
    todos = [todo for todo in tasks if todo.is_open]
    for todo in todos:
        pk = str(todo.pk)
        todo.tick = "finish" if pk in finish else "drop" if pk in drop and todo.by_mentor else ""
        if pk in returned:
            todo.tick = "return"
        todo.feedback = data.get(f"feedback-{pk}", "") if data is not None else ""
        if data is not None:
            revise = services._posted_list(data, f"revise-{pk}")
            for entry in todo.done:
                entry.revise = str(entry.pk) in revise
        status = "waiting for mentor" if todo.waiting else ""
        if todo.missing:
            status = f"missing: {', '.join(todo.missing)}"
        if todo.returned and not todo.waiting:
            status = "needs changes" + (f", {status}" if status else "")
        todo.line = _line(todo.text, status)
        todo.done_line = _line(todo.text)
    return todos


def _given(log):
    todos = list(log.todos.filter(removed_at=None).select_related("section").annotate(work=Count("entries")))
    for todo in todos:
        todo.stays = bool(todo.work or todo.finished_at)
    return todos


# ------------------------------------------------------------------ lines


def _line(text, names=""):
    """One line of a box: the text, cut when it is long, and whose it is."""
    tail = f" ({names})" if names else ""
    text, room = " ".join(text.split()), max(80, LINE - len(tail))
    return (text if len(text) <= room else text[: room - 1].rstrip() + "…") + tail


def _question(entry):
    return _line(entry.text, entry.author.full_name)


def _action(todo):
    return todo.text + (EACH if todo.each_student else "")


def _completed(work, members):
    """Finished to-dos first, then notes, then changed sections, each with the names of who did it."""
    order = {user.pk: n for n, user in enumerate(members)}

    def names(entries):
        users = {entry.author_id: entry.author for entry in entries}
        return ", ".join(users[pk].full_name for pk in sorted(users, key=lambda pk: order.get(pk, len(order))))

    finished, sections, notes = {}, {}, []
    for entry in work:
        if entry.kind == K.SAVE:
            sections.setdefault(entry.section, []).append(entry)
        elif entry.kind == K.NOTE:
            text = entry.text or ", ".join(file.original_file_name for file in entry.files.all())
            notes.append(_line(_with(entry.todo, text), entry.author.full_name))
        elif not entry.reopened_at and not entry.todo.by_mentor:
            finished.setdefault(entry.todo, []).append(entry)
    lines = []
    for todo in sorted(finished, key=lambda todo: todo.pk):
        text = "" if todo.each_student else finished[todo][0].text
        lines.append(_line(_with(todo, text), names(finished[todo])))
    return lines + notes + [_line(f"{section} updated", names(entries)) for section, entries in sections.items()]


def _with(todo, text):
    if todo is None or not text:
        return todo.text if todo else text
    return f"{todo.text.rstrip(' .:;')}: {text}"


def _split(text):
    return [line for line in (text or "").replace("\r\n", "\n").split("\n") if line.strip()]


def _typed(data):
    return {field: data.get(field, "") for field in services.PROGRESS_FIELDS}


# ------------------------------------------------------------------ what a save does


def rows(data):
    """Ignore the spare row but keep each task's section and submission mode together."""
    numbers = sorted(int(match[1]) for match in map(ROW.fullmatch, data) if match)
    for n in numbers:
        text = " ".join(data[f"todo-{n}-text"].split())
        if text:
            yield text, data.get(f"todo-{n}-each") == "1", data.get(f"todo-{n}-section", "")


def _shown_rows(data):
    typed = list(rows(data)) if data is not None else []
    return [
        {"n": n, "text": text, "each": each, "section": str(section)}
        for n, (text, each, section) in enumerate([*typed, ("", False, "")])
    ]


def _assign(actor, log, data):
    tasks = list(rows(data))
    if not tasks:
        return []
    choices = {str(s.pk): s for s in workspace.sections(log.project).filter(removed_at=None)}
    created = []
    for text, each, pk in tasks:
        section = choices.get(str(pk))
        if not section:
            raise ActionNotAllowed("Choose a Workspace section for each task.")
        task = workspace_todos.create(actor, log.project, text, each, section=section, by_mentor=True, hour=log)
        created.append(task)
    return created


def _seen(data):
    return workspace.number(data.get("seen") or 0)


def _answers(project, data):
    asked = workspace.open_questions([project]).get(project.pk, [])
    typed = [(entry, (data.get(f"answer-{entry.pk}") or "").strip()) for entry in asked]
    return [(entry, text) for entry, text in typed if text]


def prepare(project, data, everyone_absent):
    """The four texts to store. The page moves a line as soon as its to-do is ticked or its question answered and says
    so (`moved`); for a form sent without scripts the same is done here."""
    todos, texts = _open(workspace_todos.listed(project), data), _typed(data)
    choices = [str(pk) for key in ("finish", "return", "drop") for pk in services._posted_list(data, key)]
    requested = set(choices)
    if len(choices) != len(requested):
        raise ActionNotAllowed("Choose only one action for each task.")
    if requested - {str(t.pk) for t in todos}:
        raise ActionNotAllowed("A task has changed. Check the current work and try again.")
    if data.get("moved") != "1":
        completed, pending = _split(texts["work_completed"]), _split(texts["pending_work"])
        for todo in todos:
            if todo.tick in ("finish", "drop") and todo.line in pending:
                pending.remove(todo.line)
                pending = pending or ["None"]
            if todo.tick == "finish" and todo.done_line not in completed:
                if completed == ["None"]:
                    completed = []
                completed.append(todo.done_line)
        answered = [_question(entry) for entry, _ in _answers(project, data)]
        issues = [line for line in _split(texts["issues_blockers"]) if line not in answered]
        texts.update(
            work_completed="\n".join(completed), pending_work="\n".join(pending), issues_blockers="\n".join(issues)
        )
    pending = _split(texts["pending_work"])
    for todo in todos:
        if todo.tick == "return" and todo.line in pending:
            feedback = " ".join(todo.feedback.split())
            pending[pending.index(todo.line)] = f"{todo.done_line} (needs changes: {feedback})"
    texts["pending_work"] = "\n".join(pending)
    actions = _split(texts["next_action"]) + [text + (EACH if each else "") for text, each, _ in rows(data)]
    if not actions and not everyone_absent:
        actions = [_action(todo) for todo in todos if todo.tick not in ("finish", "drop")]
    return {**texts, "next_action": "\n".join(actions)}


def take_up(actor, log, data):
    """After saving a new entry: the work the Mentor saw belongs to it, ticks close to-dos, rows make new ones, and
    answers go out."""
    project, seen = log.project, _seen(data)
    project.workspace_updates.filter(kind__in=workspace.BATCH, hour=None, pk__lte=seen).update(hour=log)
    confirmations = [workspace.number(pk) for pk in services._posted_list(data, "confirmed")]
    project.workspace_updates.filter(kind=K.CONFIRM, hour=None, pk__in=confirmations).update(hour=log)
    for todo in _open(workspace_todos.listed(project), data):
        if todo.tick == "return" or (todo.by_mentor and todo.tick == "finish"):
            if any(entry.pk > seen for entry in todo.done):
                raise ActionNotAllowed("Check the latest submission before deciding.")
            workspace_todos.decide(actor, project, todo, todo.tick, data, hour=log)
            continue
        if todo.tick == "finish":
            todo.finished_at, todo.finished_by = log.created_at, actor
        elif todo.tick == "drop":
            todo.removed_at = log.created_at
        if todo.tick:
            todo.save(update_fields=["finished_at", "finished_by", "removed_at"])
    _assign(actor, log, data)
    if can(actor, "workspace.guide", project):
        for entry, text in _answers(project, data):
            workspace.reply(actor, project, entry.pk, text)
        workspace.set_read(actor, project, seen)


def correct(actor, log, data):
    """Change the to-dos this entry gave and add new ones; returns the next action they make. One that has work in it
    keeps its place and its "Each student"."""
    actions = _split(data.get("next_action"))
    for todo in _given(log):
        if f"given-{todo.pk}-text" in data:
            text = " ".join(workspace.clean(data, f"given-{todo.pk}-text", name="the to-do").split())
            if text:
                todo.text = text
            elif not todo.stays:
                todo.removed_at = timezone.now()
            if not todo.stays:
                todo.each_student = data.get(f"given-{todo.pk}-each") == "1"
                chosen = data.get(f"given-{todo.pk}-section")
                if text and chosen is not None and str(chosen) != str(todo.section_id):
                    todo.section = workspace_todos.task_section(log.project, chosen)
            todo.save(update_fields=["text", "each_student", "section", "removed_at"])
        if not todo.removed_at:
            actions.append(_action(todo))
    actions.extend(_action(todo) for todo in _assign(actor, log, data))
    return "\n".join(actions)


def release(log):
    """A withdrawn entry gives everything back: its work waits for the next one, to-dos it closed are open again, and
    those it gave go, unless there is work in them."""
    decisions = log.work.filter(kind__in=(K.CONFIRM, K.RETURN), created_at=log.created_at)
    for decision in decisions.select_related("todo"):
        if decision.kind == K.RETURN:
            if decision.todo.entries.filter(pk__gt=decision.pk, kind__in=(K.DONE, K.RETURN, K.CONFIRM)).exists():
                continue  # A later submission already relies on this correction.
            decision.todo.entries.filter(reopened_at=log.created_at).update(reopened_at=None)
        decision.delete()
    log.work.update(hour=None)
    todos = log.project.todos
    todos.filter(finished_at=log.created_at).update(finished_at=None, finished_by=None)
    todos.filter(removed_at=log.created_at).update(removed_at=None)
    log.todos.filter(entries=None, finished_at=None, removed_at=None).update(removed_at=timezone.now())
