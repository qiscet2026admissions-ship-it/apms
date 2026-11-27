"""Viewing a file in the browser: only safe types, sandboxed, same permission as Download."""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.core import roles
from apps.files import services


def _store(user, name, content, content_type):
    return services.store(SimpleUploadedFile(name, content, content_type=content_type), user, "review-files")


def test_a_pdf_opens_in_the_page_sandboxed(client, make_user, file_root):
    user = make_user(roles=[roles.STUDENT])
    record = _store(user, "Abstract.pdf", b"%PDF-1.4 hello", "application/pdf")
    client.force_login(user)
    response = client.get(reverse("files:view", args=[record.pk]))
    assert response.status_code == 200 and response["Content-Type"] == "application/pdf"
    assert response["Content-Disposition"].startswith("inline")
    assert response["X-Content-Type-Options"] == "nosniff" and response["X-Frame-Options"] == "SAMEORIGIN"


def test_images_and_text_open_sandboxed(client, make_user, file_root):
    user = make_user(roles=[roles.STUDENT])
    record = _store(user, "notes.txt", b"hello", "text/plain")
    client.force_login(user)
    response = client.get(reverse("files:view", args=[record.pk]))
    assert response["Content-Disposition"].startswith("inline") and "sandbox" in response["Content-Security-Policy"]


def test_other_types_still_download(client, make_user, file_root):
    user = make_user(roles=[roles.STUDENT])
    for name, kind in (("code.zip", "application/zip"), ("page.html", "text/html"), ("pic.svg", "image/svg+xml")):
        record = _store(user, name, b"x", kind)
        client.force_login(user)
        assert client.get(reverse("files:view", args=[record.pk]))["Content-Disposition"].startswith("attachment")


def test_viewing_needs_the_same_permission_as_downloading(client, make_user, file_root):
    owner, other = make_user(roles=[roles.STUDENT]), make_user(roles=[roles.MENTOR])
    record = _store(owner, "Abstract.pdf", b"%PDF-1.4", "application/pdf")
    client.force_login(other)
    assert client.get(reverse("files:view", args=[record.pk])).status_code == 403


def test_viewable_types():
    assert services.viewable("application/pdf") and services.viewable("image/png") and services.viewable("text/plain")
    assert not services.viewable("application/zip") and not services.viewable("image/svg+xml")
    assert not services.viewable("text/html") and not services.viewable("")
