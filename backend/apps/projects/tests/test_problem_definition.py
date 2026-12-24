"""The problem definition as one shared document: the Batch writes a draft, the Leader sends it, the Mentor decides
on the whole document (analysis/problem-definition-page-plan.md)."""

import datetime
import json
import re

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.batches import services as batches
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.core.updates import tasks
from apps.notifications.models import Notification
from apps.projects import problem, services
from apps.projects.models import (
    DefinitionChange,
    ProblemDraftConflict,
    ProblemSubmission,
    ProblemVersion,
    Project,
)
from conftest import enrollment_ids

BRIEF = {
    "title": "Smart Street Light Controller",
    "description": "Street lights stay on all night.\n\nNobody dims them when the road is empty.",
    "objectives": "1. Sense movement\n2. Dim the lights\n3. Test on the main road",
}


@pytest.fixture
def project(batch):
    return batch.project


@pytest.fixture
def people(section, batch):
    """The Batch Leader, a member, a student of another Batch and the Mentor."""
    users = {s.roll_number: s.user for s in section["students"]}
    return {
        "leader": users["22CS001"],
        "member": users["22CS002"],
        "outsider": users["22CS004"],
        "mentor": section["kumar"],
    }


def _page(client, user, project, query=""):
    client.force_login(user)
    return client.get(reverse("projects:detail", args=[project.pk]) + "?tab=problem" + query).content.decode()


def _post(client, user, project, data, query=""):
    client.force_login(user)
    url = reverse("projects:detail", args=[project.pk]) + "?tab=problem" + query
    return client.post(url, data, follow=True)


def _sent(people, project, values=BRIEF):
    problem.save_draft(people["leader"], project, values)
    return problem.submit(people["leader"], project)


# ------------------------------------------------------------------------------------------ who may do what


def test_members_write_together_and_only_the_leader_sends(people, project):
    problem.save_draft(people["member"], project, {"title": BRIEF["title"]})
    problem.save_draft(people["leader"], project, {"description": BRIEF["description"]})
    with pytest.raises(problem.MissingSections, match="Add the objectives to send it."):
        problem.submit(people["leader"], project)
    problem.save_draft(people["member"], project, {"objectives": BRIEF["objectives"]})
    with pytest.raises(ActionNotAllowed, match="Only the Batch Leader can send or withdraw the proposal."):
        problem.submit(people["member"], project)
    with pytest.raises(ActionNotAllowed):
        problem.save_draft(people["outsider"], project, {"title": "Not my Batch"})
    submission = problem.submit(people["leader"], project)
    assert submission.number == 1 and submission.text == {**BRIEF, "abstract": "", "scope": ""}
    project.refresh_from_db()
    assert project.title == ""  # BR-82: nothing is official until the Mentor approves
    assert (
        Notification.objects.filter(
            user=people["mentor"],
            notification_type="project.proposal",
            title="Batch 1 sent its problem definition for review",
        ).count()
        == 1
    )
    with pytest.raises(ActionNotAllowed, match="Your Batch's proposal is with the Mentor"):
        problem.save_draft(people["member"], project, {"scope": "Too late"})


def test_withdrawal_belongs_to_the_leader_and_reopens_the_sent_text(people, project):
    submission = _sent(people, project)
    with pytest.raises(ActionNotAllowed, match="Only the Batch Leader"):
        problem.withdraw(people["member"], project)
    problem.withdraw(people["leader"], project, submission.pk)
    submission.refresh_from_db()
    assert submission.state == "WITHDRAWN" and submission.closed_by == people["leader"]
    assert problem.draft_text(problem.draft_of(project)) == {**BRIEF, "abstract": "", "scope": ""}
    problem.save_draft(people["member"], project, {"scope": "The main road"})  # editable again
    assert project.problem_versions.filter(kind="WITHDRAW").count() == 1
    assert problem.submit(people["leader"], project).number == 2


def test_a_new_leader_takes_over_sending_at_once(people, section, project, batch):
    problem.save_draft(people["member"], project, BRIEF)
    batches.set_leader(section["kumar"], batch, enrollment_ids(section["offering"], "22CS002")[0])
    with pytest.raises(ActionNotAllowed, match="Only the Batch Leader"):
        problem.submit(people["leader"], project)
    assert problem.submit(people["member"], project).submitted_by == people["member"]


def test_without_a_leader_the_batch_still_writes_and_the_mentor_is_told(client, people, project, batch):
    type(batch).objects.filter(pk=batch.pk).update(leader=None)
    project.refresh_from_db()
    problem.save_draft(people["member"], project, BRIEF)
    with pytest.raises(ActionNotAllowed, match="Your Batch has no Leader yet. Ask your Mentor to choose one."):
        problem.submit(people["leader"], project)
    html = _page(client, people["member"], project)
    assert "Your Batch has no Leader yet. Ask your Mentor to choose one." in html
    assert 'value="submit_problem"' not in html
    html = _page(client, people["mentor"], project)
    assert "No Batch Leader" in html and "Make leader" in html


def test_a_closed_project_is_read_only(client, people, project):
    problem.save_draft(people["member"], project, BRIEF)
    Project.objects.filter(pk=project.pk).update(status=Project.Status.COMPLETED)
    project.refresh_from_db()
    with pytest.raises(ActionNotAllowed):
        problem.save_draft(people["member"], project, {"scope": "More"})
    html = _page(client, people["leader"], project)
    assert "data-problem-draft" not in html and 'value="submit_problem"' not in html


# -------------------------------------------------------------------------------------------------- autosave


def _autosave(client, user, project, data):
    client.force_login(user)
    response = client.post(reverse("projects:problem_save", args=[project.pk]), data, HTTP_X_AUTOSAVE="1")
    return response.status_code, json.loads(response.content)


def test_autosave_saves_changed_sections_and_reports_progress(client, people, project):
    status, body = _autosave(
        client, people["member"], project, {"draft_revision": 0, "title": BRIEF["title"], "rev-title": 0}
    )
    assert status == 200 and body["ok"] and not body["stale"]
    assert body["draft_revision"] == 1 and body["revisions"] == {"title": 1} and body["conflicts"] == []
    assert body["done"] == 1 and [m["key"] for m in body["missing"]] == ["description", "objectives"]
    status, body = _autosave(client, people["outsider"], project, {"title": "Mine", "rev-title": 1})
    assert status == 400 and body == {"ok": False, "error": body["error"]} and body["error"]
    status, body = _autosave(client, people["member"], project, {"title": "x" * 501, "rev-title": 1})
    assert status == 400 and body["error"] == "Keep the title under 500 characters."


def test_two_writers_on_one_section_keep_both_texts(client, people, project):
    _autosave(
        client, people["member"], project, {"draft_revision": 0, "description": "Member text", "rev-description": 0}
    )
    status, body = _autosave(
        client,
        people["leader"],
        project,
        {"draft_revision": 0, "description": "Leader text", "title": "A title", "rev-description": 0, "rev-title": 0},
    )
    assert status == 200 and body["conflicts"] == ["description"] and body["revisions"] == {"title": 1}
    assert body["stale"]  # the Leader's page has not seen the member's save: it must reload before sending
    draft = problem.draft_of(project)
    assert problem.draft_text(draft)["description"] == "Member text"
    conflict = ProblemDraftConflict.objects.get()
    assert (conflict.text, conflict.contributor) == ("Leader text", people["leader"])
    problem.save_draft(people["leader"], project, {"objectives": "O"})
    with pytest.raises(ActionNotAllowed, match="Choose which text to keep in the description first."):
        problem.submit(people["leader"], project)
    assert problem.resolve_conflict(people["member"], project, conflict.pk, "other") == "description"
    assert problem.draft_text(problem.draft_of(project))["description"] == "Leader text"
    assert not ProblemDraftConflict.objects.exists()
    assert problem.submit(people["leader"], project).text["description"] == "Leader text"


def test_sending_from_a_page_that_missed_a_teammates_save_is_refused(people, project):
    problem.save_draft(people["leader"], project, BRIEF)
    seen = problem.draft_of(project).revision
    problem.save_draft(people["member"], project, {"scope": "Added by a teammate"})
    with pytest.raises(ActionNotAllowed, match="A teammate changed the draft after you opened it."):
        problem.submit(people["leader"], project, expected_revision=seen)
    assert problem.submit(people["leader"], project, expected_revision=seen + 1).text["scope"] == (
        "Added by a teammate"
    )


def test_text_is_stored_the_same_however_it_was_typed(people, project):
    problem.save_draft(
        people["member"],
        project,
        {
            "title": "  Smart\r\n street   light ",
            "description": "Line one   \r\nLine two\r\n\r\n",
        },
    )
    text = problem.draft_text(problem.draft_of(project))
    assert text["title"] == "Smart street light" and text["description"] == "Line one\nLine two"


# --------------------------------------------------------------------------------------- sending and deciding


def test_locking_a_waiting_version_does_not_join_the_optional_branch(people, project):
    """Approve locks the waiting row. Its default order follows the section, and a Prime section has no branch,
    so that order is a left join. Postgres refuses FOR UPDATE on the nullable side of it."""
    submission = _sent(people, project)
    with CaptureQueriesContext(connection) as captured:
        found = problem._waiting_submission(project, submission.pk)
    assert found.pk == submission.pk
    locks = [query["sql"] for query in captured.captured_queries if "projects_problemsubmission" in query["sql"]]
    assert locks and all("OUTER JOIN" not in sql for sql in locks)


def test_a_repeated_send_or_decision_happens_once(people, project):
    problem.save_draft(people["leader"], project, BRIEF)
    first = problem.submit(people["leader"], project, request_key="send-1")
    assert problem.submit(people["leader"], project, request_key="send-1") == first
    assert ProblemSubmission.objects.count() == 1
    assert Notification.objects.filter(notification_type="project.proposal").count() == 1
    decided = problem.decide(people["mentor"], project, first.pk, "approve", close_key="decide-1")
    assert problem.decide(people["mentor"], project, first.pk, "approve", close_key="decide-1") == decided
    assert project.problem_versions.filter(kind="APPROVE").count() == 1
    assert Notification.objects.filter(notification_type="project.proposal_decided").count() == 3  # once each


def test_withdrawal_and_decision_cannot_both_win(people, project):
    submission = _sent(people, project)
    problem.decide(people["mentor"], project, submission.pk, "approve")
    with pytest.raises(ActionNotAllowed, match="Your Mentor has already approved this version."):
        problem.withdraw(people["leader"], project, submission.pk)
    problem.start_revision(people["leader"], project)
    problem.save_draft(people["leader"], project, {"scope": "New scope"})
    second = problem.submit(people["leader"], project)
    problem.withdraw(people["leader"], project, second.pk)
    with pytest.raises(ActionNotAllowed, match="This version was withdrawn."):
        problem.decide(people["mentor"], project, second.pk, "return", feedback="Late")


def test_return_brings_back_the_text_and_one_comment(client, people, project):
    submission = _sent(people, project)
    problem.decide(people["mentor"], project, submission.pk, "return", feedback="Name the road.\nAdd numbers.")
    submission.refresh_from_db()
    assert submission.state == "RETURNED" and submission.feedback == "Name the road.\nAdd numbers."
    assert problem.draft_text(problem.draft_of(project))["title"] == BRIEF["title"]
    note = Notification.objects.get(user=people["member"], notification_type="project.proposal_decided")
    assert note.title == "Your problem definition was returned for revision" and note.message.startswith("Name")
    html = _page(client, people["leader"], project)
    assert "Returned for revision" in html and "Mentor feedback · User EMP1088" in html
    assert "Name the road.<br>Add numbers." in html and ">Resubmit<" in html
    assert html.index("pd-feedback-note") < html.index("data-problem-draft")  # feedback above the editor
    problem.save_draft(people["leader"], project, {"scope": "The main road, 2 km"})
    assert problem.submit(people["leader"], project).number == 2
    assert Notification.objects.filter(title="Batch 1 resubmitted its problem definition").exists()


def test_mentor_edits_are_confirmed_before_they_become_official(people, project):
    submission = _sent(people, project)
    edits = {**BRIEF, "description": "Street lights waste power on empty roads."}
    with pytest.raises(problem.NeedsConfirmation) as raised:
        problem.decide(people["mentor"], project, submission.pk, "approve", edits=edits)
    assert raised.value.rewritten == ["description"]
    project.refresh_from_db()
    assert project.description == ""
    problem.decide(
        people["mentor"], project, submission.pk, "approve", edits=edits, confirmed=True, feedback="Clear brief."
    )
    project.refresh_from_db()
    assert project.description == "Street lights waste power on empty roads."
    version = project.problem_versions.get(kind="APPROVE")
    assert version.mentor_sections == ["description"] and version.actor == people["mentor"]
    assert Notification.objects.filter(
        user=people["leader"], title="Your problem definition was approved with your Mentor's edits to the description"
    ).exists()
    assert problem.draft_of(project).state == "CLOSED"


def test_the_mentor_sees_the_exact_text_before_approving_an_edit(client, people, project):
    submission = _sent(people, project)
    page = _page(client, people["mentor"], project)
    assert "Awaiting review" in page and "First version: nothing to compare with" in page
    posted = {
        "action": "approve_problem",
        "submission": submission.pk,
        "editing": "1",
        "close_key": "k1",
        **{f"edit-{key}": text for key, text in BRIEF.items()},
        "edit-scope": "Only the main road.",
    }
    response = _post(client, people["mentor"], project, posted)
    html = response.content.decode()
    assert "Check the text you are approving" in html and "Your edits to the scope are marked." in html
    assert '<ins class="pd-ins"><span class="visually-hidden">Added: </span>Only the main road.</ins>' in html
    project.refresh_from_db()
    assert project.scope == ""
    confirmed = {**posted, "confirmed": "1"}
    del confirmed["editing"]
    html = _post(client, people["mentor"], project, confirmed).content.decode()
    assert "V1 approved." in html
    project.refresh_from_db()
    assert project.scope == "Only the main road."


def test_a_revision_is_compared_with_the_approved_text(client, people, project):
    problem.decide(people["mentor"], project, _sent(people, project).pk, "approve")
    problem.start_revision(people["leader"], project)
    problem.save_draft(people["leader"], project, {"description": "Lights stay on all night on empty roads."})
    second = problem.submit(people["leader"], project)
    assert second.text["objectives"] == BRIEF["objectives"]
    html = _page(client, people["mentor"], project)
    assert "Proposed V2 compared with approved" in html and "1 section changed" in html
    assert '<span class="visually-hidden">Removed: </span>' in html and "Changed</span>" in html
    side = _page(client, people["mentor"], project, "&layout=side")
    assert 'class="pd-sides"' in side and "Show changes in place" in side
    problem.decide(people["mentor"], project, second.pk, "return", feedback="Keep the numbers")
    problem.save_draft(people["leader"], project, {"scope": "Two roads"})
    problem.submit(people["leader"], project)
    html = _page(client, people["mentor"], project)
    assert ">Approved</a>" in html and ">Returned V2</a>" in html  # both comparisons are offered
    returned = _page(client, people["mentor"], project, "&against=returned")
    assert "compared with returned v2" in returned


def test_mentor_cannot_edit_the_official_text_while_a_version_waits(people, project):
    _sent(people, project)
    with pytest.raises(ActionNotAllowed, match="waiting for your decision"):
        services.define(people["mentor"], project, {"scope": "Direct edit"})


def test_mentor_changes_during_a_revision_are_shown_before_sending(client, people, project):
    problem.decide(people["mentor"], project, _sent(people, project).pk, "approve")
    problem.start_revision(people["leader"], project)
    seen = problem.fingerprint(problem.official(project))
    problem.save_draft(people["member"], project, {"scope": "The campus road"})
    services.define(people["mentor"], project, {"description": "Lights burn power on empty roads."})
    with pytest.raises(ActionNotAllowed, match="Your Mentor changed the approved definition while you were writing"):
        problem.submit(people["leader"], project, basis_seen=seen)
    html = _page(client, people["leader"], project)
    assert "User EMP1088 changed the approved definition while the Batch was writing" in html
    assert "Use the approved description" in html
    assert problem.take_official(people["leader"], project, "description") == ["description"]
    sent = problem.submit(people["leader"], project, basis_seen=problem.fingerprint(problem.official(project)))
    assert sent.text["description"] == "Lights burn power on empty roads."


# --------------------------------------------------------------------------------------------- the history


def test_history_groups_edits_and_restores_as_a_new_revision(people, project, monkeypatch):
    start = timezone.now()
    problem.save_draft(people["member"], project, {"title": "First title"})
    problem.save_draft(people["member"], project, {"description": "First description"})
    first = project.problem_versions.get()
    assert first.sections == ["title", "description"]  # one person's edits within minutes are one entry
    monkeypatch.setattr(timezone, "now", lambda: start + datetime.timedelta(minutes=30))
    problem.save_draft(people["member"], project, {"title": "Second title"})
    assert project.problem_versions.filter(kind="EDIT").count() == 2
    draft = problem.draft_of(project)
    with pytest.raises(ActionNotAllowed, match="A teammate changed the draft just now"):
        problem.restore(people["leader"], project, first.pk, expected_revision=draft.revision - 1)
    assert problem.restore(people["leader"], project, first.pk, expected_revision=draft.revision) == ["title"]
    assert problem.draft_text(problem.draft_of(project))["title"] == "First title"
    restored = project.problem_versions.get(kind="RESTORE")
    assert restored.restored_from == first and restored.actor == people["leader"]
    with pytest.raises(ActionNotAllowed, match="The draft already has this text."):
        problem.restore(people["leader"], project, first.pk)


def test_draft_history_stays_within_the_batch(client, people, project):
    problem.save_draft(people["member"], project, {"title": "A working title", "description": "Secret draft"})
    html = _page(client, people["leader"], project, "&history=1")
    assert "Version history" in html and ">Edited</span>" in html
    html = _page(client, people["mentor"], project)
    assert "Secret draft" not in html and "Draft in progress" in html and ">Edited</span>" not in html


# ------------------------------------------------------------------------------------------- reading views


def test_the_approved_brief_reads_as_a_clean_document(client, people, project, head):
    problem.decide(people["mentor"], project, _sent(people, project).pk, "approve")
    html = _page(client, head, project)
    assert "<textarea" not in html.split('id="project-profile"')[0] and "pd-hint" not in html
    assert '<ol class="pd-list"><li><p>Sense movement</p></li>' in html
    assert ">Scope</h2>" not in html and ">Abstract</h2>" not in html  # nothing empty is shown
    assert ">Title</h2>" not in html  # the title is the page heading
    assert "Approved by User EMP1088" in html


def test_members_see_what_they_sent_while_it_waits(client, people, project):
    _sent(people, project)
    html = _page(client, people["member"], project)
    assert "Awaiting review" in html and "Sent by User 22CS001" in html and "data-problem-draft" not in html
    assert "Withdraw and edit" not in html
    assert "Withdraw and edit" in _page(client, people["leader"], project)


def test_text_refused_by_the_server_stays_on_the_page(client, people, project):
    response = _post(
        client,
        people["member"],
        project,
        {
            "action": "save_problem",
            "title": "t" * 501,
            "description": "Kept text",
            "rev-title": 0,
            "rev-description": 0,
        },
    )
    html = response.content.decode()
    assert "Keep the title under 500 characters." in html and ">Kept text</textarea>" in html
    assert 'data-short="Description" data-unsaved' in html


def test_a_whole_form_post_changes_only_the_sections_edited_on_that_page(client, people, project):
    problem.save_draft(people["leader"], project, {"title": "Loaded title", "description": "Loaded text"})
    page = _page(client, people["leader"], project)
    form = {
        "action": "save_problem",
        **{f"rev-{key}": value for key, value in re.findall(r'name="rev-(\w+)" value="(\d+)"', page)},
        **{f"sum-{key}": value for key, value in re.findall(r'name="sum-(\w+)" value="(\w+)"', page)},
    }
    problem.save_draft(people["member"], project, {"description": "A teammate's newer text"})
    response = _post(
        client,
        people["leader"],
        project,
        {**form, "title": "Loaded title", "description": "Loaded text", "scope": "Edited here"},
    )
    assert "Draft saved." in response.content.decode()
    text = problem.draft_text(problem.draft_of(project))
    assert text["description"] == "A teammate's newer text" and text["scope"] == "Edited here"
    assert not ProblemDraftConflict.objects.exists()  # the untouched description is not sent back as a rival


# -------------------------------------------------------------------------------------------- the old page


def test_pages_opened_before_the_change_cannot_overwrite_newer_text(client, people, project):
    problem.save_draft(people["member"], project, {"title": "Newer title"})
    response = _post(
        client,
        people["leader"],
        project,
        {"action": "propose_problem", "title": "Old page title", "description": "Old page text"},
    )
    html = response.content.decode()
    text = problem.draft_text(problem.draft_of(project))
    assert text["title"] == "Newer title" and text["description"] == "Old page text"
    assert ProblemDraftConflict.objects.get().text == "Old page title"
    assert "A teammate changed the title at the same time." in html
    response = _post(client, people["mentor"], project, {"action": "approve_all_proposals"})
    assert "Proposals are now decided as one document." in response.content.decode()
    assert not ProblemSubmission.objects.exists()


def test_pending_field_proposals_become_one_document(people, project):
    services.define(people["mentor"], project, {"title": "Old title", "description": "Old", "objectives": "O"})
    now = timezone.now()
    for offset, (field, value, who) in enumerate(
        [
            ("title", "Title from the Leader", "leader"),
            ("scope", "Main road", "member"),
            ("title", "Title from a member", "member"),
        ]
    ):
        DefinitionChange.objects.create(
            project=project,
            field_name=field,
            proposed_value=value,
            proposed_by=people[who],
            proposed_at=now + datetime.timedelta(minutes=offset),
        )
    problem.convert_field_proposals(Project, DefinitionChange, ProblemSubmission, ProblemVersion)
    submission = ProblemSubmission.objects.get()
    assert submission.state == "AWAITING" and submission.submitted_by == people["member"]
    assert submission.text["scope"] == "Main road" and submission.text["description"] == "Old"
    assert [c["text"] for c in submission.choices["title"]] == ["Title from the Leader", "Title from a member"]
    with pytest.raises(ActionNotAllowed, match="Choose the title to approve first."):
        problem.decide(people["mentor"], project, submission.pk, "approve")
    problem.decide(people["mentor"], project, submission.pk, "approve", picks={"title": "0"})
    project.refresh_from_db()
    assert (project.title, project.scope) == ("Title from the Leader", "Main road")
    decisions = dict(DefinitionChange.objects.values_list("proposed_value", "decision"))
    assert decisions == {
        "Title from the Leader": "APPROVED",
        "Main road": "APPROVED",
        "Title from a member": "REJECTED",
    }


def test_returning_a_converted_document_keeps_every_competing_text(people, project):
    now = timezone.now()
    DefinitionChange.objects.create(
        project=project, field_name="title", proposed_value="One", proposed_by=people["leader"], proposed_at=now
    )
    DefinitionChange.objects.create(
        project=project,
        field_name="title",
        proposed_value="Two",
        proposed_by=people["member"],
        proposed_at=now + datetime.timedelta(minutes=1),
    )
    problem.convert_field_proposals(Project, DefinitionChange, ProblemSubmission, ProblemVersion)
    submission = ProblemSubmission.objects.get()
    problem.decide(people["mentor"], project, submission.pk, "return", feedback="Pick one title")
    assert problem.draft_text(problem.draft_of(project))["title"] == "Two"
    assert list(ProblemDraftConflict.objects.values_list("text", flat=True)) == ["One"]


# ------------------------------------------------------------------------------------------- around the tab


def test_a_saved_draft_counts_as_project_work(people, project, section):
    problem.save_draft(people["member"], project, {"title": "Something"})
    with pytest.raises(ActionNotAllowed, match="already has project work"):
        batches.delete_batch(section["kumar"], project.batch)


def test_the_mentor_gets_one_task_per_waiting_document(people, project, semester):
    submission = _sent(people, project)
    found = [t for t in tasks(people["mentor"], roles.MENTOR, semester) if t["title"] == "Problem definition to review"]
    assert len(found) == 1 and found[0]["link"].endswith("?tab=problem") and found[0]["detail"].endswith("V1")
    problem.decide(people["mentor"], project, submission.pk, "approve")
    assert not [t for t in tasks(people["mentor"], roles.MENTOR, semester) if "Problem definition" in t["title"]]


# ------------------------------------------------------------------------------------------------ text rules


def test_objectives_read_as_a_list_only_when_written_as_one():
    assert problem.objective_items("1. Sense\n2. Dim\n   at night\n- Test") == (
        ["Sense", "Dim\nat night", "Test"],
        True,
    )
    assert problem.objective_items("We aim to:\n1. Sense") == (["We aim to:\n1. Sense"], False)
    assert problem.objectives_text(["Sense", "Dim\nat night"]) == "1. Sense\n2. Dim\n   at night"
    assert problem.objectives_text(["  A paragraph  "]) == "A paragraph"
    listed = "1. Sense\n2. Dim\n   at night"
    assert problem.objectives_text(problem.objective_items(listed)[0]) == listed
    assert str(problem.section_html("objectives", "Free-form aims")) == "<p>Free-form aims</p>"


def test_changes_are_marked_word_by_word_without_breaking_paragraphs():
    html = str(problem.diff_html("Lights stay on.\n\nAll night.", "Lights stay off.\n\nAll night."))
    assert '<del class="pd-del"><span class="visually-hidden">Removed: </span>on.</del>' in html
    assert '<ins class="pd-ins"><span class="visually-hidden">Added: </span>off.</ins>' in html
    assert "<p>All night.</p>" in html


def test_compared_text_keeps_a_paragraph_for_each_line_and_exact_marks():
    old = "It covers:\n1. Sense light\n2. Test at night"
    new = "It covers:\n1. Sense light\n2. Count cars\n3. Test at night\n\nThe end."
    html = str(problem.diff_html(old, new))
    assert re.findall("<p[^>]*>", html) == ["<p>", *['<p class="pd-item">'] * 3, "<p>"]
    left, right = (str(side) for side in problem.diff_sides(old, new))
    assert left.count("<p") == 3 and right.count("<p") == 5 and "<br>" not in html + left + right

    def words(marked, without):
        shown = re.sub(rf'<{without} .*?</{without}>|<span class="visually-hidden">.*?</span>', "", marked)
        return re.sub("<[^>]+>", "", shown.replace("</p>", " ")).split()

    assert words(html, "del") == words(right, "del") == new.split()
    assert words(html, "ins") == words(left, "ins") == old.split()
