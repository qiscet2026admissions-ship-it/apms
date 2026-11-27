import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.academics.models import Student
from apps.achievements.forms import AchievementForm
from apps.achievements.models import Achievement

pytestmark = pytest.mark.django_db

K = Achievement.Kind


def _post(**extra):
    data = {
        "kind": K.OTHER,
        "title": "Hackathon",
        "description": "Won a prize",
        "achieved_on": "2026-09-01",
        "proof_url": "https://x.org/p",
    }
    data.update(extra)
    return data


def _form(student, data, project=None, **kwargs):
    return AchievementForm(data, student=student, project=project, **kwargs)


@pytest.mark.parametrize(
    "kind, fields, post",
    [
        (K.COMPETITION, ["organiser", "level", "result"], {}),
        (K.PAPER, ["authors", "venue", "venue_type", "indexing"], {}),
        (K.PATENT, ["inventors", "application_number", "patent_office", "patent_status"], {}),
        (K.OTHER, ["description"], {"description": ""}),
    ],
)
def test_each_kind_requires_its_fields(section, kind, fields, post):
    student = Student.objects.get(roll_number="22CS005")
    form = _form(student, _post(kind=kind, **post))
    assert not form.is_valid()
    label = Achievement.Kind(kind).label
    for field in fields:
        assert form.errors[field] == [f"Required for a {label}."]


def test_valid_competition_passes_straight_to_the_service(section, batch):
    student = Student.objects.get(roll_number="22CS001")
    post = _post(kind=K.COMPETITION, organiser="IEEE", level="STATE", result="WINNER", students=[student.pk])
    form = _form(student, post, project=batch.project)
    assert form.is_valid(), form.errors
    data = dict(form.cleaned_data)
    students = data.pop("students")
    data.pop("proof")
    assert data["organiser"] == "IEEE"
    assert list(students) == [student]


def test_proof_file_or_link_is_required(section):
    student = Student.objects.get(roll_number="22CS005")
    form = _form(student, _post(proof_url=""))
    assert not form.is_valid()
    assert form.non_field_errors() == ["Add a proof file or a link."]
    upload = SimpleUploadedFile("p.pdf", b"%PDF-1.4", content_type="application/pdf")
    form = AchievementForm(_post(proof_url=""), {"proof": upload}, student=student, project=None)
    assert form.is_valid(), form.errors


def test_existing_proof_file_counts_on_edit(section):
    student = Student.objects.get(roll_number="22CS005")
    form = _form(student, _post(proof_url=""), instance=Achievement())
    assert not form.is_valid()
    assert form.non_field_errors() == ["Add a proof file or a link."]
    form = _form(student, _post(proof_url=""), instance=Achievement(proof_file_id=1))
    assert form.is_valid(), form.errors


def test_future_date_is_refused(section):
    student = Student.objects.get(roll_number="22CS005")
    tomorrow = timezone.localdate() + datetime.timedelta(days=1)
    form = _form(student, _post(achieved_on=tomorrow.isoformat()))
    assert not form.is_valid()
    assert form.errors["achieved_on"] == ["The date cannot be in the future."]


def test_forged_student_outside_the_batch_is_refused(section, batch):
    student = Student.objects.get(roll_number="22CS001")
    outsider = Student.objects.get(roll_number="22CS005")
    form = _form(student, _post(students=[student.pk, outsider.pk]), project=batch.project)
    assert not form.is_valid()
    assert "students" in form.errors


def test_submitter_is_always_credited(section, batch):
    student = Student.objects.get(roll_number="22CS001")
    mate = Student.objects.get(roll_number="22CS002")
    form = _form(student, _post(students=[mate.pk]), project=batch.project)
    assert form.is_valid(), form.errors
    assert set(form.cleaned_data["students"]) == {student, mate}


def test_personal_entry_is_fixed_to_the_submitter(section):
    student = Student.objects.get(roll_number="22CS005")
    other = Student.objects.get(roll_number="22CS001")
    form = _form(student, _post(students=[other.pk]))
    assert form.is_valid(), form.errors
    assert list(form.cleaned_data["students"]) == [student]


def test_fields_of_other_kinds_are_cleared(section):
    student = Student.objects.get(roll_number="22CS005")
    post = _post(
        kind=K.COMPETITION,
        organiser="IEEE",
        level="STATE",
        result="WINNER",
        authors="A. B",
        venue="Conf",
        venue_type="JOURNAL",
        indexing="SCI",
        identifier="10.1/x",
        inventors="C. D",
        application_number="IN-1",
        patent_office="INDIA",
        patent_status="FILED",
        filed_on="2026-01-01",
    )
    form = _form(student, post)
    assert form.is_valid(), form.errors
    data = form.cleaned_data
    assert data["organiser"] == "IEEE"
    for name in ("authors", "venue", "venue_type", "indexing", "identifier", "inventors"):
        assert data[name] == ""
    for name in ("application_number", "patent_office", "patent_status"):
        assert data[name] == ""
    assert data["filed_on"] is None
