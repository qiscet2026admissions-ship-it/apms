import pytest

from apps.audit.models import AuditLog
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification
from apps.questions import services
from apps.questions.models import Answer, Question, Revision, Tag, Vote


def _ask(actor, **overrides):
    fields = {
        "title": "MQTT client drops the session",
        "body": "The client reconnects, then the broker closes it after 30 seconds.",
        "tags": "mqtt, esp32",
        "author_role": roles.STUDENT,
    }
    return services.ask(actor, **(fields | overrides))


def test_tags_are_case_insensitive_and_limited(make_user):
    student = make_user("22CS041", roles=[roles.STUDENT], full_name="A. Rao")
    question = _ask(student, tags="MQTT, mqtt, ESP32")
    assert list(question.tags.order_by("name").values_list("name", flat=True)) == ["ESP32", "MQTT"]
    assert Tag.objects.count() == 2
    again = _ask(make_user("22CS042", roles=[roles.STUDENT]), tags="mqtt")
    assert list(again.tags.values_list("name", flat=True)) == ["MQTT"]

    with pytest.raises(ActionNotAllowed, match="at least one tag"):
        _ask(student, tags=" , ")
    with pytest.raises(ActionNotAllowed, match="at most 5"):
        _ask(student, tags="a, b, c, d, e, f")
    with pytest.raises(ActionNotAllowed, match="letters, numbers"):
        _ask(student, tags="---")


def test_vote_accept_and_edit_follow_the_author_rules(make_user):
    asker = make_user("22CS041", roles=[roles.STUDENT], full_name="A. Rao")
    peer = make_user("22CS042", roles=[roles.STUDENT], full_name="B. Iyer")
    admin = make_user("EMP0001", roles=[roles.ADMIN], full_name="Admin Office")
    question = _ask(asker)
    own = services.answer(asker, question, "Pin 4 was floating.", author_role=roles.STUDENT)
    other = services.answer(
        peer,
        question,
        "Set the keepalive to 60.\n\n```\nclient.keepalive = 60\n```",
        author_role=roles.STUDENT,
    )

    with pytest.raises(ActionNotAllowed, match="your own post"):
        services.vote(asker, question=question)
    with pytest.raises(ActionNotAllowed, match="your own post"):
        services.vote(peer, answer=other)
    assert services.vote(peer, question=question) is True
    assert services.vote(peer, question=question) is False
    assert not Vote.objects.filter(question=question).exists()
    assert services.vote(asker, answer=other) is True
    assert Vote.objects.filter(answer=other).count() == 1

    assert services.accept(asker, own).accepted_answer_id == own.pk
    assert services.accept(asker, other).accepted_answer_id == other.pk
    assert services.accept(asker, other).accepted_answer_id is None
    with pytest.raises(ActionNotAllowed, match="Only the asker"):
        services.accept(peer, own)
    with pytest.raises(ActionNotAllowed, match="Only the asker"):
        services.accept(admin, own)

    with pytest.raises(ActionNotAllowed, match="your own post"):
        services.edit_answer(peer, own, "Rewritten")
    with pytest.raises(ActionNotAllowed, match="your own post"):
        services.edit_question(admin, question, title="Hijacked", body="No", tags="mqtt")
    services.edit_answer(asker, own, own.body)
    assert not Revision.objects.exists()
    services.edit_question(asker, question, title="MQTT keepalive", body=question.body, tags="mqtt")
    revision = question.revisions.get()
    assert revision.title == "MQTT client drops the session"
    assert revision.tags == ["esp32", "mqtt"]
    question.refresh_from_db()
    assert question.title == "MQTT keepalive"
    assert list(question.tags.values_list("name", flat=True)) == ["mqtt"]


def test_a_new_answer_notifies_only_the_asker(make_user):
    asker = make_user("22CS041", roles=[roles.STUDENT], full_name="A. Rao")
    peer = make_user("22CS042", roles=[roles.STUDENT], full_name="B. Iyer")
    question = _ask(asker)
    services.answer(asker, question, "I found it.", author_role=roles.STUDENT)
    assert not Notification.objects.exists()
    reply = services.answer(peer, question, "Check the keepalive.", author_role=roles.STUDENT)
    note = Notification.objects.get()
    assert note.user == asker
    assert note.notification_type == "question.answer"
    assert note.link.endswith(f"#answer-{reply.pk}")
    services.vote(asker, answer=reply)
    services.accept(asker, reply)
    assert Notification.objects.count() == 1


@pytest.mark.parametrize("role", [roles.MENTOR, roles.HEAD, roles.ADMIN])
def test_staff_can_hard_delete_and_the_audit_keeps_the_body(make_user, role):
    asker = make_user("22CS041", roles=[roles.STUDENT], full_name="A. Rao")
    peer = make_user("22CS042", roles=[roles.STUDENT], full_name="B. Iyer")
    staff = make_user("EMP2001", roles=[role], full_name="Staff Member")
    question = _ask(asker, body="Paste of the other batch report")
    reply = services.answer(peer, question, "Here is a patched function.", author_role=roles.STUDENT)
    services.vote(staff if role != roles.ADMIN else peer, question=question)
    services.edit_answer(peer, reply, "Here is the patched loop.")
    services.delete_question(staff, question)

    assert not Question.objects.exists()
    assert not Answer.objects.exists()
    assert not Vote.objects.exists()
    assert not Revision.objects.exists()
    assert Notification.objects.filter(notification_type="question.answer").exists()
    assert not Notification.objects.exclude(notification_type="question.answer").exists()
    removed_question = AuditLog.objects.get(action_code="question.delete")
    removed_answer = AuditLog.objects.get(action_code="answer.delete")
    assert removed_question.user == staff
    assert removed_question.old_value["body"] == "Paste of the other batch report"
    assert removed_question.old_value["author_name"] == "A. Rao"
    assert removed_question.old_value["tags"] == ["esp32", "mqtt"]
    assert removed_answer.old_value["body"] == "Here is the patched loop."
    assert removed_answer.old_value["author_name"] == "B. Iyer"


@pytest.mark.parametrize("role", [roles.STUDENT, roles.REVIEWER])
def test_students_and_reviewers_cannot_delete_or_retag(make_user, role):
    asker = make_user("22CS041", roles=[roles.STUDENT])
    actor = make_user("U100", roles=[role])
    question = _ask(asker)
    tag = question.tags.get(key="mqtt")
    with pytest.raises(ActionNotAllowed):
        services.delete_question(actor, question)
    with pytest.raises(ActionNotAllowed):
        services.remove_tag(actor, tag)
    assert Question.objects.filter(pk=question.pk).exists()


def test_removing_a_sole_tag_asks_for_a_rename_and_a_merge_keeps_questions(make_user):
    asker = make_user("22CS041", roles=[roles.STUDENT])
    mentor = make_user("EMP2006", roles=[roles.MENTOR])
    question = _ask(asker, tags="mqtt")
    other = _ask(asker, title="Wi-Fi dropouts", body="The association fails after sleep.", tags="wifi")
    mqtt, wifi = Tag.objects.get(key="mqtt"), Tag.objects.get(key="wifi")

    with pytest.raises(ActionNotAllowed, match="Rename this tag"):
        services.remove_tag(mentor, mqtt)
    assert Tag.objects.filter(pk=mqtt.pk).exists()

    merged = services.rename_tag(mentor, mqtt, "wifi")
    assert merged == wifi
    assert not Tag.objects.filter(key="mqtt").exists()
    assert list(question.tags.values_list("key", flat=True)) == ["wifi"]
    assert list(other.tags.values_list("key", flat=True)) == ["wifi"]
    audit = AuditLog.objects.get(action_code="question.tag_rename")
    assert audit.old_value["name"] == "mqtt"
    assert audit.new_value["merged_into"] == wifi.pk

    services.ask(asker, title="Second radio", body="SPI fails at 8 MHz.", tags="mqtt, wifi", author_role=roles.STUDENT)
    spare = Tag.objects.get(key="mqtt")
    services.remove_tag(mentor, spare)
    assert not Tag.objects.filter(key="mqtt").exists()
    assert Question.objects.filter(title="Second radio").get().tags.filter(key="wifi").exists()
