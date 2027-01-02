import hashlib
import secrets

from django.contrib import messages
from django.db.models import Count, Max, Q
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.utils.formats import date_format
from django.utils.timezone import localtime

from apps.core.permissions import ActionNotAllowed, can, require

from . import workspace, workspace_files, workspace_sections, workspace_todos
from .models import WorkspaceSection, WorkspaceUpdate

K = WorkspaceUpdate.Kind
LATEST = 3  # entries on the home page


# ------------------------------------------------------------------ section tasks and updates


def work(user, project, view="tab", section=None, *, sent=None, error=""):
    """Tasks belong to a single section. The dashboard links to those sections without repeating their tasks."""
    write, guide = can(user, "workspace.write", project), can(user, "workspace.guide", project)
    if guide:
        workspace.show(user, [project])
    entries = workspace.stream(project)
    if section:
        latest = entries.filter(section=section, kind=K.SAVE).first()
        # Keep links to project-wide notes and questions reachable, without mixing in another section's tasks.
        entries = entries.filter(Q(section=section) | Q(section=None, todo=None)).exclude(kind=K.SAVE, replies=None)
    else:
        entries = entries.filter(todo=None)
    if view == "home":  # where something happened last: a fresh answer brings its question up
        entries = entries.annotate(last=Coalesce(Max("replies__pk"), "pk")).order_by("-last")[: LATEST * 4]
    entries = list(entries)
    if section:
        now = [entry for entry in entries if entry.section_id]
        earlier = [entry for entry in entries if not entry.section_id]
    else:
        last = project.progress_logs.visible().values_list("created_at", flat=True).first()
        now, earlier = [], []
        for entry in entries:
            (now if _current(entry, last) else earlier).append(entry)
    if view == "home":
        now, earlier = (now or entries)[:LATEST], []
    read = workspace.read_by(project)
    seen = [entry for entry in now if read and entry.pk <= read.last]
    if seen:
        max(seen, key=lambda entry: entry.pk).read = read
    now, earlier = workspace.present(now), workspace.present(earlier)
    for entry in now + earlier:
        entry.mine = write and entry.kind != K.SAVE and workspace.may_change(user, entry)
    todos = _todos(user, project, write, section) if section else []
    grouped = {t.pk for t in todos if t.by_mentor and t.is_open}
    if grouped:
        # Keep entry links, replies and editing actions beside the task, once.
        last_read = max((item.pk for item in seen), default=None)
        grouped_entries = set()
        for todo in todos:
            if todo.pk in grouped:
                for entry in workspace.present(todo.submissions + todo.previous):
                    grouped_entries.add(entry.pk)
                    entry.mine = write and workspace.may_change(user, entry)
                    if entry.pk == last_read:
                        entry.read = read
        now = [e for e in now if e.pk not in grouped_entries]
        earlier = [e for e in earlier if e.pk not in grouped_entries]
    sources = []
    if write and grouped:
        sources = [
            (f"file:{item.file_id}", item.file.original_file_name, item.update.author.full_name)
            for item in workspace_files.of(project)
        ]
        notes = project.workspace_updates.filter(kind__in=(K.NOTE, K.DONE)).exclude(text="").select_related("author")
        sources.extend((f"note:{note.pk}", note.text, note.author.full_name) for note in notes)
    sections = workspace.sections(project) if not section else []
    if view == "home":
        pending = Q(todos__project=project, todos__finished_at=None, todos__removed_at=None)
        sections = sections.annotate(open_count=Count("todos", filter=pending))
    return {
        "project": project,
        "view": view,
        "section": section,
        "write": write,
        "guide": guide,
        "comment_on": latest if section and guide else None,
        "todos": [todo for todo in todos if todo.is_open or todo.fresh],
        "open_count": sum(todo.is_open for todo in todos),
        "has_assignments": bool(grouped),
        "completed": [todo for todo in reversed(todos) if not todo.is_open and not todo.fresh],
        "sources": sources,
        "started": not section and project.todos.filter(by_mentor=True).exists(),
        "entries": now,
        "earlier": earlier,
        "unread": guide and not section and workspace.unread([project], user).exists(),
        "newest": max((entry.pk for entry in entries), default=0),
        "sections": sections,
        "key": secrets.token_hex(8),
        "sent": sent,
        "error": error,
    }


def _current(entry, last):
    """Since the last Project Hour: new work, an answer that came since, and every open question."""
    replies = entry.replies.all()
    return not entry.hour_id or (entry.kind == K.ASK and not replies) or any(r.created_at > last for r in replies)


def _todos(user, project, write, section):
    """Open to-dos first, then those finished since the last Project Hour."""
    rows = workspace_todos.listed(project, evidence=True, section=section)
    for todo in rows:
        own = next((entry for entry in todo.done if entry.author_id == user.pk), None)
        todo.ticked = not todo.is_open or todo.waiting or own is not None
        todo.undo = own if own and not own.hour_id and write and (not todo.by_mentor or todo.is_open) else None
        todo.fresh = any(not entry.hour_id for entry in todo.done)
    # Students see their corrections first. Mentors see the work they can review now.
    active = [t for t in rows if t.is_open]
    if write:
        active.sort(key=lambda t: (t.ticked, not t.returned, not t.by_mentor, t.waiting))
    else:
        active.sort(key=lambda t: not t.waiting)
    return active + [t for t in rows if not t.is_open and (t.fresh or t.decision)]


# ------------------------------------------------------------------ a section and its boxes


def content(user, project, section, typed=None):
    """The boxes of a section as this reader sees them, and its files. `typed` is a refused form."""
    boxes = workspace_sections.boxes(project, [section])[section.pk]
    write = can(user, "workspace.write", project)
    asked = [box for box in boxes if box["asked"]]
    answered = sum(1 for box in asked if box["text"])
    for box in boxes:
        box["by"] = _by(box["author"].full_name, box["at"]) if box["author"] else ""
        if write:
            _for_writer(user, box)
        box["sum"] = _sum(box["text"])
        if typed is not None:
            box["text"] = typed.get(f"text-{box['key']}", box["text"])
    return {
        "boxes": boxes,
        "files": workspace_sections.files(project, [section])[section.pk],
        "answered": f"{answered} of {len(asked)} answered" if asked else "",
    }


def _for_writer(user, box):
    """Two members wrote at once: a member's own waiting text stays in the box, and the one that was saved first stands
    beside it. Everyone else has the saved one in the box and the waiting ones beside it (BR-359)."""
    current, mine = box["revision"], next((kept for kept in box["kept"] if kept.author_id == user.pk), None)

    def beside(kept, author, at, text, use):
        keep = "current" if use == "other" else "other"
        return {"author": author, "at": at, "text": text} | {
            name: f"{kept.pk}:{which}:{current}" for name, which in (("use", use), ("keep", keep))
        }

    if mine:
        box["beside"] = [beside(mine, box["author"], box["at"], box["text"], "current")]
        box["text"], box["revision"] = mine.text, 0  # goes on waiting until the Batch chooses
        box["by"] = _by("Second text", mine.created_at)
    else:
        box["beside"] = [beside(kept, kept.author, kept.created_at, kept.text, "other") for kept in box["kept"]]


def _by(name, at):
    return f"{name}, {date_format(localtime(at), 'd M, g:i A')}"


def _sum(text):
    """A short stamp of a box as the page showed it."""
    return hashlib.sha256(text.strip().replace("\r\n", "\n").encode()).hexdigest()[:16]


def save(request, project, section_pk):
    """Store what the section's form holds: text-<box> with rev-<box>, files, files to take out, and a choice. A form
    sent without scripts holds every box; sum-<box> tells which of them were not touched."""
    data = request.POST
    texts = {name[5:]: data[name] for name in data if name.startswith("text-")}
    texts = {key: text for key, text in texts.items() if data.get(f"sum-{key}") != _sum(text)}
    base = {name[4:]: data[name] for name in data if name.startswith("rev-")}
    uploads, going = request.FILES.getlist("files"), data.getlist("remove")
    saved = workspace_sections.save(request.user, project, section_pk, texts, base, uploads, going)
    if data.get("choose"):
        kept, keep, revision = (data["choose"].split(":") + ["", ""])[:3]
        workspace_sections.choose(request.user, project, kept, keep, revision)
    return saved


def state(request, project, section):
    """What workspace-section.js puts in the page after a save, and when a member comes back to it."""
    now = content(request.user, project, section)
    boxes = {
        box["key"]: {
            "text": box["text"],
            "revision": box["revision"],
            "by": box["by"],
            "beside": render_to_string("projects/_section_beside.html", {"box": box}).strip(),
        }
        for box in now["boxes"]
    }
    files = render_to_string("projects/_work_files.html", {"files": now["files"], "held": True}, request)
    return {"boxes": boxes, "files": files.strip(), "answered": now["answered"]}


# ------------------------------------------------------------------ setting up sections


def _fields(section, asked, data):
    """The form's fields: those of a refused form, or the section's. `asked` are its questions."""
    if data is not None:
        rows = [{"name": name, "text": data[name]} for name in data if workspace_sections.ROW.fullmatch(name)]
        rows = [row for row in rows if row["text"].strip() or "new" not in row["name"]]
        fields = {key: data.get(key, "") for key in ("title", "milestone")}
    else:
        rows = [{"name": f"question-{question.pk}", "text": question.text} for question in asked]
        fields = {"title": section.title, "milestone": str(section.milestone_id or "")} if section else {}
    numbers = [int(row["name"].rsplit("-", 1)[1]) for row in rows if "new" in row["name"]]
    return {**fields, "questions": rows, "next": max(numbers, default=-1) + 1}


def _shared_questions(section):
    return section.questions.filter(project=None, removed_at=None) if section else []


def setup(request, semester):
    """The shared sections of a semester, set by the Head."""
    shared = semester.workspace_sections.filter(project=None, removed_at=None).select_related("milestone")
    data = request.POST if request.method == "POST" else None
    error = ""
    if data is not None:
        try:
            if data.get("action") == "remove_section":
                workspace_sections.remove(request.user, semester, data.get("section"))
            else:
                workspace_sections.configure(request.user, semester, data)
        except ActionNotAllowed as exc:
            error = exc.reason
        else:
            messages.success(request, "Workspace sections saved.")
            return redirect("years:semester", semester.pk, "workspace")
    chosen = (data if data is not None else request.GET).get("section")
    editing = get_object_or_404(shared, pk=workspace.number(chosen)) if chosen else None
    shared = list(shared)
    asked = workspace_sections.questions(shared, None).filter(removed_at=None)
    for section in shared:
        section.asked = [question for question in asked if question.section_id == section.pk]
    return {
        "shared": shared,
        "editing": editing,
        "fields": _fields(editing, _shared_questions(editing), data),
        "definitions": semester.milestones.filter(active=True),
        "workspace_error": error,
    }


def _act(request, project):
    """A form of the Workspace tab. Returns the section to go back to, or None for the first page."""
    user, data = request.user, request.POST
    action, chosen = data.get("action"), data.get("section")
    if action == K.SAVE:
        save(request, project, chosen)
        return chosen
    if action == "configure":
        return workspace_sections.configure(user, project.semester, data, project).pk
    if action in ("close_section", "reopen_section"):
        return workspace_sections.set_closed(user, project, chosen, closed=action == "close_section").pk
    if action == "remove_section":
        workspace_sections.remove(user, project.semester, chosen, project)
    elif action == "suggest":
        workspace_sections.suggest(user, project, data.get("title", ""))
    elif action == "settle":
        workspace_sections.settle(user, project, chosen, data.get("add") == "1")
    else:
        raise ActionNotAllowed("Choose what to do on the page.")
    return None


def _reusable(user, project):
    """Sections this Mentor made for other Batches of the semester."""
    mine = WorkspaceSection.objects.filter(
        semester=project.semester,
        project__batch__mentor_assignment__faculty__user=user,
        project__batch__mentor_assignment__active=True,
        suggested_by=None,
        removed_at=None,
    )
    return mine.exclude(project=project).select_related("project__batch")


def page(request, project):
    user = request.user
    require(user, "workspace.view", project)
    data, error, action = None, "", None
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            chosen = _act(request, project)
        except ActionNotAllowed as exc:
            error = exc.reason
            if request.FILES:
                error += " Choose your files again."
        else:
            address = workspace.address(project.pk, chosen)
            return redirect(address + "#workspace-section" if chosen else address)
        if action in (K.SAVE, "configure"):  # shown again as it was typed
            data = request.POST
    guide, write = can(user, "workspace.guide", project), can(user, "workspace.write", project)
    sections = list(workspace.sections(project))
    states = workspace_sections.states(project, sections)
    for section in sections:
        section.state = states[section.pk]
    chosen, mode = (data if data is not None else request.GET).get("section"), request.GET.get("mode")
    adding = guide and (mode == "add" or (action == "configure" and not chosen))
    selected = sections[0] if sections and not adding else None
    if chosen and not adding:
        selected = next((s for s in sections if str(s.pk) == chosen), None)
        if selected is None:
            raise ActionNotAllowed("Choose a section in this project.")
    ctx = {
        "sections": sections,
        "suggestions": workspace.suggested([project]) if guide or write else [],
        "section": selected,
        "guide": guide,
        "write": write,
        "workspace_error": error,
        "adding": adding,
        "configuring": bool(guide and selected and (mode == "settings" or action == "configure")),
    }
    if adding or ctx["configuring"]:
        source = selected
        if adding:
            ctx["reusable"] = _reusable(user, project)
            if request.GET.get("copy"):
                source = get_object_or_404(ctx["reusable"], pk=workspace.number(request.GET["copy"]))
        shared = selected and not selected.project_id
        asked = selected.questions.filter(project=project, removed_at=None) if shared else _shared_questions(source)
        ctx["fields"] = _fields(source, asked, data)
        if adding:  # questions reused from another Batch are new ones here
            for n, row in enumerate(ctx["fields"]["questions"]):
                row["name"] = f"question-new-{n}"
            ctx["fields"]["next"] = len(ctx["fields"]["questions"])
        ctx["shared_questions"] = _shared_questions(selected) if shared else []
        ctx["definitions"] = project.semester.milestones.filter(active=True)
        return ctx
    ctx["week"] = work(user, project, "section" if selected else "tab", selected)
    if selected:
        ctx["content"] = content(user, project, selected, data if action == K.SAVE else None)
        versions = project.workspace_updates.filter(section=selected, kind=K.SAVE).select_related("author")
        ctx["versions"] = list(versions.prefetch_related("files"))
        for version in ctx["versions"]:
            version.is_shown = str(version.pk) == request.GET.get("version")
            ctx["version_shown"] = version.is_shown or ctx.get("version_shown", False)
        workspace.present([version for version in ctx["versions"] if version.is_shown])
    return ctx
