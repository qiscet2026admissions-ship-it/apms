import hashlib

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import ProtectedError
from django.http import Http404

from apps.core import roles
from apps.files import services
from tests.support.models import Document, DocumentVersion


def upload(name="Final Report.PDF", content=b"%PDF-1.4 hello"):
    return SimpleUploadedFile(name, content, content_type="application/pdf")


def test_store_uses_generated_name_outside_web_root(make_user, file_root):
    user = make_user()
    record = services.store(upload(), user, "review-files")
    path = file_root / record.storage_path
    assert path.read_bytes() == b"%PDF-1.4 hello"
    assert record.original_file_name == "Final Report.PDF"
    assert record.stored_file_name.endswith(".pdf") and "Final" not in record.stored_file_name
    assert record.sha256 == hashlib.sha256(b"%PDF-1.4 hello").hexdigest()
    assert record.file_size_bytes == 14 and record.uploaded_by == user


def test_store_rejects_unknown_area(make_user, file_root):
    with pytest.raises(ValueError):
        services.store(upload(), make_user(), "public")


def test_paths_outside_root_are_never_served(make_user, file_root):
    record = services.store(upload(), make_user(), "review-files")
    record.storage_path = "../../etc/passwd"
    with pytest.raises(Http404):
        services.response(record)


def test_discard_deletes_unreferenced_file_only_after_path_validation(make_user, file_root):
    record = services.store(upload(), make_user(), "review-files")
    storage_path = record.storage_path
    path = file_root / storage_path
    file_id = record.pk
    record.storage_path = "../outside.pdf"
    with pytest.raises(ValueError, match="escapes the protected root"):
        services.discard(record)
    assert path.is_file()
    assert type(record).objects.filter(pk=file_id).exists()

    record.storage_path = storage_path
    services.discard(record)
    assert not path.exists()
    assert not type(record).objects.filter(pk=file_id).exists()


def test_discard_leaves_protected_file_in_place(make_user, file_root):
    user = make_user()
    record = services.store(upload(), user, "review-files")
    document = Document.objects.create(title="Report")
    services.add_version(DocumentVersion, "document", document, record, user)
    with pytest.raises(ProtectedError):
        services.discard(record)
    assert (file_root / record.storage_path).is_file()
    assert type(record).objects.filter(pk=record.pk).exists()


def test_uploader_can_download_own_file(client, make_user, file_root):
    user = make_user(roles=[roles.STUDENT])
    record = services.store(upload(), user, "review-files")
    client.force_login(user)
    response = client.get(f"/files/{record.pk}/")
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == b"%PDF-1.4 hello"
    assert 'filename="Final Report.PDF"' in response["Content-Disposition"]


def test_other_users_need_an_access_rule(client, make_user, file_root, monkeypatch):
    owner, mentor = make_user(roles=[roles.STUDENT]), make_user(roles=[roles.MENTOR])
    record = services.store(upload(), owner, "review-files")
    client.force_login(mentor)
    denied = client.get(f"/files/{record.pk}/")
    assert denied.status_code == 403
    assert "You cannot open this file." in denied.content.decode()  # not-allowed page with reason
    monkeypatch.setitem(services.access_rules, "review-files", lambda user, rec: user.has_role(roles.MENTOR))
    assert client.get(f"/files/{record.pk}/").status_code == 200


def test_signed_out_users_are_sent_to_sign_in(client, make_user, file_root):
    record = services.store(upload(), make_user(), "review-files")
    response = client.get(f"/files/{record.pk}/")
    assert response.status_code == 302 and "/login/" in response.url


def test_versions_are_numbered_per_owner(make_user, file_root):
    user = make_user()
    slides, report = Document.objects.create(title="Slides"), Document.objects.create(title="Report")

    def new_version(doc, name):
        record = services.store(upload(name), user, "review-files")
        return services.add_version(DocumentVersion, "document", doc, record, user)

    v1, v2, r1 = new_version(slides, "s1.pptx"), new_version(slides, "s2.pptx"), new_version(report, "r.pdf")
    assert (v1.version_no, v2.version_no, r1.version_no) == (1, 2, 1)
    assert [v.file.original_file_name for v in slides.versions.all()] == ["s2.pptx", "s1.pptx"]
