import re
import time

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains

from apps.batches import changes
from apps.batches import services as batches
from apps.core.permissions import ActionNotAllowed, can
from apps.notifications.models import Notification
from apps.projects import services, workspace, workspace_sections
from apps.projects.models import Project, WorkspaceAnswer, WorkspaceKeptText, WorkspaceSection, WorkspaceUpdate
from apps.years.models import SemesterProject
from conftest import enrollment_ids

WHY, SYNC = "Why this design?", "How does sync work?"


@pytest.fixture
def architecture(head, semester):
    return workspace_sections.configure(head, semester, {"title": "Architecture", "question-new-0": WHY})


def save(section, text="Offline first", **extra):
    """The form of a section as a browser without scripts sends it."""
    return {"action": "SAVE", "section": section.pk, "text-notes": text, "rev-notes": 0, **extra}


def test_shared_and_batch_questions(client, section, batch, head, semester):
    project = batch.project
    milestone = services.milestone_rows(project)[1]
    url = reverse("years:semester", args=[semester.pk, "workspace"])
    client.force_login(head)
    assertContains(client.get(url), "Shared workspace sections")
    data = {"title": "Architecture", "milestone": milestone.definition_id, "question-new-0": WHY, "question-new-1": ""}
    assert client.post(url, data).status_code == 302
    shared = WorkspaceSection.objects.get()
    assertContains(client.get(url), WHY)
    editing = client.get(f"{url}?section={shared.pk}")
    assertContains(editing, f'name="question-{shared.questions.get().pk}"')
    page = workspace.address(project.pk, shared.pk)
    assertContains(client.get(page), f"milestone={milestone.pk}")
    client.force_login(section["kumar"])
    assertContains(client.get(page + "&mode=settings"), "More questions for this Batch")
    asked = {"section": shared.pk, "action": "configure", "question-new-0": SYNC}
    assert client.post(page, asked).status_code == 302
    assert client.post(page, {"action": "configure", "title": "API design"}).status_code == 302
    for text in ("API design", SYNC):
        assertContains(client.get(page), text)
    assert [question.text for question in shared.questions.filter(project=None)] == [WHY]
    with pytest.raises(ActionNotAllowed):
        workspace_sections.configure(section["kumar"], semester, data)
    client.force_login(section["students"][0].user)
    assertContains(client.get(page), WHY)
    client.force_login(head)
    assert client.post(url, {"action": "remove_section", "section": shared.pk}).status_code == 302
    assertNotContains(client.get(url), WHY)


def test_settings_typed_wrong_are_shown_again(client, section, batch, head, semester, architecture):
    url = reverse("years:semester", args=[semester.pk, "workspace"])
    client.force_login(head)
    typed = {"question-new-0": "First?", "question-new-1": "", "question-new-2": "Third?"}
    refused = client.post(url, {"title": "", **typed})
    assertContains(refused, "Enter a section name.")
    html = refused.content.decode()
    html = re.sub(r"<noscript>.*?</noscript>", "", html, flags=re.S)
    assert re.findall(r'<textarea[^>]*name="(question[\w-]+)"[^>]*>(.*?)<', html) == [
        ("question-new-0", "First?"),
        ("question-new-2", "Third?"),
        ("question-new-3", ""),
    ]
    client.force_login(section["kumar"])
    page = services.url(batch.project, "workspace")
    refused = client.post(page, {"action": "configure", "title": "Architecture", "question-new-0": "Mine?"})
    assertContains(refused, "already exists")
    assertContains(refused, ">Mine?<")


def test_a_question_reaches_the_mentor_and_its_answer_closes_it(client, section, batch, architecture, settings):
    project, student, mentor = batch.project, section["students"][0].user, section["kumar"]
    page, work = workspace.address(project.pk, architecture.pk), reverse("projects:work", args=[project.pk])
    client.force_login(student)
    assert client.post(page, save(architecture)).status_code == 302
    assert not Notification.objects.filter(notification_type__startswith="workspace.").exists()
    for text in ("How should we sync?", "Which queue?"):  # several can be open at once
        sent = {"action": "ask", "view": "section", "on": architecture.pk, "section": architecture.pk, "text": text}
        assert client.post(work, sent).url == page
    first, second = project.workspace_updates.filter(kind="ASK").order_by("pk")
    notice = Notification.objects.filter(notification_type="workspace.ask").last()
    assert notice.user == mentor and notice.link == f"{page}#entry-{notice_entry(notice)}"
    client.force_login(mentor)
    for new_look in (True, False):
        settings.APMS_MENTOR_DASHBOARD_V2 = new_look
        assertContains(client.get(reverse("dashboard:home")), "<strong>2 questions</strong> · 1 new")  # the Batch's row
    settings.APMS_MENTOR_DASHBOARD_V2 = True
    assertContains(client.get(reverse("dashboard:home")), "Question: How should we sync?")  # Needs your attention
    assertContains(client.get(page), "How should we sync?")
    assertContains(client.get(reverse("projects:hours", args=[batch.offering_id])), "Which queue?")
    client.post(work, {"action": "reply", "entry": first.pk, "text": "Use a queue"})
    assert Notification.objects.filter(notification_type="workspace.reply").count() == 3
    home = client.get(reverse("dashboard:home"))
    assertNotContains(home, "Question: How should we sync?")
    assertContains(home, "Question: Which queue?")
    assertContains(home, "<strong>1 question</strong> · 1 new")
    client.post(work, {"action": "read", "last": second.pk})
    home = client.get(reverse("dashboard:home"))
    assertContains(home, "<strong>1 question</strong></a>")  # read, but still without an answer


def notice_entry(notice):
    return WorkspaceUpdate.objects.get(kind="ASK", text=notice.message).pk


def test_two_texts_files_and_changes_on_the_page(client, section, batch, architecture, file_root):
    project = batch.project
    milestone = services.milestone_rows(project)[0]
    services.approve_milestone(section["kumar"], milestone)
    page = workspace.address(project.pk, architecture.pk)
    client.force_login(section["students"][0].user)
    files = [SimpleUploadedFile("design.png", b"diagram"), SimpleUploadedFile("notes.txt", b"notes")]
    assert client.post(page, save(architecture, files=files)).status_code == 302
    client.force_login(section["students"][1].user)
    assert client.post(page, save(architecture, "Concurrent draft")).status_code == 302
    both = client.get(page)
    for text in (">Concurrent draft</textarea>", "Offline first", "Use this text", "Keep the text above"):
        assertContains(both, text)
    assertContains(client.get(services.url(project, "workspace")), "Choose a text")
    kept = WorkspaceKeptText.objects.get()
    client.post(page, save(architecture, "Concurrent draft", choose=f"{kept.pk}:other:1"))
    assert WorkspaceAnswer.objects.get().text == "Concurrent draft" and not WorkspaceKeptText.objects.exists()
    notes = project.workspace_updates.last().files.get(original_file_name="notes.txt")
    client.post(page, save(architecture, "Concurrent draft", **{"rev-notes": 2, "remove": notes.pk}))
    client.force_login(section["kumar"])
    shown = client.get(page)
    for text in ("Concurrent draft", "design.png", "Changes"):
        assertContains(shown, text)
    assertNotContains(shown, "notes.txt")
    assertNotContains(shown, "Use this text")
    changed = client.get(f"{page}&version={project.workspace_updates.first().pk}")
    for text in ('class="pd-del"', 'class="pd-ins"', "File removed: notes.txt"):
        assertContains(changed, text)
    milestone.refresh_from_db()
    assert milestone.is_approved


def test_boxes_that_were_not_touched_are_left_alone(client, section, batch, architecture):
    """A page without scripts posts every box; another student may have saved one of them meanwhile."""
    project, page = batch.project, workspace.address(batch.project.pk, architecture.pk)
    first, second = (student.user for student in section["students"][:2])
    client.force_login(first)
    opened = client.get(page).context["content"]["boxes"]
    why = architecture.questions.get()
    workspace_sections.save(second, project, architecture.pk, {str(why.pk): "It runs offline"}, {})
    stamps = {f"sum-{box['key']}": box["sum"] for box in opened} | {f"text-{why.pk}": "", f"rev-{why.pk}": 0}
    client.post(page, save(architecture, "Two parts", **stamps))
    assert {answer.text for answer in WorkspaceAnswer.objects.all()} == {"It runs offline", "Two parts"}
    assert not WorkspaceKeptText.objects.exists()


def test_a_box_saves_by_itself(client, section, batch, architecture, file_root):
    project = batch.project
    first, second = (student.user for student in section["students"][:2])
    url = reverse("projects:work_section", args=[project.pk, architecture.pk])
    why = str(architecture.questions.get().pk)
    client.force_login(first)
    body = client.post(url, {f"text-{why}": "Offline first", f"rev-{why}": "0"}).json()
    assert body["ok"] and body["saved"] == {why: 1} and body["answered"] == "1 of 1 answered"
    assert body["boxes"][why]["by"].startswith("User 22CS001, ") and body["boxes"]["notes"]["text"] == ""
    client.force_login(second)
    body = client.post(url, {f"text-{why}": "Works offline", f"rev-{why}": "0"}).json()
    waiting = body["boxes"][why]
    assert body["saved"] == {} and (waiting["text"], waiting["revision"]) == ("Works offline", 0)
    assert waiting["by"].startswith("Second text, ") and "Offline first" in waiting["beside"]
    choice = f"{WorkspaceKeptText.objects.get().pk}:current:1"  # the other's
    body = client.post(url, {"choose": choice}).json()
    assert (body["boxes"][why]["text"], body["boxes"][why]["beside"]) == ("Offline first", "")
    refused = client.post(url, {"choose": choice})
    assert refused.status_code == 400 and "chosen already" in refused.json()["error"]
    body = client.post(url, {"files": SimpleUploadedFile("design.pdf", b"%PDF-")}).json()
    assert "design.pdf" in body["files"] and 'name="remove"' in body["files"]
    assert client.get(url).json()["boxes"] == body["boxes"]
    client.force_login(section["kumar"])
    assert client.get(url).status_code == client.post(url, {"text-notes": "Hi"}).status_code == 400
    client.force_login(section["students"][3].user)
    assert client.get(url).status_code == 403


def test_the_mentor_comments_on_a_section(client, section, batch, architecture):
    project, page = batch.project, workspace.address(batch.project.pk, architecture.pk)
    work = reverse("projects:work", args=[project.pk])
    client.force_login(section["kumar"])
    assertNotContains(client.get(page), "Comment")  # nothing written yet
    workspace_sections.save(section["students"][0].user, project, architecture.pk, {"notes": "Offline first"}, {})
    assertContains(client.get(page), "Comment")
    entry = project.workspace_updates.get()
    client.post(work, {"action": "reply", "view": "section", "on": architecture.pk, "entry": entry.pk, "text": "Good"})
    assertContains(client.get(page), "Good")
    client.force_login(section["students"][0].user)
    assertContains(client.get(page), "Good")
    assertContains(client.get(reverse("dashboard:home")), "Good")


def test_suggesting_a_section_on_the_page(client, section, batch, architecture):
    project, page = batch.project, services.url(batch.project, "workspace")
    client.force_login(section["students"][0].user)
    assert client.post(page, {"action": "suggest", "title": "User trials"}).status_code == 302
    assertContains(client.get(page), "Take back")
    client.force_login(section["students"][1].user)
    assertNotContains(client.get(page), "Take back")
    assertContains(client.post(page, {"action": "suggest", "title": "user trials"}), "suggested already")
    client.force_login(section["kumar"])
    assertContains(client.get(page), "Suggested by User 22CS001")
    waiting = project.workspace_sections.get()
    client.post(page, {"action": "settle", "section": waiting.pk, "add": "1"})
    assertContains(client.get(page), f"section={waiting.pk}#workspace-section")
    own = workspace.address(project.pk, waiting.pk)
    assertContains(client.get(own + "&mode=settings"), "Remove section")
    assert client.post(own, {"action": "remove_section", "section": waiting.pk}).url == page
    assertNotContains(client.get(page), "User trials")


def test_file_access_follows_membership(client, section, batch, architecture, file_root):
    project = batch.project
    mentor = section["kumar"]
    offering = section["offering"]
    ids = enrollment_ids(offering, "22CS004", "22CS005")
    other = batches.create_batch(mentor, offering, 2, ids, ids[0])
    student = section["students"][1]
    client.force_login(student.user)
    url = workspace.address(project.pk, architecture.pk)
    assert client.post(url, save(architecture, files=SimpleUploadedFile("notes.txt", b"notes"))).status_code == 302
    file = project.workspace_updates.get().files.get()
    assert can(student.user, "file.download", file)
    assert can(mentor, "file.download", file)
    assert not can(section["menon"], "file.download", file)
    assert not can(section["menon"], "workspace.view", project)
    changes.transfer_student(mentor, batch, other, offering.enrollments.get(student=student).pk, None)
    assert not can(student.user, "file.download", file)
    assert not can(student.user, "workspace.view", project)
    assertNotContains(client.get(workspace.address(other.project.pk, architecture.pk)), "Offline first")
    assert not other.project.workspace_updates.exists()


def test_batch_isolation_and_role_boundaries(client, review_world, head):
    w = review_world
    a, b = w["b1"].project, w["b2"].project
    local = workspace_sections.configure(w["kumar"], a.semester, {"title": "Circuits"}, a)
    assert not can(w["menon"], "workspace.view", a)
    assert not can(head, "workspace.guide", a)
    assert not can(head, "workspace.write", a)
    assert not can(w["kumar"], "workspace.write", a)
    assert not can(w["students"][0].user, "workspace.guide", a)
    client.force_login(w["students"][3].user)
    assertNotContains(client.get(services.url(b, "workspace")), "Circuits")
    assert client.post(services.url(b, "workspace"), save(local)).status_code == 404
    assert not WorkspaceUpdate.objects.exists()


@pytest.mark.parametrize("closed", ["project", "semester"])
def test_closure_locks_writes(client, closed, section, batch, architecture):
    project = batch.project
    page = workspace.address(project.pk, architecture.pk)
    if closed == "project":
        Project.objects.filter(pk=project.pk).update(status="COMPLETED")
    else:
        SemesterProject.objects.filter(pk=project.semester.pk).update(status="COMPLETED")
    client.force_login(section["kumar"])
    assertNotContains(client.get(page), "Add questions")
    client.post(page, {"action": "configure", "title": "Extra"})
    assert not project.workspace_sections.exists()
    client.force_login(section["students"][0].user)
    client.post(page, save(architecture))
    assert not project.workspace_updates.exists()


def test_a_milestone_links_to_its_sections(client, section, batch, head, semester):
    milestone = services.milestone_rows(batch.project)[0]
    data = {"title": "Survey", "milestone": str(milestone.definition_id)}
    survey = workspace_sections.configure(head, semester, data)
    client.force_login(section["kumar"])
    page = client.get(services.url(batch.project, "milestones") + f"&milestone={milestone.pk}")
    assertContains(page, f"section={survey.pk}#workspace-section")


def test_a_long_rewritten_text_is_compared_quickly():
    old = " ".join(f"word{n % 900}" for n in range(6000))
    new = " ".join(f"other{n % 900}" for n in range(6000))
    started = time.perf_counter()
    marked = workspace.changes(old, new + "\n<b>x</b>")
    assert time.perf_counter() - started < 2
    assert "&lt;b&gt;" in marked and "<b>" not in marked
