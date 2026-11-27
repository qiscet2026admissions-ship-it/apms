"""Student photos: checks, who may change them, who may see them (spec 2026-10-09 §1)."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.academics import photos
from apps.core import roles
from apps.core.permissions import ActionNotAllowed

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def jpg(name="p.jpg", body=JPEG):
    return SimpleUploadedFile(name, body, content_type="image/jpeg")


def test_the_type_is_read_from_the_file_not_its_name():
    assert photos.is_photo(JPEG) == "image/jpeg" and photos.is_photo(PNG) == "image/png"
    assert photos.is_photo(b"%PDF-1.4") is None and photos.is_photo(b"<svg") is None


def test_photos_over_2_mb_or_not_images_are_refused(make_user, make_student, file_root):
    admin, student = make_user("A1", roles=[roles.ADMIN]), make_student("22CS001")
    with pytest.raises(ActionNotAllowed, match="2 MB"):
        photos.set_photo(admin, student, jpg(body=JPEG + b"0" * photos.MAX_BYTES), photos.ADMIN)
    with pytest.raises(ActionNotAllowed, match="JPEG or PNG"):
        photos.set_photo(admin, student, jpg("x.jpg", b"%PDF-1.4 not a photo"), photos.ADMIN)


def test_a_student_cannot_replace_an_admin_photo(make_user, make_student, file_root):
    admin, student = make_user("A1", roles=[roles.ADMIN]), make_student("22CS001")
    photos.set_photo(student.user, student, jpg(), photos.STUDENT)  # own photo first: allowed
    photos.set_photo(admin, student, jpg(), photos.ADMIN)
    student.refresh_from_db()
    assert student.photo_source == photos.ADMIN
    with pytest.raises(ActionNotAllowed, match="set by the Admin"):
        photos.set_photo(student.user, student, jpg(), photos.STUDENT)


def test_a_student_sets_only_their_own_photo(make_student, file_root):
    a, b = make_student("22CS001"), make_student("22CS002")
    with pytest.raises(ActionNotAllowed):
        photos.set_photo(a.user, b, jpg(), photos.STUDENT)


def test_the_students_mentor_removes_a_photo_others_cannot(section, batch, make_faculty, file_root):
    student = batch.members.first().enrollment.student
    photos.set_photo(student.user, student, jpg(), photos.STUDENT)
    other = make_faculty("EMP3009")
    with pytest.raises(ActionNotAllowed):
        photos.remove_photo(other.user, student)
    photos.remove_photo(batch.mentor_assignment.faculty.user, student)
    student.refresh_from_db()
    assert student.photo is None and student.photo_source == ""


def test_other_students_cannot_see_a_photo(section, batch, make_student, file_root):
    student = batch.members.first().enrollment.student
    photos.set_photo(student.user, student, jpg(), photos.STUDENT)
    student.refresh_from_db()
    outsider = make_student("22CS050")
    assert photos.may_view_photo(student.user, student.photo)
    assert photos.may_view_photo(batch.mentor_assignment.faculty.user, student.photo)
    assert not photos.may_view_photo(outsider.user, student.photo)


# ------------------------------------------------------------------ Task 2: Admin ZIP upload


def _zip(entries):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, body in entries:
            z.writestr(name, body)
    return SimpleUploadedFile("photos.zip", buf.getvalue(), content_type="application/zip")


def test_zip_matches_roll_numbers_and_reports_what_it_skipped(make_user, make_student, file_root):
    admin = make_user("A1", roles=[roles.ADMIN])
    a, b = make_student("22CS001"), make_student("22CS002")
    make_student("22CS003")  # exists, but its file is not a photo
    make_student("22CS004")  # exists, but its photo is too big
    photos.set_photo(b.user, b, jpg(), photos.STUDENT)  # b already has a photo: replaced
    report = photos.import_zip(
        admin,
        _zip(
            [
                ("22CS001.jpg", JPEG),
                ("22cs002.PNG", PNG),
                ("22CS999.jpg", JPEG),
                ("notes.txt", b"hi"),
                ("22CS003.jpeg", b"%PDF"),
                ("folder/22CS001.jpg", JPEG),
                ("22CS004.png", PNG + b"0" * photos.MAX_BYTES),
            ]
        ),
    )
    assert (report.added, report.replaced) == (1, 1)
    reasons = dict(report.skipped)
    assert reasons["22CS999.jpg"] == "no such Roll No"
    assert reasons["notes.txt"] == "not a JPEG or PNG photo"
    assert reasons["22CS003.jpeg"] == "not a JPEG or PNG photo"
    assert reasons["folder/22CS001.jpg"] == "inside a folder"
    assert reasons["22CS004.png"] == "over 2 MB"
    for s in (a, b):
        s.refresh_from_db()
        assert s.photo_source == photos.ADMIN


def test_only_the_admin_uploads_a_zip_and_it_must_be_a_zip(make_user, make_student, file_root):
    admin, student = make_user("A1", roles=[roles.ADMIN]), make_student("22CS001")
    with pytest.raises(ActionNotAllowed):
        photos.import_zip(student.user, _zip([("22CS001.jpg", JPEG)]))
    with pytest.raises(ActionNotAllowed, match="ZIP"):
        photos.import_zip(admin, SimpleUploadedFile("x.zip", b"not a zip", content_type="application/zip"))


def test_admin_photos_page(client, make_user, make_student, file_root):
    from django.urls import reverse

    admin = make_user("A1", roles=[roles.ADMIN])
    make_student("22CS001")
    client.force_login(admin)
    url = reverse("academics:photos")
    assert client.get(url).status_code == 200
    html = client.post(url, {"zip": _zip([("22CS001.jpg", JPEG), ("x.txt", b"")])}, follow=True).content.decode()
    assert "1 photo added" in html and "x.txt" in html and "not a JPEG or PNG photo" in html
    client.force_login(make_student("22CS002").user)
    assert client.get(url).status_code == 403


# ------------------------------------------------------------------ Task 3: the student's Profile


def test_a_student_adds_and_replaces_their_photo_on_the_profile(client, make_student, file_root):
    from django.urls import reverse

    student = make_student("22CS001")
    client.force_login(student.user)
    url = reverse("accounts:profile")
    assert "Upload photo" in client.get(url).content.decode()
    client.post(url, {"action": "photo", "photo": jpg()})
    student.refresh_from_db()
    assert student.photo_source == photos.STUDENT
    html = client.get(url).content.decode()
    assert "Replace photo" in html and reverse("files:view", args=[student.photo_id]) in html


def test_an_admin_photo_locks_the_profile_upload(client, make_user, make_student, file_root):
    from django.urls import reverse

    student = make_student("22CS001")
    photos.set_photo(make_user("A1", roles=[roles.ADMIN]), student, jpg(), photos.ADMIN)
    client.force_login(student.user)
    html = client.get(reverse("accounts:profile")).content.decode()
    assert "Your photo was set by the Admin." in html and 'name="photo"' not in html


def test_a_no_photo_thumbnail_stands_in_for_a_missing_photo():
    from types import SimpleNamespace as N

    from django.template.loader import render_to_string

    html = render_to_string("includes/student_avatar.html", {"s": N(photo_id=None, user=N(full_name="Aditi Rao"))})
    assert "student-avatar-none" in html and "ti-user" in html and 'title="No photo"' in html and "<img" not in html
    assert "data-photo-zoom data-none" in html and 'aria-label="Aditi Rao: no photo yet"' in html  # zooms


# ------------------------------------------------------------------ final review fixes


def _raw_zip_with_bad_entry():
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("22CS001.jpg", JPEG)
        z.writestr("22CS002.jpg", JPEG)
    data = bytearray(buf.getvalue())
    i = data.find(JPEG, data.find(b"22CS002.jpg"))  # corrupt the second file's bytes: CRC mismatch
    data[i + 10] ^= 0xFF
    return SimpleUploadedFile("photos.zip", bytes(data), content_type="application/zip")


def test_a_damaged_entry_is_reported_not_a_crash(make_user, make_student, file_root):
    admin = make_user("A1", roles=[roles.ADMIN])
    make_student("22CS001"), make_student("22CS002")
    report = photos.import_zip(admin, _raw_zip_with_bad_entry())
    assert report.added == 1 and dict(report.skipped)["22CS002.jpg"] == "could not be read"


def test_a_roll_no_twice_in_one_zip_is_used_once(make_user, make_student, file_root):
    admin = make_user("A1", roles=[roles.ADMIN])
    make_student("22CS001")
    report = photos.import_zip(admin, _zip([("22CS001.jpg", JPEG), ("22cs001.png", PNG)]))
    assert (report.added, report.replaced) == (1, 0) and dict(report.skipped)["22cs001.png"] == "Roll No repeated"


def test_stored_photos_are_named_by_their_real_type(make_user, make_student, file_root):
    student = make_student("22CS001")
    photos.set_photo(student.user, student, jpg("evil.html"), photos.STUDENT)
    student.refresh_from_db()
    assert student.photo.original_file_name == "photo.jpg" and student.photo.mime_type == "image/jpeg"


def test_the_audit_names_the_photo_file(make_student, file_root):
    from apps.audit.models import AuditLog

    student = make_student("22CS001")
    photos.set_photo(student.user, student, jpg(), photos.STUDENT)
    student.refresh_from_db()
    entry = AuditLog.objects.filter(action_code="student.photo").latest("pk")
    assert str(student.photo_id) in str(entry.new_value)


def test_mentor_removes_a_photo_from_the_evaluation_screen(client, review_world, file_root):
    from django.urls import reverse

    w = review_world
    student = w["b1"].members.first().enrollment.student
    photos.set_photo(student.user, student, jpg(), photos.STUDENT)
    mentor = w["b1"].mentor_assignment.faculty.user
    client.force_login(mentor)
    form_url = reverse("evaluations:form", args=[w["r1"].pk, w["b1"].pk, "mentor"])
    html = client.get(form_url).content.decode()
    remove_url = reverse("academics:photo_remove", args=[student.pk])
    assert remove_url in html
    response = client.post(remove_url, {"next": form_url})
    student.refresh_from_db()
    assert student.photo is None and response.url == form_url


def test_admin_removes_a_photo_by_roll_no(client, make_user, make_student, file_root):
    from django.urls import reverse

    admin, student = make_user("A1", roles=[roles.ADMIN]), make_student("22CS001")
    photos.set_photo(admin, student, jpg(), photos.ADMIN)
    client.force_login(admin)
    client.post(reverse("academics:photos"), {"action": "remove", "roll": "22cs001"})
    student.refresh_from_db()
    assert student.photo is None


def test_the_upload_report_survives_a_refresh_without_importing_again(client, make_user, make_student, file_root):
    from django.urls import reverse

    admin = make_user("A1", roles=[roles.ADMIN])
    make_student("22CS001")
    client.force_login(admin)
    response = client.post(reverse("academics:photos"), {"zip": _zip([("22CS001.jpg", JPEG)])})
    assert response.status_code == 302
    assert "1 photo added" in client.get(response.url).content.decode()


def test_a_photo_can_be_enlarged(make_student, file_root):
    from django.template.loader import render_to_string
    from django.urls import reverse

    student = make_student("22CS001")
    photos.set_photo(student.user, student, jpg(), photos.STUDENT)
    student.refresh_from_db()
    html = render_to_string("includes/student_avatar.html", {"s": student})
    assert "data-photo-zoom" in html and f'href="{reverse("files:view", args=[student.photo_id])}"' in html
    assert f'aria-label="Enlarge {student.user.full_name}' in html
