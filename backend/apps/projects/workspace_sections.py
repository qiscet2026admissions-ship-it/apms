"""Sections of the Workspace: their questions, what a Batch writes under them while others write too, and who adds and
removes them (BR-348, BR-350, BR-356, BR-359)."""

import re

from django.db import transaction
from django.db.models import Count, Exists, F, Max, OuterRef, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.audit.services import record
from apps.core.permissions import ActionNotAllowed, require
from apps.notifications.services import notify
from apps.years.services import lock_semester

from . import problem, services, workspace
from .deliverables import _drop
from .models import (
    WorkspaceAnswer,
    WorkspaceFile,
    WorkspaceKeptText,
    WorkspaceQuestion,
    WorkspaceSection,
    WorkspaceUpdate,
)

K = WorkspaceUpdate.Kind
NOTES = "notes"  # the box under the questions
LIMIT = 50000  # letters in one box
ROW = re.compile(r"question-(new-)?(\d{1,9})")


# ------------------------------------------------------------------ reading


def questions(sections, project):
    """The questions a Batch has: those of the section, then the Mentor's extra ones."""
    asked = WorkspaceQuestion.objects.filter(section__in=sections).filter(Q(project=None) | Q(project=project))
    return asked.order_by(F("project").asc(nulls_first=True), "position", "pk")


def boxes(project, sections):
    """{section pk: one box for each question, then one for other notes}: the text now, who wrote it last, and the
    second text of two members who wrote at once. A removed question stays while there is text under it."""
    kept = Prefetch("kept", WorkspaceKeptText.objects.select_related("author").order_by("pk"))
    answers = project.workspace_answers.filter(section__in=sections).select_related("author").prefetch_related(kept)
    answers = {(answer.section_id, answer.question_id): answer for answer in answers}
    rows = {section.pk: [] for section in sections}
    for question in questions(sections, project):
        answer = answers.get((question.section_id, question.pk))
        if not question.removed_at or (answer and (answer.text or answer.kept.all())):
            box = _box(str(question.pk), question.text, answer)
            rows[question.section_id].append({**box, "asked": not question.removed_at})
    for pk, found in rows.items():
        found.append(_box(NOTES, "Other notes" if found else "Notes", answers.get((pk, None))))
    return rows


def _box(key, title, answer):
    return {
        "key": key,
        "title": title,
        "asked": False,  # one of the guiding questions as they are now
        "text": answer.text if answer else "",
        "revision": answer.revision if answer else 0,
        "author": answer.author if answer and answer.revision else None,
        "at": answer.updated_at if answer else None,
        "kept": list(answer.kept.all()) if answer else [],
    }


def states(project, sections):
    """{section pk: what the list of sections tells}: when something last changed, questions to the Mentor without an
    answer, boxes with two texts, and how many guiding questions have an answer."""
    rows = {section.pk: {"of": 0, "answered": 0, "asked": 0, "kept": 0, "changed": None} for section in sections}
    entries = project.workspace_updates.filter(section__in=rows, kind__in=workspace.BATCH).order_by()
    unanswered = Count("pk", filter=Q(kind=K.ASK, replies=None))
    for row in entries.values("section_id").annotate(changed=Max("created_at"), asked=unanswered):
        rows[row.pop("section_id")].update(row)
    written = project.workspace_answers.filter(question=OuterRef("pk")).exclude(text="")
    asked = questions(rows, project).filter(removed_at=None).order_by().values("section_id")
    for row in asked.annotate(of=Count("pk"), answered=Count("pk", filter=Exists(written))):
        rows[row.pop("section_id")].update(row)
    kept = WorkspaceKeptText.objects.filter(answer__project=project, answer__section__in=rows).order_by()
    for pk, n in kept.values_list("answer__section").annotate(n=Count("answer", distinct=True)):
        rows[pk]["kept"] = n
    pending = project.todos.filter(removed_at=None, finished_at=None, section_id__in=rows).order_by()
    for pk, n in pending.values_list("section_id").annotate(n=Count("pk")):
        rows[pk]["open_tasks"] = n
    return rows


def files(project, sections):
    """{section pk: the files in it now, oldest first}."""
    rows = {section.pk: [] for section in sections}
    found = WorkspaceFile.objects.filter(update__project=project, update__section__in=rows, update__kind=K.SAVE)
    for row in found.filter(removed_at=None).select_related("file", "update").order_by("pk"):
        rows[row.update.section_id].append(row.file)
    return rows


# ------------------------------------------------------------------ writing


def writable(project, pk):
    """A section to write in, also when it was removed while the Batch had it open: no text is lost."""
    scope = project.semester.workspace_sections.filter(Q(project=None) | Q(project=project), suggested_by=None)
    return get_object_or_404(scope, pk=workspace.number(pk))


@transaction.atomic
def save(user, project, section_pk, texts, base, uploads=(), remove=()):
    """Save what a member changed. `texts` maps boxes to text, `base` maps them to the revision the writer had.

    A box that someone else saved since then keeps the newer text, and this writer's text waits beside it for the
    Batch to choose. Returns the new revision of each box that was saved."""
    project = services.lock_milestone_project(project)
    require(user, "workspace.write", project)
    section = writable(project, section_pk)
    asked = {str(question.pk): question for question in questions([section], project)}
    answers = {answer.question_id: answer for answer in project.workspace_answers.filter(section=section)}
    now, changes, saved = timezone.now(), [], {}
    for key, text in texts.items():
        if key != NOTES and key not in asked:
            raise ActionNotAllowed("Choose from the list on the page.")
        text = workspace.clean({"text": text}, "text", LIMIT, name="each answer")
        question = asked.get(key)
        answer = answers.get(question and question.pk)
        answer = answer or WorkspaceAnswer(project=project, section=section, question=question, author=user)
        if text == answer.text:
            continue
        if workspace.number(base.get(key) or 0) == answer.revision:
            changes.append(_write(answer, text, user, now, notes="Other notes" if asked else ""))
            saved[key] = answer.revision
        elif text:
            answer.kept.update_or_create(author=user, defaults={"text": text, "created_at": now})
        else:  # emptied over a newer text: the newer one stays, and there is nothing to choose
            answer.kept.filter(author=user).delete()
    taken_out = {str(pk) for pk in remove}
    going = files(project, [section])[section.pk] if taken_out else []
    going = [file for file in going if str(file.pk) in taken_out]
    if changes or uploads or going:
        _log(user, project, section, changes, uploads, going, now)
    return saved


def _write(answer, text, author, now, notes=""):
    """Put text in a box; returns the change for the entry."""
    title = answer.question.text if answer.question else notes
    change = {"question": answer.question_id, "title": title, "old": answer.text, "new": text}
    answer.text, answer.author, answer.updated_at = text, author, now
    answer.revision += 1
    answer.save()
    return change


def _log(author, project, section, changes, uploads, going, now):
    """One entry for what a person changes in a section without a break of ten minutes."""
    latest = project.workspace_updates.filter(kind=K.SAVE, section=section, author=author).first()
    entry = latest if latest and _goes_on(latest, changes, now) else None
    entry = entry or WorkspaceUpdate(project=project, section=section, author=author, kind=K.SAVE)
    texts = {row["question"]: row for row in entry.changes.get("texts", [])}
    for change in changes:
        before = texts.get(change["question"])
        texts[change["question"]] = {**change, "old": before["old"]} if before else change
    texts = [row for row in texts.values() if row["old"] != row["new"]]
    own = set(entry.files.values_list("pk", flat=True)) if entry.pk else set()
    gone = [file.original_file_name for file in going if file.pk not in own]
    entry.changes = {"texts": texts, "removed": entry.changes.get("removed", []) + gone}
    entry.created_at = now
    workspace.store(entry, uploads)
    # The entry that brought a file keeps it. One added by a slip a moment ago leaves no trace.
    brought = WorkspaceFile.objects.filter(update__project=project, file__in=going)
    brought.exclude(file__in=own).update(removed_at=now)
    for file in going:
        if file.pk in own:
            _drop(file)
    if not texts and not entry.changes["removed"] and not entry.files.exists():
        entry.delete()  # everything was put back as it was


def _goes_on(entry, changes, now):
    """Not once a page of the Mentor showed it, and not over what someone else wrote in between."""
    if entry.hour_id or now - entry.created_at >= problem.GROUP_WINDOW or entry.pk <= workspace.shown_to(entry.project):
        return False
    written = {row["question"]: row["new"] for row in entry.changes["texts"]}
    return all(written.get(change["question"], change["old"]) == change["old"] for change in changes)


@transaction.atomic
def choose(user, project, kept_pk, keep, base):
    """Settle a box with two texts: the one in it stays, or the other one takes its place. `base` is the revision the
    member compared with."""
    project = services.lock_milestone_project(project)
    require(user, "workspace.write", project)
    kept = WorkspaceKeptText.objects.filter(pk=workspace.number(kept_pk), answer__project=project)
    kept = kept.select_related("answer__section", "answer__question", "author").first()
    if kept is None:
        raise ActionNotAllowed("One of the two texts was chosen already.")
    answer = kept.answer
    if workspace.number(base or 0) != answer.revision:
        raise ActionNotAllowed("The other text has changed. Compare them again.")
    if keep == "other" and kept.text != answer.text:
        now = timezone.now()
        notes = "Other notes" if questions([answer.section], project).exists() else ""
        change = _write(answer, kept.text, kept.author, now, notes)
        _log(kept.author, project, answer.section, [change], [], [], now)
    kept.delete()
    return answer.section


# ------------------------------------------------------------------ setting up


@transaction.atomic
def configure(user, semester, data, project=None):
    """Add or change a section: a shared one (the Head), a Batch's own (its Mentor), or the Mentor's extra questions
    for one Batch under a shared one. Questions come one per field; an emptied one is removed (BR-356)."""
    if project is None:
        semester = lock_semester(semester.pk)
        require(user, "semester.configure", semester)
    else:
        project = services.lock_milestone_project(project)
        require(user, "workspace.guide", project)
        semester = project.semester
    chosen = workspace.number(data["section"]) if data.get("section") else None
    section = semester.workspace_sections.filter(project=None, pk=chosen).first() if project and chosen else None
    if section:
        _ask(section, project, data)
    else:
        section = _settle_section(semester, project, chosen, data)
        _ask(section, None, data)
    record(user, "workspace.configure", section, new={"title": section.title, "revision": section.revision})
    return section


def _settle_section(semester, project, chosen, data):
    """The name and the milestone, saved."""
    own = semester.workspace_sections.filter(project=project)
    title = " ".join(workspace.clean(data, "title", 120, name="the name").split())
    if not title:
        raise ActionNotAllowed("Enter a section name.")
    if chosen:
        section = get_object_or_404(own.filter(suggested_by=None), pk=chosen)
        if data.get("revision") != str(section.revision):
            raise ActionNotAllowed("Someone changed this section. Check it, then save again.")
        section.revision += 1
    else:  # one that was removed comes back with what was written in it, and a suggestion is taken up
        waiting = own.filter(title__iexact=title).exclude(removed_at=None, suggested_by=None)
        section = waiting.first() or WorkspaceSection(semester=semester, project=project)
        if section.pk:
            section.questions.filter(project=None, removed_at=None).update(removed_at=timezone.now())
        section.removed_at = section.suggested_by = None
    # One Batch's own section never keeps a name from the Head.
    taken = workspace.sections(project) if project else own.filter(removed_at=None)
    if taken.exclude(pk=section.pk).filter(title__iexact=title).exists():
        raise ActionNotAllowed("A section with this name already exists. Choose another name.")
    section.title, section.milestone = title, None
    if data.get("milestone"):
        milestones = semester.milestones.filter(active=True)
        section.milestone = get_object_or_404(milestones, pk=workspace.number(data["milestone"]))
    section.save()
    return section


def _ask(section, project, data):
    """Fields question-<pk> and question-new-<n>, in the order of the page. Rewording keeps the answers, and so does
    asking a removed question again."""
    asked = {question.pk: question for question in section.questions.filter(project=project)}
    for place, name in enumerate([name for name in data if ROW.fullmatch(name)]):
        new, number = ROW.fullmatch(name).groups()
        text = " ".join(workspace.clean(data, name, name="each question").split())
        if new:
            if not text:
                continue
            same = (old for old in asked.values() if old.removed_at and old.text.lower() == text.lower())
            question = next(same, None) or WorkspaceQuestion(section=section, project=project)
        else:
            question = asked.get(int(number))
            if question is None:
                raise ActionNotAllowed("Choose from the list on the page.")
        question.position = place
        if text:
            question.text, question.removed_at = text, None
        elif not question.removed_at:
            question.removed_at = timezone.now()
        question.save()


@transaction.atomic
def set_closed(user, project, section_pk, *, closed):
    project = services.lock_milestone_project(project)
    require(user, "workspace.guide", project)
    section = get_object_or_404(workspace.sections(project), pk=workspace.number(section_pk))
    if section.closed != closed:
        if closed:
            section.closed_for.add(project)
        else:
            section.closed_for.remove(project)
        record(user, "workspace.section_status", section, new={"project": project.pk, "closed": closed})
    return section


@transaction.atomic
def remove(user, semester, section_pk, project=None):
    """Take a section away: from every Batch (the Head) or from one (its Mentor). A Batch that wrote in it keeps it."""
    if project is None:
        semester = lock_semester(semester.pk)
        require(user, "semester.configure", semester)
    else:
        project = services.lock_milestone_project(project)
        require(user, "workspace.guide", project)
        semester = project.semester
    own = semester.workspace_sections.filter(project=project, suggested_by=None, removed_at=None)
    section = get_object_or_404(own, pk=workspace.number(section_pk))
    section.removed_at = timezone.now()
    section.save(update_fields=["removed_at"])
    record(user, "workspace.remove_section", section, new={"title": section.title})
    return section


@transaction.atomic
def suggest(user, project, title):
    """A member proposes a section; the Mentor adds it with one click."""
    project = services.lock_milestone_project(project)
    require(user, "workspace.write", project)
    title = " ".join(workspace.clean({"title": title}, "title", 120, name="the name").split())
    if not title:
        raise ActionNotAllowed("Enter a section name.")
    if workspace.sections(project).filter(title__iexact=title).exists():
        raise ActionNotAllowed("Your Workspace has this section already.")
    if workspace.suggested([project]).filter(title__iexact=title).exists():
        raise ActionNotAllowed("This section is suggested already.")
    if not project.batch.mentor_assignment.active:
        raise ActionNotAllowed("This Batch has no active Mentor.")
    section = project.workspace_sections.create(semester=project.semester, title=title, suggested_by=user)
    notify(
        [services.mentor_user(project)],
        "workspace.suggest",
        f"Batch {project.batch.number} · Section suggested",
        title,
        related=project,
        link=workspace.address(project.pk),
    )
    return section


@transaction.atomic
def settle(user, project, section_pk, add):
    """The Mentor adds a suggested section or not; the student who suggested it may take it back."""
    project = services.lock_milestone_project(project)
    section = workspace.suggested([project]).filter(pk=workspace.number(section_pk)).first()
    own = section and section.suggested_by_id == user.pk and not add
    require(user, "workspace.write" if own else "workspace.guide", project)
    if section is None:
        raise ActionNotAllowed("This suggestion is no longer waiting.")
    if not add:
        section.delete()
        return None
    if workspace.sections(project).filter(title__iexact=section.title).exists():
        raise ActionNotAllowed("A section with this name already exists.")
    section.suggested_by = None
    section.save(update_fields=["suggested_by"])
    record(user, "workspace.configure", section, new={"title": section.title, "revision": section.revision})
    return section


def copy(source, target, years_offset):
    """years.copy_handlers: the shared sections with their questions, each linked to the milestone at the same place."""
    shared = {"project": None, "removed_at": None}
    taken = {title.lower() for title in target.workspace_sections.filter(**shared).values_list("title", flat=True)}
    milestones = {m.sequence_no: m for m in target.milestones.all()}
    for section in source.workspace_sections.filter(**shared).select_related("milestone"):
        if section.title.lower() in taken:
            continue
        milestone = milestones.get(section.milestone.sequence_no) if section.milestone else None
        made = target.workspace_sections.create(title=section.title, milestone=milestone)
        for question in section.questions.filter(**shared):
            made.questions.create(text=question.text, position=question.position)
