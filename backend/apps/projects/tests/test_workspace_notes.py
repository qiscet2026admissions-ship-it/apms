"""Notes, questions and replies in the Workspace: who writes and corrects them, and what is unread (BR-348 to 356)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template import Context, Template

from apps.batches import services as batches
from apps.core.permissions import ActionNotAllowed, can
from apps.notifications.models import Notification
from apps.projects import workspace, workspace_sections
from apps.projects.models import ProgressLog, WorkspaceUpdate
from conftest import enrollment_ids

K = WorkspaceUpdate.Kind


@pytest.fixture
def team(section, batch, file_root):
    return {
        "project": batch.project,
        "mentor": section["kumar"],
        "users": [student.user for student in section["students"][:3]],
        "outsider": section["students"][3].user,
        "root": file_root,
    }


def note(user, project, text="Login page works", kind=K.NOTE, uploads=(), **data):
    return workspace.write(user, project, kind, {"text": text, **data}, uploads)


def picture(name="screen.png"):
    return SimpleUploadedFile(name, b"\x89PNG", content_type="image/png")


def hour(project):
    log = ProgressLog.objects.create(
        project=project, mentor=project.batch.mentor_assignment.faculty, work_completed="x", pending_work="y"
    )
    project.workspace_updates.update(hour=log)
    return log


def test_a_note_needs_text_or_a_file(team, semester):
    project, (first, *_) = team["project"], team["users"]
    section = workspace_sections.configure(team["mentor"], semester, {"title": "Architecture"}, project)
    with pytest.raises(ActionNotAllowed, match="text or a file"):
        note(first, project, "  \n")
    with pytest.raises(ActionNotAllowed, match="Write your question"):
        note(first, project, "", K.ASK, [picture()])
    only_file = note(first, project, "", uploads=[picture()], section=str(section.pk))
    assert only_file.files.get().original_file_name == "screen.png" and only_file.section == section
    with pytest.raises(ActionNotAllowed, match="4,000"):
        note(first, project, "x" * 4001)
    for stranger in (team["outsider"], team["mentor"]):
        with pytest.raises(ActionNotAllowed):
            note(stranger, project)


def test_a_retry_adds_nothing(team):
    project, (first, second, _) = team["project"], team["users"]
    made = note(first, project, key="abc", uploads=[picture()])
    assert note(first, project, key="abc", uploads=[picture()]) == made
    assert note(second, project, key="other") != made
    assert note(second, project) != note(second, project)  # no key: two notes
    assert len([p for p in team["root"].rglob("*.png")]) == 1


def test_notes_change_until_the_project_hour(team):
    project, (first, second, _) = team["project"], team["users"]
    entry = note(first, project, uploads=[picture("a.png"), picture("b.png")])
    with pytest.raises(ActionNotAllowed):
        workspace.correct(second, project, entry.pk, {"text": "Not mine"})
    a = entry.files.get(original_file_name="a.png")
    workspace.correct(first, project, entry.pk, {"text": "Login works", "remove": [str(a.pk)]}, [picture("c.png")])
    entry.refresh_from_db()
    assert entry.text == "Login works" and entry.edited_at
    assert sorted(f.original_file_name for f in entry.files.all()) == ["b.png", "c.png"]
    with pytest.raises(ActionNotAllowed, match="text or a file"):
        workspace.correct(first, project, entry.pk, {"text": "", "remove": [str(f.pk) for f in entry.files.all()]})
    workspace.remove(first, project, note(first, project, "Wrong").pk)
    assert project.workspace_updates.count() == 1
    hour(project)
    entry.refresh_from_db()
    assert not workspace.may_change(first, entry)
    for change in (workspace.remove, lambda *a: workspace.correct(*a, {"text": "Later"})):
        with pytest.raises(ActionNotAllowed, match="part of a Project Hour"):
            change(first, project, entry.pk)


def test_a_replied_entry_stays_as_it_is(team):
    project, (first, *_) = team["project"], team["users"]
    entry = note(first, project)
    workspace.reply(team["mentor"], project, entry.pk, "Add a password reset")
    with pytest.raises(ActionNotAllowed, match="replied"):
        workspace.remove(first, project, entry.pk)


def test_several_questions_stay_open_until_each_is_answered(team):
    project, mentor, (first, second, _) = team["project"], team["mentor"], team["users"]
    one, two = note(first, project, "Which database?", K.ASK), note(second, project, "Which host?", K.ASK)
    told = Notification.objects.filter(notification_type="workspace.ask")
    assert {(n.user, n.message) for n in told} == {(mentor, "Which database?"), (mentor, "Which host?")}
    assert workspace.open_questions([project]) == {project.pk: [one, two]}
    with pytest.raises(ActionNotAllowed):
        workspace.reply(first, project, one.pk, "Ours")
    with pytest.raises(ActionNotAllowed, match="Write your reply"):
        workspace.reply(mentor, project, one.pk, " ")
    answer = workspace.reply(mentor, project, one.pk, "PostgreSQL")
    assert (answer.kind, answer.parent) == (K.REPLY, one)
    assert workspace.open_questions([project]) == {project.pk: [two]}
    assert Notification.objects.filter(notification_type="workspace.reply", message="PostgreSQL").count() == 3
    assert [r.text for r in workspace.stream(project).get(pk=one.pk).replies.all()] == ["PostgreSQL"]


def test_read_marks(section, team):
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    note(first, project, "Before the hour")
    hour(project)

    def unread(user):
        return list(workspace.unread([project], user).order_by("pk"))

    assert unread(mentor) == []  # a Project Hour took it up
    one, two = note(first, project, "One"), note(first, project, "Two")
    assert unread(mentor) == [one, two]
    workspace.mark_read(mentor, project, one.pk)
    assert unread(mentor) == [two]
    workspace.mark_read(mentor, project, two.pk)
    workspace.mark_read(mentor, project, one.pk)  # an older page does not take it back
    assert unread(mentor) == []
    mark = workspace.read_by(project)
    assert (mark.mentor, mark.last) == (mentor, two.pk)
    with pytest.raises(ActionNotAllowed):
        workspace.mark_read(first, project, two.pk)
    assert unread(section["menon"]) == [one, two]  # a new Mentor: since the last hour
    three, four = note(first, project, "Three"), note(first, project, "Four")
    workspace.reply(mentor, project, three.pk, "Good")
    assert unread(mentor) == [four]  # what the Mentor replied to is read; the reply is not the Batch's work
    assert unread(section["menon"]) == [one, two, three, four]


def test_a_reply_on_a_section_covers_what_the_same_person_changed_before(team, semester):
    project, mentor, (first, second, _) = team["project"], team["mentor"], team["users"]
    section = workspace_sections.configure(mentor, semester, {"title": "Architecture"}, project)

    def change(user, text, revision):
        workspace_sections.save(user, project, section.pk, {"notes": text}, {"notes": str(revision)})
        workspace.show(mentor, [project])  # the next change is a new entry
        return project.workspace_updates.filter(kind=K.SAVE).latest("pk")

    one, other, two = change(first, "One", 0), change(second, "One, two", 1), change(first, "One, two, three", 2)
    asked = note(first, project, "Which host?", K.ASK)
    workspace.reply(mentor, project, two.pk, "Clear")
    assert list(workspace.unread([project], mentor).order_by("pk")) == [other, asked]
    three = change(first, "Four", 3)
    assert list(workspace.unread([project], mentor).order_by("pk")) == [other, asked, three] and one.pk < other.pk


def test_a_file_over_the_limit_is_refused_and_nothing_stays_on_disk(team, semester):
    project, (first, *_) = team["project"], team["users"]
    limit = project.semester.deliverable_max_bytes
    big = SimpleUploadedFile("video.mp4", b"")
    big.size = limit + 1
    with pytest.raises(ActionNotAllowed, match="or smaller"):
        note(first, project, uploads=[picture(), big])
    assert not project.workspace_updates.exists() and not list(team["root"].rglob("*.png"))


def test_odd_text_is_safe():
    page = Template("{% load apms %}{{ text|links }}")
    shown = page.render(
        Context({"text": "<b>x</b>\nhttps://example.org/a?b=1&c=2 javascript:alert(1) www.example.org"})
    )
    assert "&lt;b&gt;x&lt;/b&gt;<br>" in shown
    assert '<a href="https://example.org/a?b=1&amp;c=2" target="_blank" rel="noopener noreferrer nofollow">' in shown
    assert 'href="javascript' not in shown and shown.count("<a ") == 2


def test_files_follow_the_membership(section, team):
    from apps.batches import changes

    project, mentor, offering = team["project"], team["mentor"], section["offering"]
    ids = enrollment_ids(offering, "22CS004", "22CS005")
    other = batches.create_batch(mentor, offering, 2, ids, ids[0])
    mover = team["users"][1]
    file = note(mover, project, uploads=[picture()]).files.get()
    assert can(mover, "file.download", file) and can(mentor, "file.download", file)
    assert not can(section["menon"], "file.download", file)
    changes.transfer_student(mentor, project.batch, other, enrollment_ids(offering, "22CS002")[0], None)
    assert not can(mover, "file.download", file)
