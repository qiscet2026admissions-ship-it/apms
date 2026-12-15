from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from pytest_django.asserts import assertContains, assertRedirects

from apps.audit.models import AuditLog
from apps.core import roles
from apps.core.navigation import menu_for
from apps.help import services
from apps.help.models import Article


def _use(client, user, role):
    client.force_login(user)
    session = client.session
    session["active_role"] = role
    session.save()


def test_help_is_on_every_role_menu():
    url = reverse("help:list")
    groups = {
        roles.ADMIN: "System",
        roles.HEAD: "Share",
        roles.MENTOR: "Explore",
        roles.REVIEWER: "Explore",
        roles.STUDENT: "",
    }
    for role, group in groups.items():
        entry = next(entry for entry in menu_for(role, url) if entry["href"] == url)
        assert entry["label"] == "Help"
        assert entry["group"] == group and not entry["quiet"] and entry["current"] == "page"


def test_a_reader_sees_published_articles_for_the_role_in_use(client, make_user):
    head = make_user("EMP1001", roles=[roles.HEAD], full_name="Head")
    mentor_article = services.save_article(
        head,
        None,
        title="How a mentor records a project hour",
        body="Open the batch and choose Progress.",
        position="2",
        for_everyone=False,
        selected_roles=[roles.MENTOR],
    )
    student_article = services.save_article(
        head,
        None,
        title="How a student reads the progress log",
        body="Open your project. See https://example.com/guide.",
        position="1",
        for_everyone=False,
        selected_roles=[roles.STUDENT],
    )
    services.publish(head, student_article)
    both = make_user("22CS041", roles=[roles.STUDENT, roles.MENTOR])
    _use(client, both, roles.STUDENT)
    page = client.get(reverse("help:list"))
    assertContains(page, student_article.title)
    assert student_article.title in page.content.decode()
    body = page.content.decode()
    assert mentor_article.title not in body
    assert client.get(reverse("help:detail", args=[mentor_article.pk])).status_code == 404
    detail = client.get(reverse("help:detail", args=[student_article.pk]))
    assertContains(detail, 'href="https://example.com/guide"')
    _use(client, both, roles.MENTOR)
    mentor_list = client.get(reverse("help:list")).content.decode()
    assert mentor_article.title not in mentor_list  # still a draft
    services.publish(head, mentor_article)
    mentor_list = client.get(reverse("help:list")).content.decode()
    assert mentor_article.title in mentor_list and student_article.title not in mentor_list
    _use(client, head, roles.HEAD)
    everything = client.get(reverse("help:list")).content.decode()
    assert student_article.title in everything and mentor_article.title in everything
    assert everything.index(student_article.title) < everything.index(mentor_article.title)


def test_hiding_removes_the_article_and_a_file_follows_the_same_rule(client, make_user, file_root):
    head = make_user("EMP1001", roles=[roles.HEAD])
    student = make_user("22CS041", roles=[roles.STUDENT])
    upload = SimpleUploadedFile("steps.pdf", b"steps", content_type="application/pdf")
    article = services.save_article(
        head,
        None,
        title="Submit the final report",
        body="Use the file.",
        position="",
        for_everyone=False,
        selected_roles=[roles.STUDENT],
        upload=upload,
    )
    services.publish(head, article)
    _use(client, student, roles.STUDENT)
    downloaded = client.get(reverse("help:file", args=[article.pk]))
    assert b"".join(downloaded.streaming_content) == b"steps"
    services.hide(head, article)
    assert client.get(reverse("help:detail", args=[article.pk])).status_code == 404
    assert client.get(reverse("help:file", args=[article.pk])).status_code == 404
    assert AuditLog.objects.filter(action_code="help.publish").exists()
    assert AuditLog.objects.filter(action_code="help.hide").exists()
    _use(client, head, roles.HEAD)
    again = client.post(reverse("help:publish", args=[article.pk]))
    assertRedirects(again, reverse("help:edit", args=[article.pk]))
    assert Article.objects.get(pk=article.pk).status == Article.Status.PUBLISHED


def test_a_student_cannot_manage_articles(client, make_user):
    student = make_user("22CS041", roles=[roles.STUDENT])
    _use(client, student, roles.STUDENT)
    assert client.get(reverse("help:manage")).status_code == 403
    assert client.get(reverse("help:new")).status_code == 403
