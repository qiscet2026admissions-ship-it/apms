"""Project Workspace: one stream of what a Batch and its Mentor write. workspace_sections.py has the sections, which
share their questions between Batches, never what a Batch wrote."""

import difflib
import hashlib
import re

from django.db import transaction
from django.db.models import Count, Exists, F, Max, OuterRef, Prefetch, Q, Subquery
from django.shortcuts import get_object_or_404
from django.template.defaultfilters import filesizeformat
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import mark_safe

from apps.core.permissions import ActionNotAllowed, can, require
from apps.files import services as files
from apps.notifications.services import notify

from . import problem, services
from .deliverables import _drop
from .models import Project, WorkspaceRead, WorkspaceSection, WorkspaceUpdate

K = WorkspaceUpdate.Kind
BATCH = (K.NOTE, K.DONE, K.ASK, K.SAVE)  # what the Batch writes; replies are the Mentor's
WORDS_COMPARED = 6000  # characters; a longer rewritten passage is marked as a whole, which stays fast
LINK = re.compile(r"https?://[^\s<>\"']+")


def sections(project):
    """The Batch's sections. One that was removed stays for a Batch that wrote in it (BR-356)."""
    wrote = WorkspaceUpdate.objects.filter(project=project, section=OuterRef("pk"))
    tasks = project.todos.filter(section=OuterRef("pk"), removed_at=None)
    scope = project.semester.workspace_sections.filter(Q(project=None) | Q(project=project), suggested_by=None)
    closed = project.closed_workspace_sections.filter(pk=OuterRef("pk"))
    return (
        scope.filter(Q(removed_at=None) | Exists(wrote) | Exists(tasks))
        .annotate(closed=Exists(closed))
        .select_related("milestone")
        .order_by("closed", "pk")
    )


def suggested(projects):
    """Sections that members proposed and the Mentor has not decided about."""
    waiting = WorkspaceSection.objects.filter(project__in=projects, removed_at=None).exclude(suggested_by=None)
    return waiting.select_related("suggested_by")


def may_open(user, file):
    project = Project.objects.filter(workspace_updates__files=file).first()
    return project is not None and can(user, "workspace.view", project)


def address(project_id, section_id=None, *, entry=None):
    page = f"{reverse('projects:detail', args=[project_id])}?tab=workspace"
    if section_id:
        page += f"&section={section_id}"
    return f"{page}#entry-{entry}" if entry else page


# ------------------------------------------------------------------ the stream


def stream(*projects):
    """What the Batches wrote, newest first, each entry with its files and the Mentor's replies."""
    replies = WorkspaceUpdate.objects.select_related("author").order_by("pk")
    entries = WorkspaceUpdate.objects.filter(project__in=projects, kind__in=BATCH)
    return entries.select_related("author", "section", "todo").prefetch_related("files", Prefetch("replies", replies))


@transaction.atomic
def write(user, project, kind, data, uploads=()):
    """A member's note or question."""
    project = services.lock_milestone_project(project)
    require(user, "workspace.write", project)
    if kind == K.ASK and not project.batch.mentor_assignment.active:
        raise ActionNotAllowed("This Batch has no active Mentor.")
    todo = get_object_or_404(project.todos, pk=number(data["todo"])) if data.get("todo") else None
    if data.get("source"):
        raise ActionNotAllowed("Choose Send to mentor to submit a Workspace file or note.")
    return create(user, project, kind, data, uploads, todo=todo)


def _key(data, uploads=()):
    """The same for a form that is sent twice. Another text from the same copy of a page, as after the browser's Back,
    has another, so it is never taken for a repeat."""
    if not data.get("key"):
        return ""
    sent = [(name, data[name]) for name in sorted(data) if name != "csrfmiddlewaretoken"]
    sent += [(upload.name, upload.size) for upload in uploads]
    return hashlib.sha256(repr(sent).encode()).hexdigest()[:40]


def create(user, project, kind, data, uploads=(), *, todo=None):
    """Store one entry of the Batch. A form sent twice makes one entry: the project's lock lets one in at a time."""
    key = _key(data, uploads)
    sent = project.workspace_updates.filter(request_key=key).first() if key else None
    if sent:
        return sent
    entry = WorkspaceUpdate(project=project, author=user, kind=kind, todo=todo, request_key=key)
    entry.text = clean(data, "text")
    if todo:
        entry.section_id = todo.section_id
    elif data.get("section"):
        entry.section = get_object_or_404(sections(project), pk=number(data["section"]))
    if kind == K.ASK and not entry.text:
        raise ActionNotAllowed("Write your question first.")
    if kind == K.NOTE and not (entry.text or uploads):
        raise ActionNotAllowed("Add text or a file first.")
    store(entry, uploads)
    if kind == K.ASK:
        _tell([services.mentor_user(project)], entry)
    return entry


def store(entry, uploads=()):
    limit = entry.project.semester.deliverable_max_bytes
    if any(upload.size > limit for upload in uploads):
        raise ActionNotAllowed(f"Each file must be {filesizeformat(limit)} or smaller.")
    entry.save()
    stored = []
    try:
        for upload in uploads:
            stored.append(files.store(upload, entry.author, "workspace-files"))
        entry.files.add(*stored)
    except Exception:
        for file in stored:
            files.absolute(file).unlink(missing_ok=True)
        raise


def _tell(people, entry):
    where = [f"Batch {entry.project.batch.number}", entry.section and entry.section.title, entry.get_kind_display()]
    notify(
        people,
        f"workspace.{entry.kind.lower()}",
        " · ".join(filter(None, where)),
        entry.text[:200],
        related=entry.project,
        link=address(entry.project_id, entry.section_id, entry=entry.parent_id or entry.pk),
    )


def may_change(user, entry):
    """A member corrects or removes their own entry until a Project Hour takes it up or the Mentor replies (BR-354)."""
    if entry.kind == K.DONE and entry.todo.by_mentor:
        return False  # Submitted evidence can only change through withdrawal or a requested revision.
    return entry.author_id == user.pk and not entry.hour_id and not entry.replies.all()


def _own(user, project, entry_pk):
    require(user, "workspace.write", project)
    kinds = (K.NOTE, K.DONE, K.ASK)
    entry = project.workspace_updates.filter(pk=number(entry_pk), author=user, kind__in=kinds).first()
    if entry is None:
        raise ActionNotAllowed("You can change only your own entries.")
    if not may_change(user, entry):
        raise ActionNotAllowed(
            "This is part of a Project Hour already." if entry.hour_id else "Your Mentor has replied to this already."
        )
    return entry


@transaction.atomic
def correct(user, project, entry_pk, data, uploads=()):
    project = services.lock_milestone_project(project)
    entry = _own(user, project, entry_pk)
    removed = {str(pk) for pk in services._posted_list(data, "remove")}
    going = [file for file in entry.files.all() if str(file.pk) in removed]
    entry.text, entry.edited_at = clean(data, "text"), timezone.now()
    if entry.kind == K.ASK and not entry.text:
        raise ActionNotAllowed("Write your question first.")
    if entry.kind == K.NOTE and not (entry.text or uploads or entry.files.count() > len(going)):
        raise ActionNotAllowed("Add text or a file first.")
    store(entry, uploads)
    for file in going:
        _drop(file)
    return entry


@transaction.atomic
def remove(user, project, entry_pk):
    project = services.lock_milestone_project(project)
    entry = _own(user, project, entry_pk)
    if entry.kind == K.DONE:
        raise ActionNotAllowed("Undo the tick first.")
    going = list(entry.files.all())
    entry.delete()
    for file in going:
        _drop(file)


@transaction.atomic
def reply(user, project, entry_pk, text, key=""):
    """The Mentor's words under an entry. A question with a reply is answered."""
    project = services.lock_milestone_project(project)
    require(user, "workspace.guide", project)
    key = _key({"key": key, "entry": entry_pk, "text": text})
    sent = project.workspace_updates.filter(request_key=key).first() if key else None
    if sent:
        return sent
    entry = get_object_or_404(project.workspace_updates, pk=number(entry_pk), kind__in=BATCH)
    text = clean({"text": text}, "text")
    if not text:
        raise ActionNotAllowed("Write your reply first.")
    made = project.workspace_updates.create(
        author=user, kind=K.REPLY, parent=entry, section=entry.section, text=text, request_key=key
    )
    _tell(services.members(project), made)
    return made


def open_questions(projects):
    """{project pk: its questions without an answer, oldest first}."""
    rows = {}
    asked = WorkspaceUpdate.objects.filter(project__in=projects, kind=K.ASK, replies=None)
    for entry in asked.select_related("author", "section").prefetch_related("files").order_by("pk"):
        rows.setdefault(entry.project_id, []).append(entry)
    return rows


def since_read(projects, user):
    """The Batches' entries after the last one this Mentor marked as read. A new Mentor starts from the last Project
    Hour."""
    mark = WorkspaceRead.objects.filter(project=OuterRef("project"), mentor=user).values("last")
    entries = WorkspaceUpdate.objects.filter(project__in=projects, kind__in=BATCH)
    return entries.annotate(mark=Subquery(mark)).filter(Q(mark=None, hour=None) | Q(pk__gt=F("mark")))


def unread(projects, user):
    """Of those, the ones this Mentor has not replied to either. A reply on a section covers what the same person
    changed in it before."""
    replies = WorkspaceUpdate.objects.filter(kind=K.REPLY, author=user)
    same = {f"parent__{name}": OuterRef(name) for name in ("project", "section", "author")}
    later = replies.filter(parent__kind=K.SAVE, parent__pk__gt=OuterRef("pk"), **same)
    entries = since_read(projects, user).exclude(Exists(replies.filter(parent=OuterRef("pk"))))
    return entries.exclude(Exists(later), kind=K.SAVE)


def news(projects, user):
    """{project pk: {"asked": questions without an answer, "new": other entries this Mentor has not read, "suggested":
    sections to decide about}}, for the Batches that have any."""
    asked = WorkspaceUpdate.objects.filter(project__in=projects, kind=K.ASK, replies=None)
    new = unread(projects, user).exclude(pk__in=asked.values("pk"))
    rows = {}
    for name, found in {"asked": asked, "new": new, "suggested": suggested(projects)}.items():
        for pk, n in found.order_by().values_list("project").annotate(n=Count("pk")):
            rows.setdefault(pk, {"asked": 0, "new": 0, "suggested": 0})[name] = n
    return rows


@transaction.atomic
def mark_read(user, project, last):
    require(user, "workspace.guide", project)
    set_read(user, project, number(str(last)))


def set_read(user, project, last):
    mark, _ = WorkspaceRead.objects.get_or_create(project=project, mentor=user)
    if mark.last is None or last > mark.last:
        mark.last, mark.read_at = last, timezone.now()
        mark.save(update_fields=["last", "read_at"])


def read_by(project):
    """How far the Batch's Mentor has read, or None."""
    marks = project.workspace_reads.filter(mentor=services.mentor_user(project), last__isnull=False)
    return marks.select_related("mentor").first()


def show(user, projects):
    """A page is about to show these Batches' work to whoever checks it: entries up to here no longer grow, so what is
    read or taken up is what was on the screen. Returns {project pk: its newest entry}."""
    entries = WorkspaceUpdate.objects.filter(project__in=projects, kind__in=BATCH).order_by()
    newest = dict(entries.values_list("project").annotate(Max("pk")))
    marks = WorkspaceRead.objects.filter(project__in=projects).order_by()
    shown = dict(marks.values_list("project").annotate(Max("shown")))
    grown = sorted(pk for pk in newest if newest[pk] > shown.get(pk, 0))  # one order, so two tabs never lock each other
    WorkspaceRead.objects.bulk_create(
        [WorkspaceRead(project_id=pk, mentor=user, shown=newest[pk]) for pk in grown],
        update_conflicts=True,
        unique_fields=["project", "mentor"],
        update_fields=["shown"],
    )
    return newest


def shown_to(project):
    return project.workspace_reads.aggregate(shown=Max("shown"))["shown"] or 0


# ------------------------------------------------------------------ what is typed


def clean(data, key, limit=4000, *, name=""):
    value = (data.get(key) or "").strip().replace("\r\n", "\n")
    if len(value) > limit:
        raise ActionNotAllowed(f"Keep {name or key} within {limit:,} characters.")
    return value


def number(raw):
    raw = "" if raw is None else str(raw)
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 18:
        raise ActionNotAllowed("Choose from the list on the page.")
    return int(raw)


# ------------------------------------------------------------------ what a page shows of an entry


def changes(old, new, *, whole=True):
    """The new text with what was added and removed marked: lines first, then the words of the changed lines. Without
    `whole`, only the line before and after each change is shown of what stayed the same."""
    before, after = old.split("\n"), new.split("\n")
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=before, b=after).get_opcodes():
        gone, came = "\n".join(before[i1:i2]), "\n".join(after[j1:j2])
        if op == "equal":
            same = [line for line in after[j1:j2] if line.strip()]
            if not whole and len(same) > 2:
                same = [*(same[:1] if j1 else []), "…", *(same[-1:] if j2 < len(after) or i2 < len(before) else [])]
            out.append("".join(f"<p>{escape(line)}</p>" for line in same))
        elif len(gone) + len(came) > WORDS_COMPARED:
            out += [problem.diff_html(gone, ""), problem.diff_html("", came)]
        else:
            out.append(problem.diff_html(gone, came))
    return mark_safe("".join(out))


def present(entries, *, net=False):
    """Give each entry what a page shows of it: `parts`, the texts it changed in a section, `came`, the files it
    brought, and `gone`, the names of those it took out. With `net`, what one person did in a section in several
    sittings is one entry, the last, up to where the Mentor replied; what was put back again is none."""
    shown, latest = [], {}
    for entry in entries:
        entry.came, entry.gone = list(entry.files.all()), list(entry.changes.get("removed", []))
        entry.texts = [dict(row) for row in entry.changes.get("texts", [])]
        if net and entry.kind == K.SAVE:
            before = latest.get((entry.author_id, entry.section_id))
            latest[entry.author_id, entry.section_id] = entry
            if before and not before.replies.all():
                _take_in(entry, before)
                shown[shown.index(before)] = entry
                continue
        shown.append(entry)
    for entry in shown:
        entry.parts = [_part(row) for row in entry.texts if row["old"] != row["new"]]
    return [entry for entry in shown if entry.kind != K.SAVE or entry.parts or entry.came or entry.gone]


def _take_in(entry, before):
    texts = before.texts
    for row in entry.texts:
        same = [old for old in texts if (old["question"], old["new"]) == (row["question"], row["old"])]
        if same:
            same[0].update(new=row["new"], title=row["title"])
        else:  # someone else wrote there in between
            texts.append(row)
    entry.texts, entry.came, entry.gone = texts, before.came + entry.came, before.gone + entry.gone


def _part(row):
    """A first text has nothing to compare with and shows as it is."""
    marked = changes(row["old"], row["new"], whole=False) if row["old"] else ""
    return {"title": row["title"], "text": row["new"], "changes": marked}


def links_in(entry):
    """The links an entry brought: in its text, or new in the texts of a section."""
    found = _links(entry.text)
    for row in entry.changes.get("texts", []):
        found += [link for link in _links(row["new"]) if link not in _links(row["old"])]
    return list(dict.fromkeys(found))


def _links(text):
    return [link.rstrip(".,;:!?)") for link in LINK.findall(text)]
