"""Chat panel endpoints, safe rendering, Admin settings and clean-up (D-08)."""

import datetime

from django.urls import reverse
from django.utils import timezone

from apps.assistant import services
from apps.assistant.models import AssistantSettings, Conversation, Message
from apps.assistant.render import answer_html
from apps.core import roles


def test_answers_render_safely():
    html = answer_html(
        "**9 of 10**\n- Mentor 4\n- Reviewer 5\n[Open](/projects/1/) [bad](javascript:alert(1)) "
        "[far](https://evil.example/) <script>x</script>"
    )
    assert "<strong>9 of 10</strong>" in html and "<li>Mentor 4</li>" in html
    assert '<a href="/projects/1/">Open</a>' in html
    assert 'href="javascript' not in html and 'href="https://evil' not in html
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_ask_and_reload_the_conversation(client, model, run):
    model([("my_tasks", {})], "Nothing is due. [Dashboard](/)")
    client.force_login(run["priya"])
    response = client.post(reverse("assistant:ask"), {"text": "Anything due?"})
    data = response.json()
    assert response.status_code == 200 and data["question"]["text"] == "Anything due?"
    assert "Nothing is due." in data["answer"]["html"] and data["remaining"] == 29
    again = client.get(reverse("assistant:conversation")).json()
    assert again["conversation"] == data["conversation"] and len(again["messages"]) == 2


def test_ask_errors_come_back_as_messages(client, model, run):
    client.force_login(run["priya"])
    assert client.post(reverse("assistant:ask"), {"text": "  "}).json()["error"] == "Type a question first."
    config = AssistantSettings.current()
    config.enabled = False
    config.save()
    response = client.post(reverse("assistant:ask"), {"text": "Hi"})
    assert response.status_code == 400 and "switched off" in response.json()["error"]


def test_feedback_only_on_own_answers(client, model, run):
    model("Hello.")
    reply = services.ask(run["kumar"], roles.MENTOR, "Hi")
    url = reverse("assistant:feedback", args=[reply.pk])
    client.force_login(run["priya"])
    assert client.post(url, {"value": "1"}).status_code == 404
    client.force_login(run["kumar"])
    assert client.post(url, {"value": "-1"}).json() == {"feedback": -1}
    reply.refresh_from_db()
    assert reply.feedback == -1


def test_button_only_when_configured_and_switched_on(client, run, settings):
    client.force_login(run["priya"])
    assert 'data-bs-target="#assistant"' in client.get("/").content.decode()
    settings.APMS_LLM_API_KEY = ""
    assert 'data-bs-target="#assistant"' not in client.get("/").content.decode()
    settings.APMS_LLM_API_KEY = "test-key"
    AssistantSettings.objects.update_or_create(pk=1, defaults={"enabled": False})
    assert 'data-bs-target="#assistant"' not in client.get("/").content.decode()


def test_admin_manages_and_sees_unhelpful_answers(client, model, run, make_user):
    model("Wrong answer.")
    reply = services.ask(run["priya"], roles.STUDENT, "Why 9?")
    Message.objects.filter(pk=reply.pk).update(feedback=-1)
    client.force_login(run["head"])
    assert client.get(reverse("assistant:manage")).status_code == 403  # Admin only
    admin = make_user("EMP0001", roles=[roles.ADMIN])
    client.force_login(admin)
    page = client.get(reverse("assistant:manage")).content.decode()
    assert "Why 9?" in page and "Wrong answer." in page
    client.post(reverse("assistant:manage"), {"student_daily_limit": 5, "faculty_daily_limit": 50})
    config = AssistantSettings.current()
    assert (config.enabled, config.student_daily_limit) == (False, 5)  # unchecked box switches it off


def test_old_conversations_are_removed(model, run):
    model("One.", "Two.")
    old = services.ask(run["priya"], roles.STUDENT, "Old question").conversation
    services.ask(run["kumar"], roles.MENTOR, "New question")
    Conversation.objects.filter(pk=old.pk).update(updated_at=timezone.now() - datetime.timedelta(days=31))
    assert services.remove_old_conversations() == 1
    assert list(Conversation.objects.values_list("user", flat=True)) == [run["kumar"].pk]
