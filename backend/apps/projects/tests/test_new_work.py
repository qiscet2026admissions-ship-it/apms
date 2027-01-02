"""New work for a mentor's batches and links to their Workspace sections."""

import re

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains

from apps.batches import services as batches
from apps.core import roles
from apps.projects import services, workspace, workspace_sections, workspace_todos
from apps.projects.models import ProgressLog, Project, WorkspaceUpdate
from conftest import enrollment_ids

K = WorkspaceUpdate.Kind
NEW = "projects:new_work"


@pytest.fixture
def team(section, batch, file_root):
    """Batches 1 and 2 of one Mentor."""
    rolls = enrollment_ids(section["offering"], "22CS004", "22CS005", "22CS006")
    other = batches.create_batch(section["kumar"], section["offering"], 2, rolls, rolls[0])
    users = [student.user for student in section["students"]]
    return {"mentor": section["kumar"], "a": batch.project, "b": other.project, "in_a": users[:3], "in_b": users[3:]}


def write(user, project, text, kind=K.NOTE, uploads=(), **data):
    return workspace.write(user, project, kind, {"text": text, **data}, uploads)


def weeks(client):
    context = client.get(reverse(NEW)).context
    return [week for _, found in context["sections"] for week in found], [project.pk for project in context["quiet"]]


def act(client, project, action, **data):
    """One action as workspace.js sends it from the page; returns the Batch's block as it then stands."""
    sent = {"action": action, "view": "new", **data}
    response = client.post(reverse("projects:work", args=[project.pk]), sent, headers={"X-Work": "1"})
    assert response.status_code == 200, response.json()
    return response.json()["html"]


def hour(project):
    log = ProgressLog.objects.create(
        project=project, mentor=project.batch.mentor_assignment.faculty, work_completed="x", pending_work="y"
    )
    project.workspace_updates.update(hour=log)
    return log


def test_questions_come_first_and_batches_without_work_last(client, team):
    client.force_login(team["mentor"])
    assert weeks(client) == ([], [team["a"].pk, team["b"].pk])
    assertContains(client.get(reverse(NEW)), "No new work.")
    write(team["in_a"][0], team["a"], "Login page works")
    assert [week["project"] for week in weeks(client)[0]] == [team["a"]] and weeks(client)[1] == [team["b"].pk]
    asked = write(team["in_b"][0], team["b"], "Which host?", K.ASK)
    found, quiet = weeks(client)
    assert [week["project"] for week in found] == [team["b"], team["a"]] and quiet == []
    assert [entry.pk for entry in found[0]["asked"]] == [asked.pk] and not found[0]["students"]
    page = client.get(reverse(NEW))
    assertContains(page, "<title>New work")
    assertContains(page, str(team["a"].batch.offering), count=1)  # one block for the Section


def test_each_students_work_stands_together_and_changes_are_marked(client, team, semester):
    a, mentor, (first, second, _) = team["a"], team["mentor"], team["in_a"]
    section = workspace_sections.configure(mentor, semester, {"title": "Architecture"}, a)
    workspace_sections.save(first, a, section.pk, {"notes": "The phone sends data"}, {})
    hour(a)
    write(second, a, "Parser tested")
    workspace_sections.save(first, a, section.pk, {"notes": "The phone sends photos"}, {"notes": "1"})
    write(second, a, "Report started")
    client.force_login(mentor)
    (week,), _ = weeks(client)
    assert [[entry.author for entry in entries] for entries in week["students"]] == [[second, second], [first]]
    html = client.get(reverse(NEW)).content.decode()
    assert len(re.findall(f"<h4>{second.full_name}</h4>", html)) == 1
    assert "pd-ins" in html and "pd-del" in html


def test_what_was_written_and_taken_back_is_shown_step_by_step(client, team, semester):
    a, mentor, (first, *_) = team["a"], team["mentor"], team["in_a"]
    section = workspace_sections.configure(mentor, semester, {"title": "Architecture"}, a)
    client.force_login(mentor)
    for n, text in enumerate(("The phone sends data", "")):
        workspace_sections.save(first, a, section.pk, {"notes": text}, {"notes": str(n)})
        weeks(client)  # the page showed it: what follows is a new entry
    page = client.get(reverse(NEW))
    assertContains(page, "The phone sends data", count=2)
    assertContains(page, "pd-del", count=1)
    assert "is-read" in act(client, a, "read", last=a.workspace_updates.latest("pk").pk)


def test_reply_read_and_decide_without_leaving_the_page(client, team):
    a, (first, second, _) = team["a"], team["in_a"]
    asked, done = write(first, a, "Which host?", K.ASK), write(second, a, "Parser tested")
    waiting = workspace_sections.suggest(first, a, "User trials")
    client.force_login(team["mentor"])
    html = act(client, a, "reply", entry=asked.pk, text="The college server")
    assert "The college server" in html and "Parser tested" in html and "User trials" in html
    assert 'value="read"' in html and "is-read" not in html
    html = act(client, a, "read", last=done.pk)
    assert "Which host?" not in html and "Parser tested" not in html and "User trials" in html
    assert 'value="read"' not in html and "is-read" not in html
    html = act(client, a, "settle", section=waiting.pk, add="1")
    assert "is-read" in html and "User trials" not in html
    assert weeks(client) == ([], [team["b"].pk])  # read, and not without work: it waits for the next Project Hour
    hour(a)
    assert weeks(client) == ([], [a.pk, team["b"].pk])
    assert client.get(reverse(NEW)).context["quiet"][0].last_hour


def test_an_open_question_stays_after_read(client, team):
    a, first = team["a"], team["in_a"][0]
    asked = write(first, a, "Which host?", K.ASK)
    client.force_login(team["mentor"])
    html = act(client, a, "read", last=asked.pk)
    assert "Which host?" in html and 'value="read"' not in html
    hour(a)  # a Project Hour that left it open
    (week,), _ = weeks(client)
    assert week["asked"] == [asked] and not week["unread"]


def test_what_came_while_the_page_was_open_stays_new(client, team):
    a, (first, *_) = team["a"], team["in_a"]
    write(first, a, "One")
    client.force_login(team["mentor"])
    last = weeks(client)[0][0]["newest"]
    write(first, a, "Two")
    html = act(client, a, "read", last=last)
    assert "Two" in html and "One" not in html and 'value="read"' in html


def test_a_finished_to_do_can_be_reopened_here(client, team):
    a, mentor, (first, *_) = team["a"], team["mentor"], team["in_a"]
    section = a.semester.workspace_sections.create(title="Testing")
    todo = workspace_todos.add(mentor, a, "Compare two databases", section_id=section.pk)
    workspace_todos.finish(first, a, todo.pk, {"text": "PostgreSQL"})
    client.force_login(mentor)
    entry = a.workspace_updates.get(kind=K.DONE)
    workspace_todos.review(mentor, a, {"todo": todo.pk, "decision": "finish", f"version-{todo.pk}": str(entry.pk)})
    assert "Reopened" in act(client, a, "reopen", todo=todo.pk, entry=entry.pk)
    todo.refresh_from_db()
    assert todo.finished_at is None


def test_it_also_works_without_scripts(client, team):
    a, first = team["a"], team["in_a"][0]
    asked, url = write(first, a, "Which host?", K.ASK), reverse("projects:work", args=[team["a"].pk])
    client.force_login(team["mentor"])
    refused = client.post(url, {"action": "reply", "view": "new", "entry": asked.pk, "text": " "})
    assertContains(refused, "Write your reply first.")
    assertContains(refused, "Which host?")
    sent = client.post(url, {"action": "reply", "view": "new", "entry": asked.pk, "text": "Ours"})
    assert sent.url == f"{reverse(NEW)}#batch-{a.pk}"


def test_only_the_mentor_of_a_batch_sees_it_here(client, section, team, head):
    write(team["in_a"][0], team["a"], "Login page works")
    for user in (team["in_a"][0], head):
        client.force_login(user)
        assert client.get(reverse(NEW)).status_code == 404
    client.force_login(section["menon"])  # a Mentor of the same Section without Batches
    assert weeks(client) == ([], [])
    assertNotContains(client.get(reverse(NEW)), "Login page works")
    data = {"action": "read", "view": "new", "last": "99"}
    work = reverse("projects:work", args=[team["a"].pk])
    assert client.post(work, data, headers={"X-Work": "1"}).status_code in (400, 403)
    client.force_login(team["in_a"][0])
    card = client.get(f"{work}?view=new", headers={"X-Work": "1"}).json()["html"]
    assert 'value="read"' not in card and not team["a"].workspace_reads.exists()


@pytest.mark.parametrize("status", sorted(Project.CLOSED_STATUSES))
def test_a_closed_project_is_not_listed(client, team, status):
    write(team["in_a"][0], team["a"], "Login page works")
    Project.objects.filter(pk=team["a"].pk).update(status=status)
    client.force_login(team["mentor"])
    assert weeks(client) == ([], [team["b"].pk])


def test_thirty_batches_need_as_many_queries_as_two(client, section, team, make_student, semester):
    mentor, offering = team["mentor"], section["offering"]
    layout = workspace_sections.configure(mentor, semester, {"title": "Architecture"}, team["a"])

    task_section = semester.workspace_sections.create(title="Testing")

    def work_in(project, user):
        write(user, project, "Parser tested", uploads=[SimpleUploadedFile("run.png", b"\x89PNG")])
        write(user, project, "Which host?", K.ASK)
        workspace_sections.suggest(user, project, "User trials")
        todo = workspace_todos.add(
            mentor, project, "Submit the certificate", each_student=True, section_id=task_section.pk
        )
        workspace_todos.finish(user, project, todo.pk, {"text": "Done"})

    def queries():
        with CaptureQueriesContext(
            connection,
        ) as seen:
            assert client.get(reverse(NEW)).status_code == 200
        return len(seen)

    workspace_sections.save(team["in_a"][0], team["a"], layout.pk, {"notes": "Two parts"}, {})
    for project, users in ((team["a"], team["in_a"]), (team["b"], team["in_b"])):
        work_in(project, users[0])
    client.force_login(mentor)
    queries()
    two = queries()
    rolls = [f"22CS{n}" for n in range(100, 184)]
    users = [make_student(roll).user for roll in rolls]
    batches.sync_enrollments(offering)
    for n in range(28):
        ids = enrollment_ids(offering, *rolls[n * 3 : n * 3 + 3])
        work_in(batches.create_batch(mentor, offering, n + 3, ids, ids[0]).project, users[n * 3])
    queries()
    assert queries() == two and two < 40
    assert len(weeks(client)[0]) == 30


def test_the_dashboard_and_the_menu_lead_to_it(client, team):
    client.force_login(team["mentor"])
    assertNotContains(client.get(reverse("dashboard:home")), "· 1 Batch<")
    write(team["in_a"][0], team["a"], "Login page works")
    page = client.get(reverse("dashboard:home"))
    assertContains(page, f'href="{reverse(NEW)}">New work<span class="fw-normal ms-1">· 1 Batch<')
    write(team["in_b"][0], team["b"], "Which host?", K.ASK)
    assertContains(client.get(reverse("dashboard:home")), "· 2 Batches<")
    assert page.content.decode().count(f'href="{reverse(NEW)}"') == 2  # the button and the menu


# ------------------------------------------------------------------ by student


def test_the_workspace_opens_a_section_for_the_mentor(client, team, semester):
    project, mentor, (student, *_) = team["a"], team["mentor"], team["in_a"]
    section = workspace_sections.configure(mentor, semester, {"title": "Architecture"}, project)
    task = workspace_todos.add(mentor, project, "Compare two databases", section_id=section.pk)
    workspace_todos.finish(student, project, task.pk, {"text": "PostgreSQL"})
    workspace_sections.save(student, project, section.pk, {"notes": "Two parts"}, {})
    client.force_login(mentor)
    page = services.url(project, "workspace")
    for url in (page, f"{page}&mode=students", f"{page}&section={section.pk}"):
        shown = client.get(url)
        assertContains(shown, "PostgreSQL")
        assertContains(shown, "Two parts")
        assertNotContains(shown, "By student")
        assertNotContains(shown, "This week")


def test_the_batch_itself_has_no_by_student_page(client, team):
    page = services.url(team["a"], "workspace")
    client.force_login(team["in_a"][0])
    assertNotContains(client.get(f"{page}&mode=students"), "By student")


def test_the_evaluation_sheet_leads_to_it_once_there_is_work(client, review_world):
    w = review_world
    project, link = w["b1"].project, "tab=workspace#workspace-section"
    sheet = reverse("evaluations:form", args=[w["r1"].pk, w["b1"].pk, "mentor"])
    client.force_login(w["kumar"])
    assertNotContains(client.get(sheet), link)
    write(w["students"][0].user, project, "Login page works")
    assertContains(client.get(sheet), link)
    client.force_login(w["shah"].user)
    session = client.session
    session["current_role"] = roles.REVIEWER
    session.save()
    reviewer = client.get(reverse("evaluations:form", args=[w["r1"].pk, w["b1"].pk, "reviewer"]))
    assert reviewer.status_code == 200
    assertNotContains(reviewer, link)
