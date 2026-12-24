"""What the in-app viewer is told about each kind of file, and who may ask."""

import io
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.core import roles
from apps.files import previews, services

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


@pytest.fixture
def store(file_root, make_user):
    user = make_user(roles=[roles.STUDENT])

    def _store(name, data, area="announcement-files", content_type="application/octet-stream"):
        return services.store(SimpleUploadedFile(name, data, content_type=content_type), user, area)

    _store.user = user
    return _store


def _zip(count, name="src/file{}.py"):
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w") as archive:
        archive.writestr("src/", "")
        for n in range(count):
            archive.writestr(name.format(n), "x" * n)
    return held.getvalue()


@pytest.mark.parametrize(
    ("name", "data", "kind"),
    [
        ("Report.PDF", b"%PDF-1.7 ...", "pdf"),
        ("photo.png", PNG, "image"),
        ("photo.jpg", b"\xff\xd8\xff\xe0 ...", "image"),
        ("photo.webp", b"RIFF1234WEBPVP8 ", "image"),
        ("main.py", b"print(1)", "text"),
        ("page.html", b"<script>alert(1)</script>", "text"),
        ("logo.svg", b"<svg onload='alert(1)'/>", "text"),
        ("code.zip", _zip(1), "zip"),
    ],
)
def test_the_extension_and_contents_pick_the_kind(store, name, data, kind):
    found = previews.describe(store(name, data))
    assert (found["state"], found["kind"]) == ("ready", kind)


@pytest.mark.parametrize("name", ["fake.pdf", "fake.png", "fake.zip", "fake.txt", "fake.docx", "fake.ppt"])
def test_contents_that_do_not_match_the_name_are_refused(store, name):
    assert previews.describe(store(name, b"MZ\0\0 a program")) == {"state": "failed", "message": previews.UNREADABLE}


def test_an_unknown_type_offers_no_preview(store):
    assert previews.describe(store("setup.exe", b"MZ"))["message"] == "This file type can't be previewed."


@pytest.mark.parametrize(
    ("data", "text"),
    [
        ("temperature 30°".encode(), "temperature 30°"),
        ("temperature 30°".encode("cp1252"), "temperature 30°"),
        ("temperature 30°".encode("utf-16"), "temperature 30°"),
        (b"\xef\xbb\xbfplain", "plain"),
        (b"", ""),
    ],
)
def test_text_is_readable_whatever_editor_saved_it(store, data, text):
    assert previews.describe(store("notes.txt", data))["text"] == text


def test_long_text_is_cut_between_characters(store):
    found = previews.describe(store("notes.txt", b"a" + "é".encode() * previews.TEXT_BYTES))
    assert found["cut"] and found["text"].endswith("é") and len(found["text"]) == previews.TEXT_BYTES // 2


def test_a_zip_lists_a_thousand_names_and_the_total(store):
    found = previews.describe(store("code.zip", _zip(1005)))
    assert len(found["entries"]) == 1000 and found["total"] == 1005
    assert found["entries"][3] == {"name": "src/file3.py", "size": 3}


def test_a_zip_with_an_enormous_list_is_not_read(store, monkeypatch):
    monkeypatch.setattr(previews, "ZIP_DIRECTORY_BYTES", 100)
    assert "too many files" in previews.describe(store("code.zip", _zip(10)))["message"]


def test_the_viewer_gets_an_address_and_the_real_type(client, store):
    record = store("photo.jpg", PNG, content_type="text/html")
    client.force_login(store.user)
    found = client.get(reverse("files:preview", args=[record.pk])).json()
    response = client.get(found["url"])
    assert response["Content-Type"] == "image/png" and response["X-Content-Type-Options"] == "nosniff"
    assert "no-store" in response["Cache-Control"]
    assert b"".join(response.streaming_content) == PNG


def test_only_people_who_may_download_can_preview(client, store, make_user):
    record = store("report.pdf", b"%PDF-1.7", area="final-submissions")
    client.force_login(make_user(roles=[roles.STUDENT]))
    for name in ("preview", "preview_content"):
        assert client.get(reverse(f"files:{name}", args=[record.pk])).status_code == 403
    client.logout()
    assert client.get(reverse("files:preview", args=[record.pk])).status_code == 302


def test_text_and_unknown_files_have_no_content_address(client, store):
    client.force_login(store.user)
    for name in ("page.html", "setup.exe", "report.docx"):
        record = store(name, b"<script>")
        assert client.get(reverse("files:preview_content", args=[record.pk])).status_code == 404
