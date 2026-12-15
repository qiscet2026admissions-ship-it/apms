import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.feedback import services
from apps.feedback.models import Attachment, Report
from apps.files import services as files
from apps.files.models import FileRecord


def upload(name="Screen.png", content_type="image/png", content=b"image"):
    return SimpleUploadedFile(name, content, content_type=content_type)


@pytest.mark.parametrize(
    ("name", "mime"),
    [
        ("Screen.png", "image/png"),
        ("Screen.JPG", "image/jpeg"),
        ("Screen.jpeg", "image/jpeg"),
        ("Screen.webp", "image/webp"),
        ("Evidence.pdf", "application/pdf"),
        ("Different.pdf", "image/png"),
    ],
)
def test_allowed_attachments_are_downloadable_by_owner_and_admin(
    client, admin, submitter, make_user, make_report, file_root, name, mime
):
    report = make_report(submitter, uploads=[upload(name, mime)])
    file_record = report.attachments.get().file
    assert file_record.area == "feedback-files"
    assert file_record.mime_type == mime
    assert (file_root / file_record.storage_path).read_bytes() == b"image"
    url = reverse("files:download", args=[file_record.pk])
    client.force_login(submitter)
    response = client.get(url)
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == b"image"
    assert response["Content-Disposition"].startswith("attachment")
    for role in (roles.STUDENT, roles.HEAD, roles.MENTOR, roles.REVIEWER):
        client.force_login(make_user(roles=[role]))
        assert client.get(url).status_code == 403
    client.force_login(admin)
    assert client.get(url).status_code == 200


def test_multipart_upload_previews_webp_and_keeps_pdf_viewable(client, admin, submitter, file_root, settings):
    settings.APMS_FEEDBACK_ENABLED = True
    client.force_login(submitter)
    response = client.post(
        reverse("feedback:create"),
        {
            "kind": "BUG",
            "title": "Two uploads on a feedback report",
            "body": "A screenshot and document show the form before saving.",
            "files": [upload("Screen.webp", "image/webp"), upload("Evidence.pdf", "application/pdf")],
        },
    )
    report = Report.objects.get()
    assert response.url == reverse("feedback:detail", args=[report.pk])
    assert report.attachments.count() == 2
    webp = FileRecord.objects.get(mime_type="image/webp")
    pdf = FileRecord.objects.get(mime_type="application/pdf")
    client.force_login(admin)
    html = client.get(response.url).content
    webp_url = reverse("files:view", args=[webp.pk])
    assert f'<img src="{webp_url}"'.encode() in html
    assert reverse("files:view", args=[pdf.pk]).encode() in html
    view = client.get(webp_url)
    assert view["Content-Type"] == "image/webp"
    assert view["Content-Disposition"].startswith("inline")
    assert "sandbox" in view["Content-Security-Policy"]


def test_webp_in_other_areas_is_also_viewable(client, submitter, file_root):
    file_record = files.store(upload("Other.webp", "image/webp"), submitter, "review-files")
    client.force_login(submitter)
    view = client.get(reverse("files:view", args=[file_record.pk]))
    assert view.status_code == 200
    assert view["Content-Disposition"].startswith("inline")


@pytest.mark.parametrize(
    ("name", "mime", "size"),
    [
        ("attack.html", "text/html", 1),
        ("attack.exe", "application/pdf", 1),
        ("attack.png", "text/html", 1),
        ("large.png", "image/png", services.MAX_FILE_BYTES + 1),
    ],
)
def test_invalid_attachment_rejects_all_files_before_writing(submitter, make_report, file_root, name, mime, size):
    with pytest.raises(ActionNotAllowed):
        make_report(submitter, uploads=[upload(), upload(name, mime, b"x" * size)])
    assert not FileRecord.objects.exists()
    assert not Report.objects.exists()
    assert not file_root.exists()


def test_attachment_count_and_exact_size_limit(submitter, make_report, file_root):
    with pytest.raises(ActionNotAllowed, match="up to 3 files"):
        make_report(submitter, uploads=[upload(f"Screen{i}.png") for i in range(4)])
    assert not FileRecord.objects.exists()
    report = make_report(submitter, uploads=[upload(content=b"x" * services.MAX_FILE_BYTES), upload(), upload()])
    assert report.attachments.count() == 3


def test_create_failure_rolls_back_files(submitter, make_report, file_root, monkeypatch):
    def fail(*args, **kwargs):
        raise IntegrityError("Notification insert failed")

    monkeypatch.setattr(services, "notify", fail)
    with pytest.raises(IntegrityError, match="Notification insert failed"), transaction.atomic():
        make_report(submitter, uploads=[upload(), upload("Evidence.pdf", "application/pdf")])
    assert not FileRecord.objects.exists()
    assert not Attachment.objects.exists()
    assert not Report.objects.exists()
    assert not any(path.is_file() for path in file_root.rglob("*"))


def test_redact_discards_files_only_after_commit(
    client, admin, submitter, make_report, file_root, django_capture_on_commit_callbacks
):
    report = make_report(submitter, uploads=[upload()])
    record = report.attachments.get().file
    path = file_root / record.storage_path
    with django_capture_on_commit_callbacks(execute=True) as rolled_back:
        with pytest.raises(IntegrityError), transaction.atomic():
            services.redact(admin, report)
            assert path.is_file()
            raise IntegrityError("Rollback the scrub")
    assert not rolled_back
    assert report.attachments.filter(file=record).exists()
    assert path.is_file()

    with django_capture_on_commit_callbacks(execute=True) as committed:
        services.redact(admin, report)
        assert not report.attachments.exists()
        assert path.is_file()
    assert len(committed) == 1
    assert not FileRecord.objects.filter(pk=record.pk).exists()
    assert not path.exists()
    for user in (submitter, admin):
        client.force_login(user)
        for action in ("files:download", "files:view"):
            assert client.get(reverse(action, args=[record.pk])).status_code == 404
