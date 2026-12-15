import pytest
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects

from apps.audit.models import AuditLog
from apps.core import roles
from apps.core.navigation import menu_for
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification
from apps.projects import services as projects
from apps.projects.models import DiscussionPost, Project
from apps.questions import services
from apps.questions.models import Question


def _student(section, roll):
    return next(student for student in section["students"] if student.roll_number == roll).user


def test_signed_out_user_is_sent_to_login(client):
    response = client.get(reverse("questions:list"))
    assert response.status_code == 302
    assert reverse("accounts:login") in response.url


def test_questions_menu_is_on_every_role():
    url = reverse("questions:list")
    groups = {
        roles.ADMIN: "Records",
        roles.HEAD: "Share",
        roles.MENTOR: "Explore",
        roles.REVIEWER: "Explore",
        roles.STUDENT: "",
    }
    for role, group in groups.items():
        entry = next(entry for entry in menu_for(role, url) if entry["href"] == url)
        assert entry["label"] == "Questions" and entry["group"] == group and entry["current"] == "page"


def test_ask_answer_vote_accept_and_search_round_trip(client, make_user):
    asker = make_user("22CS041", roles=[roles.STUDENT], full_name="A. Rao")
    peer = make_user("22CS042", roles=[roles.STUDENT], full_name="B. Iyer")
    client.force_login(asker)
    posted = client.post(
        reverse("questions:ask"),
        {
            "title": "MQTT client drops the session",
            "body": "See <script>alert(1)</script>\n\n```\nprint('hi')\n```\n\n[docs](https://example.com/mqtt)",
            "tags": "mqtt, esp32",
        },
    )
    question = Question.objects.get()
    detail = reverse("questions:detail", args=[question.pk])
    assertRedirects(posted, detail)
    page = client.get(detail)
    assertContains(page, "A. Rao")
    assertContains(page, "Student")
    assertContains(page, "&lt;script&gt;")
    assertNotContains(page, "<script>alert")
    assertContains(page, 'href="https://example.com/mqtt"')
    assertContains(page, 'class="q-code"')
    assert question.author_role == roles.STUDENT

    empty = client.post(reverse("questions:answer", args=[question.pk]), {"body": "  "})
    assertContains(empty, "Write an answer first.")
    assert question.answers.count() == 0

    client.force_login(peer)
    answered = client.post(
        reverse("questions:answer", args=[question.pk]),
        {"body": "Set the keepalive.\n\n```\nclient.keepalive = 60\n```"},
    )
    reply = question.answers.get()
    assertRedirects(answered, f"{detail}#answer-{reply.pk}")
    note = Notification.objects.get()
    assert note.user == asker and note.notification_type == "question.answer"
    assert client.get(note.link.split("#")[0]).status_code == 200

    voted = client.post(reverse("questions:vote", args=[question.pk]))
    assertRedirects(voted, f"{detail}#question")
    own = client.post(reverse("questions:vote_answer", args=[question.pk, reply.pk]))
    assert own.status_code == 403

    client.force_login(asker)
    accepted = client.post(reverse("questions:accept", args=[question.pk, reply.pk]))
    assertRedirects(accepted, f"{detail}#answer-{reply.pk}")
    question.refresh_from_db()
    assert question.accepted_answer_id == reply.pk
    cleared = client.post(reverse("questions:accept", args=[question.pk, reply.pk]))
    assertRedirects(cleared, f"{detail}#answer-{reply.pk}")
    question.refresh_from_db()
    assert question.accepted_answer_id is None
    client.post(reverse("questions:accept", args=[question.pk, reply.pk]))

    services.answer(asker, question, "A second note, with no keepalive.", author_role=roles.STUDENT)
    found = client.get(reverse("questions:list"), {"q": "keepalive"})
    assertContains(found, question.title)
    assertContains(found, "Accepted answer")
    assert found.context["page"].object_list[0].answer_count == 2
    assert found.context["page"].object_list[0].vote_count == 1
    by_tag = client.get(reverse("questions:list"), {"tag": "MQTT"})
    assertContains(by_tag, question.title)
    assertNotContains(client.get(reverse("questions:list"), {"q": "rubric"}), question.title)


def test_edit_keeps_history_and_orders_the_accepted_answer_first(client, make_user):
    asker = make_user("22CS041", roles=[roles.STUDENT], full_name="A. Rao")
    peer = make_user("22CS042", roles=[roles.STUDENT], full_name="B. Iyer")
    question = services.ask(
        asker,
        title="SPI noise",
        body="The trace rings.",
        tags="spi",
        author_role=roles.STUDENT,
    )
    weak = services.answer(peer, question, "Add a series resistor.", author_role=roles.STUDENT)
    strong = services.answer(asker, question, "Scope shot showed a missing ground.", author_role=roles.STUDENT)
    services.vote(asker, answer=weak)
    services.accept(asker, strong)
    client.force_login(asker)
    detail = reverse("questions:detail", args=[question.pk])
    page = client.get(detail)
    assert [item.pk for item in page.context["answers"]] == [strong.pk, weak.pk]
    edited = client.post(
        reverse("questions:edit", args=[question.pk]),
        {"title": "SPI ringing", "body": "The clock trace rings.", "tags": "spi, ground"},
    )
    assertRedirects(edited, detail)
    page = client.get(detail)
    assertContains(page, "Previous versions")
    assertContains(page, "The trace rings.")
    assertContains(page, "SPI noise")
    client.force_login(peer)
    hijack = client.post(
        reverse("questions:edit", args=[question.pk]), {"title": "No", "body": "No", "tags": "spi"}
    )
    assert hijack.status_code == 403


def test_student_searches_the_board_and_still_cannot_open_another_batch(client, section, batch):
    asker = _student(section, "22CS001")
    other = _student(section, "22CS004")
    services.ask(asker, title="MQTT client drops", body="Reconnect fails.", tags="mqtt", author_role=roles.STUDENT)
    project_url = reverse("projects:detail", args=[batch.project.pk])
    client.force_login(other)
    found = client.get(reverse("questions:list"), {"q": "MQTT"})
    assertContains(found, "MQTT client drops")
    question = Question.objects.get()
    page = client.get(reverse("questions:detail", args=[question.pk]))
    assertContains(page, "Reconnect fails.")
    assertNotContains(page, project_url)
    denied = client.get(project_url)
    assertContains(denied, "You cannot open this project.", status_code=403)


def test_completed_semester_still_takes_a_question_and_discussion_stays_immutable(section, batch):
    from apps.years.models import SemesterProject

    post = projects.post_message(section["kumar"], batch.project, "Slides are in")
    SemesterProject.objects.filter(pk=batch.offering.semester_id).update(status="COMPLETED")
    fresh = Project.objects.get(pk=batch.project.pk)
    with pytest.raises(ActionNotAllowed, match="read-only"):
        projects.post_message(section["kumar"], fresh, "Too late")
    with pytest.raises(ValueError):
        post.save()
    services.ask(
        _student(section, "22CS001"),
        title="Still open",
        body="The broker is down.",
        tags="mqtt",
        author_role=roles.STUDENT,
    )
    assert Question.objects.filter(title="Still open").exists()
    assert DiscussionPost.objects.count() == 1


def test_mentor_deletes_from_the_page_and_a_reviewer_cannot(client, make_user):
    asker = make_user("22CS041", roles=[roles.STUDENT], full_name="A. Rao")
    question = services.ask(
        asker, title="UART garble", body="Bytes arrive shifted.", tags="uart", author_role=roles.STUDENT
    )
    reply = services.answer(asker, question, "Wrong baud.", author_role=roles.STUDENT)
    detail = reverse("questions:detail", args=[question.pk])
    reviewer = make_user("EMP1102", roles=[roles.REVIEWER])
    client.force_login(reviewer)
    assert client.post(reverse("questions:delete", args=[question.pk])).status_code == 403
    assert client.get(detail).status_code == 200

    mentor = make_user("EMP2006", roles=[roles.MENTOR], full_name="K. Menon")
    client.force_login(mentor)
    removed = client.post(reverse("questions:delete_answer", args=[question.pk, reply.pk]))
    assertRedirects(removed, f"{detail}#question")
    assert not question.answers.exists()
    assert AuditLog.objects.get(action_code="answer.delete").old_value["body"] == "Wrong baud."
    assert not Notification.objects.exclude(notification_type="question.answer").exists()
    gone = client.post(reverse("questions:delete", args=[question.pk]))
    assertRedirects(gone, reverse("questions:list"))
    assert client.get(detail).status_code == 404
    assert AuditLog.objects.get(action_code="question.delete").old_value["title"] == "UART garble"


def test_tag_remove_is_refused_when_it_would_empty_a_question(client, make_user):
    asker = make_user("22CS041", roles=[roles.STUDENT])
    question = services.ask(asker, title="I2C hang", body="The bus stays low.", tags="i2c", author_role=roles.STUDENT)
    tag = question.tags.get()
    mentor = make_user("EMP2006", roles=[roles.MENTOR])
    client.force_login(mentor)
    response = client.post(reverse("questions:remove_tag", args=[tag.pk]), follow=True)
    assertRedirects(response, reverse("questions:tags"))
    assertContains(response, "Rename this tag onto another tag.")
    assert question.tags.filter(pk=tag.pk).exists()
    renamed = client.post(reverse("questions:rename_tag", args=[tag.pk]), {"name": "i2c-bus"})
    assertRedirects(renamed, reverse("questions:tags"))
    tag.refresh_from_db()
    assert tag.key == "i2c-bus"
