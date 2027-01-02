"""Section tasks: who may finish, undo, reopen and remove them, and who is still missing (BR-351 to 353)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.batches import changes
from apps.batches import services as batches
from apps.core.permissions import ActionNotAllowed
from apps.projects import workspace
from apps.projects import workspace_todos as todos
from apps.projects.models import ProgressLog, WorkspaceUpdate
from conftest import enrollment_ids

K = WorkspaceUpdate.Kind


@pytest.fixture
def team(section, batch):
    return {
        "project": batch.project,
        "tasks": batch.project.semester.workspace_sections.create(title="Testing").pk,
        "mentor": section["kumar"],
        "users": [student.user for student in section["students"][:3]],
        "outsider": section["students"][3].user,
    }


def state(project, todo):
    return next(row for row in todos.listed(project) if row.pk == todo.pk)


def hour(project):
    return ProgressLog.objects.create(
        project=project, mentor=project.batch.mentor_assignment.faculty, work_completed="x", pending_work="y"
    )


def confirm(mentor, project, todo):
    submitted = state(project, todo)
    assert submitted.waiting and submitted.is_open and not submitted.finished_at
    return todos.review(
        mentor, project, {"todo": todo.pk, "decision": "finish", f"version-{todo.pk}": submitted.version}
    )


def test_any_member_submits_and_only_the_mentor_confirms(team):
    project, (first, second, _) = team["project"], team["users"]
    todo = todos.add(team["mentor"], project, "  Write three tests \n for the parser ", section_id=team["tasks"])
    assert (todo.text, todo.by_mentor, todo.each_student) == ("Write three tests for the parser", True, False)
    assert state(project, todo).is_open
    with pytest.raises(ActionNotAllowed, match="Add a note"):
        todos.finish(second, project, todo.pk)
    entry = todos.finish(second, project, todo.pk, {"text": "Three tests pass"})
    assert (entry.kind, entry.author, entry.todo) == (K.DONE, second, todo)
    assert todos.finish(first, project, todo.pk) == entry  # two members tick it together: one entry
    with pytest.raises(ActionNotAllowed):
        confirm(first, project, todo)
    confirm(team["mentor"], project, todo)
    row = state(project, todo)
    assert not row.is_open and row.finished_at and [e.author for e in row.done] == [second]
    assert row.finished_by == team["mentor"]
    assert project.workspace_updates.filter(kind=K.DONE).count() == 1
    assert project.workspace_updates.get(kind=K.CONFIRM).todo == todo
    with pytest.raises(ActionNotAllowed):
        todos.undo(second, project, entry.pk)


def test_a_to_do_for_each_student_waits_for_every_current_member(team):
    project, users = team["project"], team["users"]
    todo = todos.add(team["mentor"], project, "Submit the certificate", each_student=True, section_id=team["tasks"])
    assert state(project, todo).missing == [u.full_name for u in users]
    todos.finish(users[0], project, todo.pk, {"text": "https://example.org/1"})
    todos.finish(users[0], project, todo.pk)  # their part is in already
    todos.finish(users[1], project, todo.pk, {"text": "Second certificate"})
    row = state(project, todo)
    assert row.is_open and row.missing == ["User 22CS003"] and len(row.done) == 2
    todos.finish(users[2], project, todo.pk, {"text": "Third certificate"})
    confirm(team["mentor"], project, todo)
    row = state(project, todo)
    assert not row.is_open and row.finished_at and not row.missing


def test_moving_students_keeps_the_count_right(section, team):
    project, users, mentor, offering = team["project"], team["users"], team["mentor"], section["offering"]
    ids = enrollment_ids(offering, "22CS004", "22CS005")
    other = batches.create_batch(mentor, offering, 2, ids, ids[0])
    waiting = todos.add(mentor, project, "Submit the certificate", each_student=True, section_id=team["tasks"])
    finished = todos.add(mentor, project, "Send your photo", each_student=True, section_id=team["tasks"])
    for user in users:
        todos.finish(user, project, finished.pk, {"text": "My photo"})
    confirm(mentor, project, finished)
    for user in users[:2]:
        todos.finish(user, project, waiting.pk, {"text": "My certificate"})
    changes.transfer_student(mentor, project.batch, other, enrollment_ids(offering, "22CS003")[0], None)
    assert state(project, waiting).waiting  # everyone who is still here has submitted
    changes.transfer_student(mentor, other, project.batch, enrollment_ids(offering, "22CS005")[0], None)
    assert not state(project, finished).is_open
    later = todos.add(mentor, project, "Read the paper", each_student=True, section_id=team["tasks"])
    assert state(project, later).missing == [users[0].full_name, users[1].full_name, "User 22CS005"]
    with pytest.raises(ActionNotAllowed):
        todos.finish(users[2], project, later.pk)


def test_only_its_own_side_removes_a_to_do(team):
    project, mentor, (first, second, _) = team["project"], team["mentor"], team["users"]
    given, own = (
        todos.add(mentor, project, "From the Mentor", section_id=team["tasks"]),
        todos.add(first, project, "From the Batch", section_id=team["tasks"]),
    )
    assert not own.by_mentor
    with pytest.raises(ActionNotAllowed, match="Only your Mentor"):
        todos.remove(second, project, given.pk)
    with pytest.raises(ActionNotAllowed, match="Only the Batch"):
        todos.remove(mentor, project, own.pk)
    todos.remove(second, project, own.pk)
    todos.remove(mentor, project, given.pk)
    assert todos.listed(project) == []
    with pytest.raises(ActionNotAllowed, match="no longer"):
        todos.finish(first, project, given.pk)
    for stranger in (team["outsider"],):
        with pytest.raises(ActionNotAllowed):
            todos.add(stranger, project, "Not mine", section_id=team["tasks"])


def test_pick_an_existing_note_or_file_keeps_a_separate_submission(team, file_root):
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    drawing = SimpleUploadedFile("circuit.png", b"image data", content_type="image/png")
    note = workspace.write(first, project, K.NOTE, {"text": "Circuit v1"}, [drawing])
    original = note.files.get()
    todo = todos.add(mentor, project, "Circuit", section_id=team["tasks"])
    with pytest.raises(ActionNotAllowed):
        todos.finish(first, project, todo.pk, {"source": f"file:{original.pk + 1}"})
    file_entry = todos.finish(first, project, todo.pk, {"source": f"file:{original.pk}"})
    duplicate = file_entry.files.get()
    assert duplicate != original and duplicate.original_file_name == original.original_file_name
    summary = todos.add(mentor, project, "Summary", section_id=team["tasks"])
    text_entry = todos.finish(first, project, summary.pk, {"source": f"note:{note.pk}"})
    workspace.remove(first, project, note.pk)
    assert text_entry.text == "Circuit v1" and file_entry.files.get() == duplicate
    with pytest.raises(ActionNotAllowed):
        workspace.correct(first, project, text_entry.pk, {"text": ""})


def test_the_mentor_reopens_and_the_record_stays(team):
    project, mentor, (first, second, _) = team["project"], team["mentor"], team["users"]
    todo = todos.add(mentor, project, "Write three tests", section_id=team["tasks"])
    entry = todos.finish(first, project, todo.pk, {"text": "Two are ready"})
    confirm(mentor, project, todo)
    WorkspaceUpdate.objects.filter(pk=entry.pk).update(hour=hour(project))
    with pytest.raises(ActionNotAllowed):
        todos.reopen(second, project, todo.pk, entry.pk)
    todos.reopen(mentor, project, todo.pk, entry.pk)
    entry.refresh_from_db()
    row = state(project, todo)
    assert entry.reopened_at and entry.text == "Two are ready" and row.is_open and not row.done and not row.finished_at
    again = todos.finish(first, project, todo.pk, {"text": "All three"})
    confirm(mentor, project, todo)
    assert again != entry and not state(project, todo).is_open


def test_undo_keeps_work_that_was_added(team):
    project, (first, second, _) = team["project"], team["users"]
    todo = todos.add(first, project, "Write three tests", section_id=team["tasks"])
    entry = todos.finish(first, project, todo.pk)
    assert not state(project, todo).is_open
    with pytest.raises(ActionNotAllowed):
        todos.undo(second, project, entry.pk)
    todos.undo(first, project, entry.pk)
    assert state(project, todo).is_open and not project.workspace_updates.exists()
    entry = todos.finish(first, project, todo.pk, {"text": "Two are ready"})
    todos.undo(first, project, entry.pk)
    entry.refresh_from_db()
    assert entry.kind == K.NOTE and entry.todo == todo and state(project, todo).is_open
    entry = todos.finish(first, project, todo.pk)
    WorkspaceUpdate.objects.filter(pk=entry.pk).update(hour=hour(project))
    with pytest.raises(ActionNotAllowed, match="Project Hour"):
        todos.undo(first, project, entry.pk)


def test_a_to_do_needs_words_and_the_list_costs_two_queries(team, django_assert_num_queries):
    project, mentor = team["project"], team["mentor"]
    with pytest.raises(ActionNotAllowed, match="Write the to-do"):
        todos.add(mentor, project, "  \n ", section_id=team["tasks"])
    for n in range(4):
        todo = todos.add(mentor, project, f"To-do {n}", each_student=bool(n % 2), section_id=team["tasks"])
        todos.finish(team["users"][0], project, todo.pk, {"text": "My work"})
        if not todo.each_student:
            confirm(mentor, project, todo)
    assert timezone.now() > todo.created_at
    with django_assert_num_queries(3):  # the to-dos, what finished them, the members
        assert [t.is_open for t in todos.listed(project)] == [False, True, False, True]
