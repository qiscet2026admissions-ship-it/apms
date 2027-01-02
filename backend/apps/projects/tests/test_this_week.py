"""Workspace updates on the dashboard and tasks inside individual sections."""

import re

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains

from apps.projects import services, workspace, workspace_sections, workspace_todos
from apps.projects.models import ProgressLog, WorkspaceUpdate

K = WorkspaceUpdate.Kind
HOME = "dashboard:home"
IN_PLACE = {"HTTP_X_WORK": "1"}


@pytest.fixture
def team(section, batch, file_root):
    return {
        "project": batch.project,
        "mentor": section["kumar"],
        "users": [student.user for student in section["students"][:3]],
        "outsider": section["students"][3].user,
        "url": reverse("projects:work", args=[batch.project.pk]),
        "tab": services.url(batch.project, "workspace"),
    }


def picture():
    return SimpleUploadedFile("screen.png", b"\x89PNG", content_type="image/png")


def hour(team, **extra):
    data = {"work_completed": "Prototype", "pending_work": "Testing", "next_action": "Run trials", **extra}
    return services.add_progress(team["mentor"], team["project"], data)


def test_a_student_adds_work_from_the_home_page(client, team):
    project, (first, *_) = team["project"], team["users"]
    client.force_login(first)
    page = client.get(reverse(HOME)).content.decode()
    assert "This week" not in page and team["url"] in page and page.index("Workspace") < page.index("Open Project")
    key = re.search(r'name="key" value="(\w+)"', page).group(1)
    data = {"action": "note", "view": "home", "key": key, "text": "Login works: https://example.org/login"}
    answer = client.post(team["url"], {**data, "files": picture()}, **IN_PLACE).json()
    assert answer["ok"] and "Login works" in answer["html"] and 'href="https://example.org/login"' in answer["html"]
    file = project.workspace_updates.get().files.get()
    assert f'src="{reverse("files:view", args=[file.pk])}"' in answer["html"]  # the picture itself
    assert client.post(team["url"], {**data, "files": picture()}, **IN_PLACE).json()["ok"]  # sent again: nothing new
    assert project.workspace_updates.count() == 1
    back = client.post(team["url"], {**data, "key": "second", "text": "Without scripts"})
    assert back.status_code == 302 and back.url == reverse(HOME)
    back = client.post(team["url"], {**data, "key": "third", "view": "tab", "action": "ask"})
    assert back.url == team["tab"]
    assertContains(client.get(team["tab"]), "Without scripts")


def test_another_text_from_the_same_copy_of_a_page_arrives(client, team):
    team["tasks"] = team["project"].semester.workspace_sections.create(title="Testing").pk
    """After the browser's Back a page has the key it was loaded with, and all boxes of a page have the same one."""
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    tests, flow = (
        workspace_todos.add(mentor, project, text, section_id=team["tasks"]).pk
        for text in ("Write three tests", "Draw the flow")
    )
    client.force_login(first)
    sent = [
        {"action": "note", "text": "Login works"},
        {"action": "note", "text": "Logout works"},
        {"action": "ask", "text": "Logout works"},
        {"action": "finish", "todo": tests, "text": "Done"},
        {"action": "finish", "todo": flow, "text": "Done"},
    ]
    for data in sent * 2:  # each form sent twice makes one entry
        assert client.post(team["url"], {**data, "view": "home", "key": "same"}, **IN_PLACE).json()["ok"]
    stored = list(project.workspace_updates.order_by("pk"))
    assert [(entry.kind, entry.todo_id, entry.text) for entry in stored] == [
        (K.NOTE, None, "Login works"),
        (K.NOTE, None, "Logout works"),
        (K.ASK, None, "Logout works"),
        (K.DONE, tests, "Done"),
        (K.DONE, flow, "Done"),
    ]
    client.force_login(mentor)
    for text in ("Good", "Add a test", "Good"):
        data = {"action": "reply", "view": "tab", "key": "same", "entry": stored[0].pk, "text": text}
        assert client.post(team["url"], data, **IN_PLACE).json()["ok"]
    assert [reply.text for reply in stored[0].replies.order_by("pk")] == ["Good", "Add a test"]


def test_ticks_and_names_show(client, team):
    team["tasks"] = team["project"].semester.workspace_sections.create(title="Testing").pk
    project, mentor, (first, second, third) = team["project"], team["mentor"], team["users"]
    shared = workspace_todos.add(mentor, project, "Write three tests", section_id=team["tasks"])
    each = workspace_todos.add(mentor, project, "Submit the certificate", each_student=True, section_id=team["tasks"])
    client.force_login(first)

    def submit(todo):
        data = {"action": "finish", "view": "section", "on": team["tasks"], "todo": todo.pk, "text": "Submitted"}
        return client.post(team["url"], data, **IN_PLACE).json()["html"]

    html = submit(each)
    assert "1 of 3" in html and second.full_name in html and third.full_name in html
    client.force_login(second)
    html = submit(shared)
    assert "Waiting for mentor" in html
    assert 'value="undo"' in html
    entry = project.workspace_updates.get(todo=shared)
    client.force_login(first)
    page = client.get(team["tab"])
    assert [(t.pk, t.is_open, t.ticked) for t in page.context["week"]["todos"]] == [
        (each.pk, True, True),  # their own part is in
        (shared.pk, True, True),
    ]
    refused = client.post(team["url"], {"action": "undo", "view": "home", "entry": entry.pk}, **IN_PLACE)
    assert refused.status_code == 400 and "only your own tick" in refused.json()["error"]
    client.post(team["url"], {"action": "add_todo", "view": "section", "on": team["tasks"], "text": "Order the sensor"})
    own = project.todos.get(text="Order the sensor")
    assertContains(client.get(team["tab"]), 'value="remove_todo"', count=1)  # not on the Mentor's
    client.post(team["url"], {"action": "remove_todo", "view": "home", "todo": own.pk})
    assertNotContains(client.get(team["tab"]), "Order the sensor")


def test_the_student_can_fix_the_returned_task_first(client, team):
    team["tasks"] = team["project"].semester.workspace_sections.create(title="Testing").pk
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    personal = workspace_todos.add(first, project, "Book the lab", section_id=team["tasks"])
    assigned = workspace_todos.add(mentor, project, "Measure the voltage", section_id=team["tasks"])
    revise = workspace_todos.add(mentor, project, "Draw the circuit", section_id=team["tasks"])
    entry = workspace_todos.finish(first, project, revise.pk, {"text": "Drawing attached"})
    workspace_todos.review(
        mentor,
        project,
        {
            "todo": revise.pk,
            "decision": "return",
            f"version-{revise.pk}": str(entry.pk),
            f"feedback-{revise.pk}": "Label the power supply",
        },
    )
    client.force_login(first)
    assertNotContains(client.get(reverse(HOME)), "Draw the circuit")
    for url in (team["tab"], workspace.address(project.pk, team["tasks"])):
        page = client.get(url)
        assert [t.pk for t in page.context["week"]["todos"]] == [revise.pk, assigned.pk, personal.pk]
        html = page.content.decode()
        assert html.index("Label the power supply") < html.index("Send to mentor") < html.index("Measure the voltage")
    data = {"action": "finish", "todo": revise.pk, "text": "Corrected diagram", "view": "section", "on": team["tasks"]}
    html = client.post(team["url"], data, **IN_PLACE).json()["html"]
    assert "Waiting for mentor" in html
    assert html.index("Measure the voltage") < html.index("Send to mentor") < html.index("Book the lab")
    assert project.todos.count() == 3


def test_a_rejected_task_submission_keeps_the_text_under_that_task(client, team):
    team["tasks"] = team["project"].semester.workspace_sections.create(title="Testing").pk
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    workspace_todos.add(mentor, project, "Measure current", section_id=team["tasks"])
    task = workspace_todos.add(mentor, project, "Measure voltage", section_id=team["tasks"])
    client.force_login(first)
    data = {
        "action": "finish",
        "todo": task.pk,
        "text": "12 volts",
        "source": "note:999999",
        "view": "section",
        "on": team["tasks"],
    }
    html = client.post(team["url"], data).content.decode()
    assert "Choose an available Workspace note" in html
    assert f'data-keep="todo-{task.pk}" open' in html
    assert html.count("12 volts") == 1
    assert html.index(f'data-work-box="{task.pk}"') < html.index("12 volts") < html.index('data-work-box="new"')
    assert not project.workspace_updates.exists()


def test_old_advice_shows_until_the_mentors_first_to_do(client, team):
    team["tasks"] = team["project"].semester.workspace_sections.create(title="Testing").pk
    project, (first, *_) = team["project"], team["users"]
    hour(team)
    client.force_login(first)
    workspace_todos.add(first, project, "Our own", section_id=team["tasks"])
    assertContains(client.get(reverse(HOME)), "Run trials")
    workspace_todos.add(team["mentor"], project, "Write three tests", section_id=team["tasks"])
    page = client.get(reverse(HOME))
    assertNotContains(page, "Write three tests")
    assertContains(page, "Testing · 2 open tasks")
    assertContains(client.get(team["tab"]), "Write three tests")
    assertNotContains(page, "Run trials")


def test_read_by_shows_under_the_latest_read_work(client, team):
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    one = workspace.write(first, project, K.NOTE, {"text": "One"})
    client.force_login(first)
    assertNotContains(client.get(reverse(HOME)), "Read by")
    workspace.mark_read(mentor, project, one.pk)
    workspace.write(first, project, K.NOTE, {"text": "Two"})
    page = client.get(reverse(HOME)).content.decode()
    assert page.count("Read by User EMP1088") == 1
    assert page.index("Two") < page.index("One") < page.index("Read by User EMP1088")


def test_a_refused_file_keeps_the_text(client, team, semester):
    first = team["users"][0]
    type(semester).objects.filter(pk=semester.pk).update(deliverable_max_bytes=3)
    client.force_login(first)
    data = {"action": "note", "view": "home", "text": "Typed with care", "files": picture()}
    answer = client.post(team["url"], data, **IN_PLACE)
    assert answer.status_code == 400 and "or smaller" in answer.json()["error"]
    page = client.post(team["url"], {**data, "files": picture()})  # without scripts the page comes back with the text
    assertContains(page, "or smaller")
    assertContains(page, "Typed with care")
    assert not team["project"].workspace_updates.exists()


def test_only_the_batch_and_its_mentor_write(client, team, head, section):
    team["tasks"] = team["project"].semester.workspace_sections.create(title="Testing").pk
    project, (first, *_) = team["project"], team["users"]
    todo = workspace_todos.add(team["mentor"], project, "Write three tests", section_id=team["tasks"])
    question = workspace.write(first, project, K.ASK, {"text": "Which database?", "section": team["tasks"]})
    for stranger in (team["outsider"], section["menon"]):
        client.force_login(stranger)
        assert client.post(team["url"], {"action": "note", "text": "x"}, **IN_PLACE).status_code == 403
        assert client.get(team["url"]).status_code == 403
    client.force_login(head)
    page = client.get(team["tab"])
    assertContains(page, "Which database?")
    assertNotContains(page, 'name="action"')
    assert client.post(team["url"], {"action": "finish", "todo": todo.pk}, **IN_PLACE).status_code == 400
    client.force_login(team["mentor"])
    page = client.get(team["tab"])
    assertContains(page, "Which database?")
    assertNotContains(page, 'value="note"')
    for data in (
        {"action": "reply", "entry": question.pk, "text": "PostgreSQL"},
        {"action": "read", "last": question.pk},
    ):
        assert client.post(team["url"], {**data, "view": "tab"}, **IN_PLACE).json()["ok"]
    client.force_login(first)
    page = client.get(reverse(HOME))
    assertContains(page, "PostgreSQL")
    assertContains(page, "Read by User EMP1088")


def test_the_page_after_a_project_hour_keeps_the_latest_work(client, team):
    project, (first, *_) = team["project"], team["users"]
    note = workspace.write(first, project, K.NOTE, {"text": "Before the hour"})
    question = workspace.write(first, project, K.ASK, {"text": "Still open?"})
    log = ProgressLog.objects.create(
        project=project, mentor=project.batch.mentor_assignment.faculty, work_completed="x", pending_work="y"
    )
    project.workspace_updates.update(hour=log)
    client.force_login(first)
    week = client.get(team["tab"]).context["week"]
    assert week["entries"] == [question] and week["earlier"] == [note]  # an open question stays in sight
    workspace.reply(team["mentor"], project, question.pk, "No")
    assert client.get(team["tab"]).context["week"]["entries"] == [question]  # answered since


def test_the_home_card_costs_the_same_with_more_work(client, team, django_assert_max_num_queries):
    team["tasks"] = team["project"].semester.workspace_sections.create(title="Testing").pk
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    project, mentor, users = team["project"], team["mentor"], team["users"]

    def cost():
        with CaptureQueriesContext(connection) as caught:
            assert client.get(reverse(HOME)).status_code == 200
        return len(caught)

    client.force_login(users[0])
    for n in range(2):
        todo = workspace_todos.add(mentor, project, f"To-do {n}", each_student=True, section_id=team["tasks"])
        workspace_todos.finish(users[0], project, todo.pk, {"text": "x"}, [picture()])
        workspace.write(users[1], project, K.ASK, {"text": f"First question {n}"})
    client.get(reverse(HOME))
    few = cost()
    for n in range(6):
        todo = workspace_todos.add(mentor, project, f"More {n}", each_student=bool(n % 2), section_id=team["tasks"])
        workspace_todos.finish(users[n % 3], project, todo.pk, {"text": "x"}, [picture()])
        workspace.write(users[1], project, K.ASK, {"text": f"Question {n}"})
    assert cost() == few


def test_home_shows_the_latest_three_and_a_fresh_answer_first(client, team):
    project, (first, *_) = team["project"], team["users"]
    client.force_login(first)
    asked = workspace.write(first, project, K.ASK, {"text": "Which queue?"})
    for text in ("One", "Two", "Three"):
        workspace.write(first, project, K.NOTE, {"text": text})
    shown = client.get(reverse(HOME)).context["week"]["entries"]
    assert [entry.text for entry in shown] == ["Three", "Two", "One"]
    workspace.reply(team["mentor"], project, asked.pk, "The local one")
    week = client.get(reverse(HOME)).context["week"]
    assert [entry.text for entry in week["entries"]] == ["Which queue?", "Three", "Two"]
    workspace.mark_read(team["mentor"], project, workspace.show(team["mentor"], [project])[project.pk])
    shown = client.get(reverse(HOME)).context["week"]["entries"]
    assert [bool(getattr(entry, "read", None)) for entry in shown] == [False, True, False]  # under the newest one read


def test_a_first_text_is_plain_and_a_later_one_marks_its_changes(client, team, semester, head):
    project, (first, *_) = team["project"], team["users"]
    section = workspace_sections.configure(head, semester, {"title": "Architecture"})
    workspace_sections.save(first, project, section.pk, {"notes": "Two parts\nhttps://example.org/plan"}, {})
    client.force_login(first)
    page = client.get(services.url(project, "workspace"))
    assertContains(page, "Two parts")
    client.force_login(team["mentor"])
    page = client.get(workspace.address(project.pk, section.pk))
    assertContains(page, 'href="https://example.org/plan"')
    assertNotContains(page, "pd-ins")
    workspace.show(team["mentor"], [project])  # from here on a change is a new entry
    workspace_sections.save(first, project, section.pk, {"notes": "Three parts"}, {"notes": "1"})
    latest = project.workspace_updates.filter(section=section, kind=K.SAVE).latest("pk")
    assertContains(client.get(f"{workspace.address(project.pk, section.pk)}&version={latest.pk}"), "pd-ins")
