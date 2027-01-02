"""The Project Hour filled from the Batch's work, and what saving, correcting and withdrawing it does (BR-357, 358)."""

import re

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains

from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.projects import services, workspace, workspace_hour, workspace_sections, workspace_todos
from apps.projects.models import ProgressLog, WorkspaceUpdate

K = WorkspaceUpdate.Kind


@pytest.fixture
def team(section, batch, file_root, client):
    client.force_login(section["kumar"])
    session = client.session
    session["active_role"] = roles.MENTOR
    session.save()
    return {
        "project": batch.project,
        "tasks": batch.project.semester.workspace_sections.create(title="Testing").pk,
        "mentor": section["kumar"],
        "users": [student.user for student in section["students"][:3]],
        "url": reverse("projects:hours", args=[batch.offering_id]),
    }


def form_of(html, **extra):
    """What a browser would post from the rendered Project Hour form, with `extra` typed or ticked."""
    from html import unescape

    body = html[html.index("data-hour-form") : html.index("</form>", html.index("data-hour-form"))]
    body = re.sub(r"<noscript>.*?</noscript>", "", body, flags=re.S)
    data = QueryDict(mutable=True)
    for tag in re.findall(r"<input[^>]*>", body):
        found = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
        if found.get("type") in ("checkbox", "radio") and not re.search(r"\schecked", tag):
            continue
        if "name" in found:
            data.appendlist(found["name"], unescape(found.get("value", "")))
    for name, text in re.findall(r'<textarea[^>]*name="([\w-]+)"[^>]*>(.*?)</textarea>', body, flags=re.S):
        data.appendlist(name, unescape(text))
    for name, options in re.findall(r'<select[^>]*name="([\w-]+-section)"[^>]*>(.*?)</select>', body, flags=re.S):
        values = re.findall(r'<option value="(\d+)"( selected)?>', options)
        if values:
            data[name] = next((pk for pk, selected in values if selected), values[0][0])
    for name, value in extra.items():
        data.setlist(name.replace("__", "-"), value if isinstance(value, list) else [value])
    for name in list(data):
        if name.startswith("todo-") and name.endswith("-text") and data[name]:
            data.setdefault(name.replace("-text", "-section"), data.get("todo-0-section", ""))
    return data


def send(client, url, data):
    return client.post(url, dict(data.lists()))  # every value of a repeated field, as a browser does


def write(user, project, text, kind=K.NOTE, **data):
    return workspace.write(user, project, kind, {"text": text, **data})


def latest(project):
    return project.progress_logs.visible().first()


def test_an_on_track_batch_needs_only_save(client, team, section, semester, head):
    project, mentor, (first, second, third) = team["project"], team["mentor"], team["users"]
    architecture = workspace_sections.configure(head, semester, {"title": "Architecture"})
    done = workspace_todos.add(mentor, project, "Write three tests", section_id=team["tasks"])
    workspace_todos.add(mentor, project, "Compare two databases", section_id=team["tasks"])
    each = workspace_todos.add(mentor, project, "Submit the certificate", each_student=True, section_id=team["tasks"])
    workspace_todos.finish(first, project, done.pk, {"text": "12 cases\npass"})
    workspace_todos.finish(second, project, each.pk, {"text": "Second certificate"})
    workspace_todos.finish(first, project, each.pk, {"text": "First certificate"})
    write(second, project, "Login page works")
    workspace_sections.save(third, project, architecture.pk, {"notes": "Two parts"}, {})
    page = client.get(team["url"])
    assertContains(page, "12 cases")
    assert send(client, team["url"], form_of(page.content.decode())).status_code == 302
    log = latest(project)
    assert log.work_completed.split("\n") == [
        "Login page works (User 22CS002)",
        "Architecture updated (User 22CS003)",
    ]
    assert log.pending_work.split("\n") == [
        "Write three tests (waiting for mentor)",
        "Compare two databases",
        "Submit the certificate (missing: User 22CS003)",
    ]
    assert log.issues_blockers == "None"
    assert log.next_action.split("\n") == [
        "Write three tests",
        "Compare two databases",
        "Submit the certificate (each student)",
    ]
    assert log.work.count() == project.workspace_updates.count() == 5
    assert not workspace.unread([project], mentor).exists() and workspace.read_by(project).mentor == mentor
    assert project.todos.count() == 3  # nothing was added


def test_a_quiet_batch_does_not_repeat_last_weeks_completed_work(client, team):
    project = team["project"]
    assert workspace_hour.fill(project, team["mentor"])["values"] == {
        "work_completed": "None", "pending_work": "None", "issues_blockers": "None", "next_action": ""
    }  # fmt: skip
    services.add_progress(
        team["mentor"], project, {"work_completed": "Prototype", "pending_work": "Testing", "next_action": "Trials"}
    )
    page = client.get(team["url"])
    assertContains(page, "Previous advice")
    html = page.content.decode()
    data = form_of(html)
    assert (data["work_completed"], data["pending_work"], data["issues_blockers"]) == ("None", "Testing", "None")
    refused = send(client, team["url"], data)  # no open to-do and none added
    assertContains(refused, "Fill in Next action.")
    assert project.progress_logs.count() == 1


def test_next_tasks_belong_only_to_the_chosen_sections(client, team):
    project, mentor = team["project"], team["mentor"]
    architecture = project.semester.workspace_sections.create(title="Architecture")
    data = form_of(client.get(team["url"]).content.decode())
    data["todo-0-text"], data["todo-0-section"] = "Draw the flow", str(architecture.pk)
    data["todo-1-text"], data["todo-1-section"] = "Check the output", ""
    refused = send(client, team["url"], data)
    assertContains(refused, "Choose a Workspace section")
    assertContains(refused, f'value="{architecture.pk}" selected')
    assert not project.todos.exists() and not project.progress_logs.exists()
    data["todo-1-section"] = str(team["tasks"])
    assert send(client, team["url"], data).status_code == 302
    assert list(project.todos.values_list("section_id", flat=True)) == [architecture.pk, team["tasks"]]
    for user in (mentor, team["users"][0]):
        client.force_login(user)
        page = client.get(workspace.address(project.pk, architecture.pk))
        assertContains(page, "Draw the flow")
        assertNotContains(page, "Check the output")
        page = client.get(workspace.address(project.pk, team["tasks"]))
        assertContains(page, "Check the output")
        assertNotContains(page, "Draw the flow")


def test_new_rows_become_to_dos(client, team):
    project, (first, *_) = team["project"], team["users"]
    write(first, project, "Login page works")
    workspace_todos.add(team["mentor"], project, "Compare two databases", section_id=team["tasks"])
    data = form_of(
        client.get(team["url"]).content.decode(),
        **{"todo-0-text": "Run  trials", "todo-1-text": "Send your photo", "todo-1-each": "1", "todo-2-text": " "},
    )
    assert send(client, team["url"], data).status_code == 302
    log = latest(project)
    assert log.next_action == "Run trials\nSend your photo (each student)"
    assert log.pending_work == "Compare two databases"
    assert [(t.text, t.each_student, t.by_mentor) for t in log.todos.all()] == [
        ("Run trials", False, True),
        ("Send your photo", True, True),
    ]


def test_work_added_meanwhile_waits(client, team):
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    seen = write(first, project, "Seen")
    data = form_of(client.get(team["url"]).content.decode(), **{"todo-0-text": "Run trials"})
    late = write(first, project, "Later")
    send(client, team["url"], data)
    seen.refresh_from_db()
    late.refresh_from_db()
    assert seen.hour == latest(project) and late.hour is None
    assert list(workspace.unread([project], mentor)) == [late]
    send(client, team["url"], form_of(client.get(f"{team['url']}?new=1", follow=True).content.decode()))
    late.refresh_from_db()
    assert late.hour == latest(project) and latest(project).work_completed == "Later (User 22CS001)"


def test_answers_go_with_the_save(client, team):
    project, (first, second, _) = team["project"], team["users"]
    one, two = write(first, project, "Which database?", K.ASK), write(second, project, "Which host?", K.ASK)
    page = client.get(team["url"]).content.decode()
    data = form_of(page)
    assert data["issues_blockers"] == "Which database? (User 22CS001)\nWhich host? (User 22CS002)"
    data[f"answer-{one.pk}"], data["todo-0-text"], data["work_completed"] = "PostgreSQL", "Run trials", "Prototype"
    send(client, team["url"], data)
    assert [r.text for r in one.replies.all()] == ["PostgreSQL"]
    assert latest(project).issues_blockers == "Which host? (User 22CS002)"
    assert workspace.open_questions([project]) == {project.pk: [two]}
    again = client.get(f"{team['url']}?new=1", follow=True)
    assertContains(again, "Which host?")  # still open, though the last Project Hour had it
    assertNotContains(again, "Which database?")


def test_finished_and_dropped_in_the_hour(client, team):
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    shown = workspace_todos.add(mentor, project, "Show the prototype", section_id=team["tasks"])
    workspace_todos.finish(first, project, shown.pk, {"text": "Prototype ready"})
    gone = workspace_todos.add(mentor, project, "Old idea", section_id=team["tasks"])
    kept = workspace_todos.add(mentor, project, "Compare two databases", section_id=team["tasks"])
    own = workspace_todos.add(first, project, "Order the sensor", section_id=team["tasks"])
    write(first, project, "Login page works")
    data = form_of(client.get(team["url"]).content.decode(), finish=[str(shown.pk)], drop=[str(gone.pk), str(own.pk)])
    send(client, team["url"], data)
    log = latest(project)
    assert log.work_completed == "Login page works (User 22CS001)\nShow the prototype"
    assert log.pending_work == "Compare two databases\nOrder the sensor"
    assert log.next_action == "Compare two databases\nOrder the sensor"
    assert [t.text for t in workspace_todos.listed(project) if t.is_open] == [kept.text, own.text]
    shown.refresh_from_db()
    assert shown.finished_by == mentor


def test_everyone_absent_carries_over(client, team):
    project, mentor = team["project"], team["mentor"]
    workspace_todos.add(mentor, project, "Compare two databases", section_id=team["tasks"])
    data = form_of(client.get(team["url"]).content.decode(), work_completed="No meeting")
    data.setlist("present", [])
    assert send(client, team["url"], data).status_code == 302
    log = latest(project)
    assert log.next_action == "" and log.pending_work == "Compare two databases"
    assert [t.is_open for t in workspace_todos.listed(project)] == [True]


def test_correcting_changes_its_own_to_dos(client, team):
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    older = workspace_todos.add(mentor, project, "Older", section_id=team["tasks"])
    data = form_of(
        client.get(team["url"]).content.decode(),
        work_completed="Prototype",
        **{"todo-0-text": "Run trial", "todo-1-text": "Drop me", "todo-2-text": "Has work"},
    )
    send(client, team["url"], data)
    log = latest(project)
    rename, drop, worked = log.todos.all()
    write(first, project, "Started", todo=worked.pk)
    page = client.get(f"{team['url']}?batch={project.pk}").content.decode()
    assert 'name="finish"' not in page and 'name="seen"' not in page  # only what came from this entry
    data = form_of(page)
    data[f"given-{rename.pk}-text"], data[f"given-{rename.pk}-each"] = "Run three trials", "1"
    data[f"given-{drop.pk}-text"] = ""
    data[f"given-{worked.pk}-text"] = ""
    data["todo-0-text"] = "One more"
    send(client, team["url"], data)
    log.refresh_from_db()
    assert log.next_action == "Run three trials (each student)\nHas work\nOne more"
    assert [t.text for t in workspace_todos.listed(project)] == ["Older", "Run three trials", "Has work", "One more"]
    assert project.workspace_updates.get(text="Started").hour is None  # correcting takes nothing new up
    assert older.hour is None
    tab = client.get(f"{services.url(project, 'progress')}&edit={log.pk}").content.decode()
    assert f'name="given-{rename.pk}-text"' in tab


def test_withdrawing_gives_the_work_back(client, team, make_user):
    project, (first, *_) = team["project"], team["users"]
    entry = write(first, project, "Login page works")
    send(client, team["url"], form_of(client.get(team["url"]).content.decode(), **{"todo-0-text": "Run trials"}))
    log = latest(project)
    services.withdraw_progress(make_user("ADMIN1", roles=[roles.ADMIN]), log, "Wrong Batch")
    entry.refresh_from_db()
    assert entry.hour is None and workspace_todos.listed(project) == []


def test_the_progress_tab_is_filled_the_same_way(client, team):
    project, (first, *_) = team["project"], team["users"]
    picture = SimpleUploadedFile("screen.png", b"\x89PNG", content_type="image/png")
    workspace.write(first, project, K.NOTE, {"text": "See https://example.org/demo"}, [picture])
    tab = services.url(project, "progress")
    data = form_of(client.get(tab).content.decode(), **{"todo-0-text": "Run trials"})
    assert send(client, tab, data).status_code == 302
    log = latest(project)
    assert log.work_completed == "See https://example.org/demo (User 22CS001)" and log.todos.get().text == "Run trials"
    page = client.get(tab)
    assertContains(page, "screen.png")
    assertContains(page, 'href="https://example.org/demo"')


def test_a_form_without_rows_saves_as_before(team):
    project = team["project"]
    entry = write(team["users"][0], project, "Login page works")
    data = {"work_completed": "Prototype", "pending_work": "Testing", "next_action": "Run trials"}
    log = services.add_progress(team["mentor"], project, data)
    entry.refresh_from_db()
    assert log.next_action == "Run trials" and not log.todos.exists() and entry.hour is None
    with pytest.raises(ActionNotAllowed, match="Next action"):
        services.add_progress(team["mentor"], project, {**data, "next_action": ""})


def test_lines_are_cut_at_200_letters_and_keep_the_name(team):
    project, (first, *_) = team["project"], team["users"]
    write(first, project, "word " * 100)
    workspace.write(first, project, K.NOTE, {"text": ""}, [SimpleUploadedFile("design.pdf", b"%PDF-")])
    lines = workspace_hour.fill(project, team["mentor"])["values"]["work_completed"].split("\n")
    assert len(lines[0]) == 200 and lines[0].endswith("… (User 22CS001)")
    assert lines[1] == "design.pdf (User 22CS001)"


def test_a_repeated_save_takes_nothing_twice(client, team):
    project, (first, *_) = team["project"], team["users"]
    write(first, project, "Login page works")
    data = form_of(client.get(team["url"]).content.decode(), **{"todo-0-text": "Run trials"})
    send(client, team["url"], data)
    session = client.session
    session["project_hour_runs"] = {}
    session.save()
    send(client, team["url"], data)
    assert ProgressLog.objects.count() == 1 and project.todos.count() == 1


def test_a_refused_form_keeps_everything_typed(client, team):
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    finished, dropped = [
        workspace_todos.add(mentor, project, text, section_id=team["tasks"])
        for text in ("Compare databases", "Order the sensor")
    ]
    asked = write(first, project, "Which queue?", K.ASK)
    workspace_todos.finish(first, project, finished.pk, {"text": "Compared"})
    typed = {
        "finish": str(finished.pk),
        "drop": str(dropped.pk),
        f"answer-{asked.pk}": "The local one",
        "todo-0-text": "Run trials",
        "todo-1-text": "Write it up",
        "todo-1-each": "1",
        "issues_blockers": "None",
    }
    page = client.get(team["url"]).content.decode()
    data = form_of(page, work_completed="", moved="1", **typed)  # `moved`: the page's script moved the ticked lines
    write(first, project, "Came in meanwhile")
    page = send(client, team["url"], data).content.decode()
    assert "Fill in Work completed" in page and "Came in meanwhile" not in page
    again = form_of(page)
    assert {name: again[name] for name in typed} == typed and again["seen"] == data["seen"]
    assert not project.progress_logs.exists() and workspace.open_questions([project])[project.pk]
    again["work_completed"] = "Prototype"
    assert send(client, team["url"], again).status_code == 302
    assert [t.text for t in workspace_todos.listed(project) if t.is_open] == ["Run trials", "Write it up"]
    assert not workspace.open_questions([project]).get(project.pk)


def test_withdrawing_opens_the_to_dos_it_closed(client, team, make_user):
    project, mentor = team["project"], team["mentor"]
    finished, dropped = [
        workspace_todos.add(mentor, project, text, section_id=team["tasks"])
        for text in ("Compare databases", "Order the sensor")
    ]
    ticks = {"finish": str(finished.pk), "drop": str(dropped.pk), "todo-0-text": "Run trials"}
    workspace_todos.finish(team["users"][0], project, finished.pk, {"text": "Compared"})
    send(client, team["url"], form_of(client.get(team["url"]).content.decode(), work_completed="Prototype", **ticks))
    assert [t.text for t in workspace_todos.listed(project) if t.is_open] == ["Run trials"]
    services.withdraw_progress(make_user("ADMIN1", roles=[roles.ADMIN]), latest(project), "Wrong Batch")
    assert [t.text for t in workspace_todos.listed(project) if t.is_open] == ["Compare databases", "Order the sensor"]


def test_an_admin_saves_for_the_mentor_without_answering_or_reading(team, make_user):
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    admin = make_user("ADMIN1", roles=[roles.ADMIN])
    read = write(first, project, "Seen by the Mentor")
    workspace.mark_read(mentor, project, read.pk)
    asked = write(first, project, "Which queue?", K.ASK)
    data = {"work_completed": "Prototype", "pending_work": "None", "todo_rows": "1", "seen": str(asked.pk)}
    log = services.add_progress(
        admin,
        project,
        {**data, "todo-0-section": team["tasks"], "todo-0-text": "Run trials", f"answer-{asked.pk}": "The local one"},
    )
    todo = log.todos.get()
    assert todo.by_mentor and todo.author == admin and log.mentor.user == mentor
    assert workspace.open_questions([project])[project.pk] == [asked]
    assert list(workspace.unread([project], mentor)) == [asked]


def test_one_batch_decision_keeps_the_other_students_evidence(client, team):
    project, mentor, users = team["project"], team["mentor"], team["users"]
    todo = workspace_todos.add(mentor, project, "Draw the circuit", each_student=True, section_id=team["tasks"])
    parts = [workspace_todos.finish(user, project, todo.pk, {"text": f"Drawing {i}"}) for i, user in enumerate(users)]
    url = team["url"]
    html = client.get(url).content.decode()
    assert html.count("Waiting for mentor") == 1
    data = form_of(html, **{"return": str(todo.pk), f"feedback-{todo.pk}": "Label the power supply"})
    assertContains(send(client, url, data), "Choose whose work needs changes")
    assert not project.progress_logs.exists()
    data[f"revise-{todo.pk}"] = str(parts[1].pk)
    assert send(client, url, data).status_code == 302
    log = latest(project)
    assert log.work_completed == "None" and "Label the power supply" in log.pending_work
    assert log.next_action == "Draw the circuit (each student)"
    (row,) = workspace_todos.listed(project)
    assert row.returned and row.missing == [users[1].full_name] and row.done == [parts[0], parts[2]]
    assert row.decision.hour == log
    client.force_login(users[1])
    assertContains(client.get(services.url(project, "workspace")), "Label the power supply")
    replacement = workspace_todos.finish(users[1], project, todo.pk, {"text": "Added the label"})
    client.force_login(mentor)
    page = client.get(f"{url}?new=1", follow=True)
    for label in ("Drawing 0", "Drawing 1", "Drawing 2", "Added the label", "Label the power supply"):
        assertContains(page, label)
    reviewed = form_of(page.content.decode(), finish=str(todo.pk), **{"todo-0-text": "Wire the circuit"})
    assert send(client, url, reviewed).status_code == 302
    final = latest(project)
    assert final.work_completed == "Draw the circuit" and final.pending_work == "None"
    row, following = workspace_todos.listed(project)
    assert row.done == [parts[0], parts[2], replacement] and not row.is_open
    assert row.finished_by == mentor and following.text == "Wire the circuit"
    assert row.decision.kind == K.CONFIRM


def test_unsubmitted_or_stale_work_cannot_be_confirmed(client, team):
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    todo = workspace_todos.add(mentor, project, "Poster", section_id=team["tasks"])
    url = team["url"]
    forged = form_of(client.get(url).content.decode(), finish=str(todo.pk), **{"todo-0-text": "Review"})
    assertContains(send(client, url, forged), "incomplete")
    entry = workspace_todos.finish(first, project, todo.pk, {"text": "First"})
    stale = form_of(client.get(url).content.decode(), finish=str(todo.pk), **{"todo-0-text": "Review"})
    workspace_todos.undo(first, project, entry.pk)
    workspace_todos.finish(first, project, todo.pk, {"text": "Replacement"})
    assertContains(send(client, url, stale), "latest submission")
    assert not project.progress_logs.exists() and project.todos.count() == 1
    assert not project.workspace_updates.filter(kind=K.CONFIRM).exists()


def test_missing_work_allows_a_meeting_without_duplicating_the_task(client, team):
    project, mentor = team["project"], team["mentor"]
    workspace_todos.add(mentor, project, "Run the tests", each_student=True, section_id=team["tasks"])
    page = client.get(team["url"])
    assertNotContains(page, 'name="finish"')
    assert send(client, team["url"], form_of(page.content.decode())).status_code == 302
    log = latest(project)
    assert log.work_completed == "None" and log.next_action == "Run the tests (each student)"
    assert all(user.full_name in log.pending_work for user in team["users"])
    assert project.todos.count() == 1


def test_workspace_approval_is_in_the_next_report_once(client, team):
    project, mentor, (first, *_) = team["project"], team["mentor"], team["users"]
    todo = workspace_todos.add(mentor, project, "Layout", section_id=team["tasks"])
    entry = workspace_todos.finish(first, project, todo.pk, {"text": "Wireframes ready"})
    url = reverse("projects:work", args=[project.pk])
    decision = {
        "view": "section",
        "on": team["tasks"],
        "action": "review",
        "todo": todo.pk,
        "decision": "finish",
        f"version-{todo.pk}": str(entry.pk),
    }
    response = client.post(url, decision, headers={"X-Work": "1"})
    assert "Completed" in response.json()["html"]
    data = form_of(client.get(team["url"]).content.decode(), **{"todo-0-text": "Design"})
    assert data["work_completed"] == "Layout"
    assert send(client, team["url"], data).status_code == 302
    assert workspace_hour.fill(project, mentor)["values"]["work_completed"] == "None"
