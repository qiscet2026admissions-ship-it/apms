"""The question → tools → answer loop, with a scripted model (D-08)."""

import json

import pytest

from apps.assistant import llm, services
from apps.assistant.models import AssistantSettings, Message
from apps.audit.models import AuditLog
from apps.core import roles
from apps.core.permissions import ActionNotAllowed

from .conftest import release


def test_question_runs_tools_as_the_user_and_answers(model, run):
    seen = model(
        [("results", {"review_number": 1})], "You got 10 of 10 in Review 1. [See marks](/projects/1/?tab=results)"
    )
    release(run)
    reply = services.ask(run["priya"], roles.STUDENT, "What did I get in Review 1?")
    assert reply.content.startswith("You got 10 of 10") and not reply.failed
    assert reply.tools_used == [{"name": "results", "arguments": {"review_number": 1}, "error": None}]
    tool_message = seen[1]["messages"][-1]
    assert tool_message["role"] == "tool"
    data = json.loads(tool_message["content"])
    assert [s["roll_number"] for s in data["reviews"][0]["students"]] == ["22CS001"]  # ran as Priya
    system = seen[0]["messages"][0]["content"]
    assert "Student" in system and "User 22CS001" in system
    assert "pending_evaluations" not in {t["function"]["name"] for t in seen[0]["tools"]}
    log = AuditLog.objects.get(action_code="assistant.query")
    assert log.new_value == {"question": "What did I get in Review 1?", "tools": ["results"], "failed": False}


def test_refusals_reach_the_model_as_errors(model, run):
    seen = model([("project_status", {"batch": 2})], "You can only see your own Batch.")
    reply = services.ask(run["priya"], roles.STUDENT, "How is Batch 2 doing?")
    assert reply.tools_used[0]["error"]
    assert "error" in json.loads(seen[1]["messages"][-1]["content"])


def test_conversation_keeps_recent_history(model, run):
    model("Batch 1 is on M2.")
    first = services.ask(run["kumar"], roles.MENTOR, "How is Batch 1?")
    seen = model("Its TRL is 1.")
    services.ask(run["kumar"], roles.MENTOR, "And its TRL?", first.conversation)
    sent = [m["content"] for m in seen[-1]["messages"][1:]]
    assert sent == ["How is Batch 1?", "Batch 1 is on M2.", "And its TRL?"]


def test_too_many_lookups_end_with_an_answer(model, run):
    loops = [[("find_projects", {"query": "x"})]] * services.MAX_TOOL_ROUNDS
    seen = model(*loops, "Here is what I found.")
    reply = services.ask(run["head"], roles.HEAD, "Search everything")
    assert reply.content == "Here is what I found." and len(reply.tools_used) == services.MAX_TOOL_ROUNDS
    assert seen[-1]["tools"] is None  # the last turn may not call tools


@pytest.mark.parametrize(
    ("kind", "words"),
    [("quota", "usage limit"), ("auth", "not set up"), ("unavailable", "could not be reached")],
)
def test_model_failures_give_a_plain_message(model, run, kind, words):
    model(llm.LLMError(kind, "detail"))
    reply = services.ask(run["head"], roles.HEAD, "Anything due?")
    assert reply.failed and words in reply.content


def test_daily_limit_and_switch(model, run):
    config = AssistantSettings.current()
    config.student_daily_limit = 2
    config.save()
    model("One.", "Two.")
    services.ask(run["priya"], roles.STUDENT, "q1")
    services.ask(run["priya"], roles.STUDENT, "q2")
    with pytest.raises(ActionNotAllowed, match="daily limit"):
        services.ask(run["priya"], roles.STUDENT, "q3")
    config.enabled = False
    config.save()
    with pytest.raises(ActionNotAllowed, match="switched off"):
        services.ask(run["head"], roles.HEAD, "q")
    assert Message.objects.filter(role="user").count() == 2


def test_someone_elses_conversation_is_never_continued(model, run):
    model("Hello.")
    theirs = services.ask(run["kumar"], roles.MENTOR, "Hi").conversation
    seen = model("Hi Priya.")
    reply = services.ask(run["priya"], roles.STUDENT, "Hi", theirs)
    assert reply.conversation != theirs
    assert [m["content"] for m in seen[-1]["messages"][1:]] == ["Hi"]


def test_made_up_links_become_plain_text(model, run):
    real = f"/projects/{run['b1'].project.pk}/"
    model(
        [("find_projects", {"query": "Batch 1"})],
        f"See [Batch 1]({real}), [all](/projects/search/) and [BR-70](BR-70).",
    )
    reply = services.ask(run["head"], roles.HEAD, "Batch 1?")
    assert reply.content == f"See [Batch 1]({real}), all and BR-70."


def test_results_show_the_exact_working(run):
    from apps.assistant import tools

    release(run)
    out = tools.call(tools.Ctx(run["priya"], roles.STUDENT), "results", {"review_number": 1})
    working = out["reviews"][0]["students"][0]["scores"]["Reviewer"]["working"]
    assert working == (
        "M1 (Individual) 30/30 × 40% + M2 (Group) 30/30 × 60% = 30 of 30 → 30 ÷ 30 × 6 = 6.0 → rounded to 6"
    )
