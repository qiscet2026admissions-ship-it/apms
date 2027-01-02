"""Sections: their questions, saving while others write, and who adds and removes them (BR-348, 350, 356, 359)."""

import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from apps.batches import services as batches
from apps.core.permissions import ActionNotAllowed
from apps.files.models import FileRecord
from apps.notifications.models import Notification
from apps.projects import workspace, workspace_page, workspace_sections, workspace_todos
from apps.projects.models import WorkspaceAnswer, WorkspaceQuestion, WorkspaceUpdate
from apps.years import services as years
from conftest import enrollment_ids

K = WorkspaceUpdate.Kind
WHY, HOW = "Why this design?", "What happens when a part fails?"


def rows(*texts):
    return {f"question-new-{n}": text for n, text in enumerate(texts)}


@pytest.fixture
def architecture(head, semester):
    return workspace_sections.configure(head, semester, {"title": "Architecture", **rows(WHY, HOW)})


@pytest.fixture
def team(section, batch, file_root, architecture):
    why, how = architecture.questions.all()
    return {
        "project": batch.project,
        "mentor": section["kumar"],
        "users": [student.user for student in section["students"][:3]],
        "why": str(why.pk),
        "how": str(how.pk),
    }


@pytest.fixture
def other(section, batch):
    """The project of another Batch of the same Mentor."""
    rolls = enrollment_ids(section["offering"], "22CS004", "22CS005", "22CS006")
    return batches.create_batch(section["kumar"], section["offering"], 2, rolls, rolls[0]).project


def save(team, user, section, texts, base=None, **more):
    return workspace_sections.save(user, team["project"], section.pk, texts, base or {}, **more)


def boxes(project, section):
    return workspace_sections.boxes(project, [section])[section.pk]


def box(team, section, key):
    return next(row for row in boxes(team["project"], section) if row["key"] == key)


def progress(team, section):
    state = workspace_sections.states(team["project"], [section])[section.pk]
    return state["answered"], state["of"]


def entries(team):
    return list(team["project"].workspace_updates.filter(kind=K.SAVE).order_by("pk"))


def later(minutes):
    WorkspaceUpdate.objects.update(created_at=timezone.now() - datetime.timedelta(minutes=minutes))


def test_only_the_mentor_can_close_a_section_for_this_batch(client, team, architecture, other):
    project, mentor, student = team["project"], team["mentor"], team["users"][0]
    testing = project.semester.workspace_sections.create(title="Testing")
    task = workspace_todos.add(mentor, project, "Draw the flow", section_id=architecture.pk)
    with pytest.raises(ActionNotAllowed):
        workspace_sections.set_closed(student, project, architecture.pk, closed=True)
    client.force_login(mentor)
    url = workspace.address(project.pk, architecture.pk)
    sent = client.post(url, {"action": "close_section", "section": architecture.pk})
    assert sent.url == url + "#workspace-section"
    assert [(s.pk, s.closed) for s in workspace.sections(project)] == [(testing.pk, False), (architecture.pk, True)]
    assert not workspace.sections(other).get(pk=architecture.pk).closed
    client.force_login(student)
    assert client.get(workspace.address(project.pk)).context["section"] == testing
    page = client.get(url).content.decode()
    assert "Closed" in page and "Reopen section" not in page and "Draw the flow" in page
    save(team, student, architecture, {"notes": "Updated diagram"}, {})
    entry = workspace_todos.finish(student, project, task.pk, {"text": "New version", "section": testing.pk})
    assert entry.section_id == architecture.pk
    assert workspace.sections(project).get(pk=architecture.pk).closed
    client.force_login(mentor)
    assert client.post(url, {"action": "reopen_section", "section": architecture.pk}).status_code == 302
    assert not workspace.sections(project).get(pk=architecture.pk).closed
    assert project.todos.get().entries.get().pk == entry.pk


def test_a_task_requires_a_section_of_the_same_project(client, team, architecture, other):
    project, mentor = team["project"], team["mentor"]
    foreign = project.semester.workspace_sections.create(project=other, title="Another batch")
    proposed = workspace_sections.suggest(team["users"][0], project, "Review")
    for choice in (None, foreign.pk, proposed.pk):
        with pytest.raises(ActionNotAllowed, match="section"):
            workspace_todos.add(mentor, project, "Draw the flow", section_id=choice)
    client.force_login(mentor)
    url = reverse("projects:work", args=[project.pk])
    data = {"action": "add_todo", "text": "Draw the flow"}
    for view in ("home", "tab"):
        assert client.post(url, {**data, "view": view}, HTTP_X_WORK="1").status_code == 400
    assert not project.todos.exists()
    created = client.post(url, {**data, "view": "section", "on": architecture.pk}, HTTP_X_WORK="1")
    assert created.json()["ok"] and project.todos.get().section_id == architecture.pk


def test_project_question_links_still_work_when_there_are_sections(client, team, architecture):
    project = team["project"]
    ask = workspace.write(team["users"][0], project, K.ASK, {"text": "When is the next meeting?"})
    client.force_login(team["mentor"])
    response = client.get(workspace.address(project.pk))
    assert response.context["section"] == architecture
    assert response.context["week"]["earlier"] == [ask]
    assert f'id="entry-{ask.pk}"' in response.content.decode()


def test_two_students_write_in_different_boxes(team, architecture):
    first, second, _ = team["users"]
    assert save(team, first, architecture, {team["why"]: "It runs offline"}) == {team["why"]: 1}
    saved = save(team, second, architecture, {team["how"]: "The queue waits", "notes": "Two parts"})
    assert saved == {team["how"]: 1, "notes": 1}
    shown = [row["text"] for row in boxes(team["project"], architecture)]
    assert shown == ["It runs offline", "The queue waits", "Two parts"]
    assert progress(team, architecture) == (2, 2)
    assert [entry.author for entry in entries(team)] == [first, second]


def test_the_same_box_keeps_both_texts_until_the_batch_chooses(team, architecture):
    first, second, third = team["users"]
    save(team, first, architecture, {"notes": "From the first"})
    assert not save(team, second, architecture, {"notes": "From the second"})  # had the empty box open
    save(team, second, architecture, {"notes": "From the second, longer"})  # goes on typing
    now = box(team, architecture, "notes")
    assert now["text"] == "From the first" and [k.text for k in now["kept"]] == ["From the second, longer"]
    assert len(entries(team)) == 1
    kept = now["kept"][0].pk
    save(team, first, architecture, {"notes": "From the first, longer"}, {"notes": "1"})
    with pytest.raises(ActionNotAllowed, match="has changed"):
        workspace_sections.choose(third, team["project"], kept, "other", now["revision"])
    workspace_sections.choose(third, team["project"], kept, "other", 2)
    now = box(team, architecture, "notes")
    assert (now["text"], now["author"], now["kept"]) == ("From the second, longer", second, [])
    chosen = entries(team)[-1]
    assert chosen.author == second and chosen.changes["texts"][0]["old"] == "From the first, longer"
    with pytest.raises(ActionNotAllowed, match="chosen already"):
        workspace_sections.choose(third, team["project"], kept, "other", 3)


def test_keeping_the_text_in_the_box_changes_nothing(team, architecture):
    first, second, _ = team["users"]
    save(team, first, architecture, {"notes": "From the first"})
    save(team, second, architecture, {"notes": "From the second"})
    save(team, second, architecture, {"notes": ""})  # emptied: nothing left to choose
    assert not box(team, architecture, "notes")["kept"]
    save(team, second, architecture, {"notes": "From the second"})
    kept = box(team, architecture, "notes")["kept"][0]
    workspace_sections.choose(first, team["project"], kept.pk, "current", 1)
    now = box(team, architecture, "notes")
    assert now["text"] == "From the first" and not now["kept"] and len(entries(team)) == 1


def test_rewording_keeps_the_answer_and_an_answered_question_stays(team, architecture, head, semester, other):
    first, *_ = team["users"]
    save(team, first, architecture, {team["why"]: "It runs offline"})
    data = {"section": str(architecture.pk), "revision": str(architecture.revision), "title": "Architecture"}
    data |= {f"question-{team['why']}": "Why did you choose it?", f"question-{team['how']}": "", **rows("What next?")}
    architecture = workspace_sections.configure(head, semester, data)
    assert [(row["title"], row["text"]) for row in boxes(team["project"], architecture)] == [
        ("Why did you choose it?", "It runs offline"),
        ("What next?", ""),
        ("Other notes", ""),
    ]
    data = {**data, "revision": str(architecture.revision), f"question-{team['why']}": "", "question-new-0": ""}
    architecture = workspace_sections.configure(head, semester, data)
    assert box(team, architecture, team["why"])["text"] == "It runs offline"  # this Batch answered it
    assert progress(team, architecture) == (0, 1)
    assert [row["title"] for row in boxes(other, architecture)] == ["What next?", "Other notes"]
    asked_again = {"question-new-0": "why did you  choose it?"}
    workspace_sections.configure(head, semester, {**data, "revision": str(architecture.revision), **asked_again})
    assert box(team, architecture, team["why"])["asked"] and progress(team, architecture) == (1, 2)


def test_a_stale_settings_form_is_refused(head, semester, architecture):
    data = {"section": str(architecture.pk), "revision": "0", "title": "Design"}
    with pytest.raises(ActionNotAllowed, match="Someone changed"):
        workspace_sections.configure(head, semester, data)


def test_extra_questions_are_for_one_batch(team, architecture, semester, other):
    data = {"section": str(architecture.pk), "revision": str(architecture.revision), "title": "Renamed"}
    workspace_sections.configure(team["mentor"], semester, {**data, **rows("How does sync work?")}, team["project"])
    architecture.refresh_from_db()
    assert architecture.title == "Architecture"  # the Head's
    extra = WorkspaceQuestion.objects.get(project=team["project"])
    assert box(team, architecture, str(extra.pk))["title"] == "How does sync work?"
    assert [row["key"] for row in boxes(team["project"], architecture)][-2:] == [str(extra.pk), "notes"]
    assert len(boxes(other, architecture)) == 3


def test_a_removed_section_stays_where_a_batch_wrote(team, architecture, head, semester, other):
    first, *_ = team["users"]
    save(team, first, architecture, {"notes": "Two parts"})
    workspace_sections.remove(head, semester, architecture.pk)
    assert list(workspace.sections(team["project"])) == [architecture]
    assert not workspace.sections(other).exists()
    save(team, first, architecture, {"notes": "Three parts"}, {"notes": "1"})  # still theirs
    back = workspace_sections.configure(head, semester, {"title": "architecture"})
    assert back.pk == architecture.pk and list(workspace.sections(other)) == [architecture]
    with pytest.raises(ActionNotAllowed):
        workspace_sections.remove(team["mentor"], semester, architecture.pk)


def test_text_typed_while_a_section_is_removed_is_not_lost(team, architecture, head, semester):
    workspace_sections.remove(head, semester, architecture.pk)
    save(team, team["users"][0], architecture, {"notes": "Typed meanwhile"})
    assert list(workspace.sections(team["project"])) == [architecture]


def test_saves_close_together_are_one_entry(team, architecture):
    first, second, _ = team["users"]
    save(team, first, architecture, {"notes": "Two"})
    save(team, second, architecture, {team["how"]: "The queue"})
    save(team, first, architecture, {"notes": "Two parts", team["why"]: "Offline"}, {"notes": "1"})
    mine, theirs = entries(team)
    assert mine.author == first and [(row["old"], row["new"]) for row in mine.changes["texts"]] == [
        ("", "Two parts"),
        ("", "Offline"),
    ]
    later(11)
    save(team, first, architecture, {"notes": "Three parts"}, {"notes": "2"})
    assert len(entries(team)) == 3 and entries(team)[-1].changes["texts"][0]["old"] == "Two parts"


def test_what_the_mentor_was_shown_does_not_change(team, architecture):
    first, *_ = team["users"]
    save(team, first, architecture, {"notes": "Two"})
    workspace_page.work(team["mentor"], team["project"])
    save(team, first, architecture, {"notes": "Two parts"}, {"notes": "1"})
    shown, new = entries(team)
    assert shown.changes["texts"][0]["new"] == "Two" and new.changes["texts"][0]["old"] == "Two"
    workspace_page.work(first, team["project"])  # a member looking at the page changes nothing
    save(team, first, architecture, {"notes": "Two parts now"}, {"notes": "2"})
    assert len(entries(team)) == 2


def test_text_put_back_leaves_no_entry(team, architecture):
    first, *_ = team["users"]
    save(team, first, architecture, {"notes": "Oops"})
    save(team, first, architecture, {"notes": ""}, {"notes": "1"})
    assert not entries(team) and box(team, architecture, "notes")["revision"] == 2


def test_files_of_a_section(team, architecture):
    first, second, _ = team["users"]
    uploads = [SimpleUploadedFile(name, b"%PDF-") for name in ("design.pdf", "wrong.pdf")]
    save(team, first, architecture, {}, uploads=uploads)
    design, wrong = workspace_sections.files(team["project"], [architecture])[architecture.pk]
    assert design.original_file_name == "design.pdf"
    save(team, first, architecture, {}, remove=[wrong.pk])  # a slip: it leaves no trace
    assert not FileRecord.objects.filter(pk=wrong.pk).exists()
    assert entries(team)[0].changes["removed"] == []
    save(team, second, architecture, {}, remove=[design.pk])
    assert workspace_sections.files(team["project"], [architecture]) == {architecture.pk: []}
    assert entries(team)[0].files.get() == design  # the record keeps it
    assert entries(team)[1].changes["removed"] == ["design.pdf"]


def test_boxes_and_files_of_others_are_refused(team, architecture, section, head, semester, other):
    first, *_ = team["users"]
    testing = workspace_sections.configure(head, semester, {"title": "Testing", **rows("What failed?")})
    foreign = str(testing.questions.get().pk)
    with pytest.raises(ActionNotAllowed):
        save(team, first, architecture, {foreign: "Not here"})
    with pytest.raises(ActionNotAllowed, match="50,000"):
        save(team, first, architecture, {"notes": "x" * 50001})
    with pytest.raises(ActionNotAllowed):
        save(team, team["mentor"], architecture, {"notes": "The Mentor does not write here"})
    own = workspace_sections.configure(team["mentor"], semester, {"title": "Circuits"}, team["project"])
    with pytest.raises((ActionNotAllowed, Http404)):
        workspace_sections.save(section["students"][3].user, other, own.pk, {"notes": "Hi"}, {})
    assert not WorkspaceAnswer.objects.exists()


def test_a_suggested_section_is_added_with_one_click(team, architecture):
    first, second, _ = team["users"]
    project, mentor = team["project"], team["mentor"]
    made = workspace_sections.suggest(first, project, " User  tests ")
    assert made.title == "User tests" and list(workspace.sections(project)) == [architecture]
    notice = Notification.objects.get(notification_type="workspace.suggest")
    assert notice.user == mentor and notice.message == "User tests"
    for title, words in (("user tests", "suggested already"), ("Architecture", "has this section"), (" ", "Enter")):
        with pytest.raises(ActionNotAllowed, match=words):
            workspace_sections.suggest(first, project, title)
    with pytest.raises(ActionNotAllowed):
        workspace_sections.settle(first, project, made.pk, add=True)
    workspace_sections.settle(mentor, project, made.pk, add=True)
    assert [s.title for s in workspace.sections(project)] == ["Architecture", "User tests"]
    with pytest.raises(ActionNotAllowed, match="no longer waiting"):
        workspace_sections.settle(mentor, project, made.pk, add=True)
    for who in (mentor, first):  # not added, and taken back
        other = workspace_sections.suggest(first, project, "Costs")
        workspace_sections.settle(who, project, other.pk, add=False)
        assert not workspace.suggested([project]).exists()
    waiting = workspace_sections.suggest(first, project, "Costs")
    with pytest.raises(ActionNotAllowed):
        workspace_sections.settle(second, project, waiting.pk, add=False)
    made = workspace_sections.configure(mentor, project.semester, {"title": "costs"}, project)  # typed by hand
    assert made.pk == waiting.pk and not workspace.suggested([project]).exists()


def test_a_batchs_section_does_not_keep_its_name_from_the_head(team, head, semester):
    workspace_sections.configure(team["mentor"], semester, {"title": "Testing"}, team["project"])
    workspace_sections.configure(head, semester, {"title": "Testing"})
    with pytest.raises(ActionNotAllowed, match="already exists"):
        workspace_sections.configure(head, semester, {"title": "testing"})


def test_shared_sections_are_copied_with_their_questions(team, head, semester):
    first = semester.milestones.first()
    data = {"title": "Survey", "milestone": str(first.pk), **rows("Why?", "What else?")}
    survey = workspace_sections.configure(head, semester, data)
    workspace_sections.configure(team["mentor"], semester, {"title": "Circuits"}, team["project"])
    data = {"section": str(survey.pk), "revision": str(survey.revision)}
    workspace_sections.configure(team["mentor"], semester, {**data, **rows("For one Batch")}, team["project"])
    target = semester.academic_year.semesters.exclude(pk=semester.pk).get()
    years.copy_semester_settings(head, semester, target)
    copied = target.workspace_sections.get(title="Survey")
    assert [q.text for q in copied.questions.all()] == ["Why?", "What else?"]
    assert copied.milestone.semester == target and copied.milestone.sequence_no == first.sequence_no
    assert target.workspace_sections.count() == 2
