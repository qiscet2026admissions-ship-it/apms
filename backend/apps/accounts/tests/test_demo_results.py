from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.academics.models import Student
from apps.accounts.models import User
from apps.batches import services as batches
from apps.batches.models import SectionOffering
from apps.evaluations.models import Evaluation
from apps.projects.deliverable_models import DeliverableSubmissionItem
from apps.projects.models import Project
from apps.results.models import ResultRelease
from apps.submissions.models import FinalFile


def _form_batches():
    mentor = User.objects.get(login_id="EMP1021F")
    offering = SectionOffering.objects.get()
    batches.sync_enrollments(offering)
    ids = list(offering.enrollments.order_by("student__roll_number").values_list("pk", flat=True))
    for number, chunk in enumerate((ids[:4], ids[4:9], ids[9:13], ids[13:]), start=1):
        batches.create_batch(mentor, offering, number, chunk, chunk[0])


@pytest.fixture
def demo_world(db, settings):
    settings.DEBUG = True
    call_command("create_demo_users", verbosity=0)
    call_command("create_demo_semester", verbosity=0)
    _form_batches()


def test_demo_results_completes_every_project(demo_world):
    call_command("create_demo_results", verbosity=0)
    assert ResultRelease.objects.count() == 3
    # Reviews 1 and 2: Mentor + Reviewer per Batch; Review 3: Reviewer only.
    assert Evaluation.objects.filter(status="SUBMITTED").count() == 4 * 2 + 4 * 2 + 4
    assert set(Project.objects.values_list("status", flat=True)) == {"COMPLETED"}
    assert all(p.title for p in Project.objects.all())
    statement = DeliverableSubmissionItem.objects.select_related("file").get(
        name="Problem statement", submission__progress__project__title="Resume Screening Assistant"
    )
    note = (Path(settings.PROTECTED_FILE_ROOT) / statement.file.storage_path).read_bytes()
    assert note.startswith(b"%PDF") and b"Northgate Talent Services" in note
    archive = FinalFile.objects.select_related("file").get(
        submission__project__title="Face-Recognition Attendance Kiosk", item__item_name="Source Code"
    )
    assert archive.file.original_file_name == "source-code.zip"
    assert (Path(settings.PROTECTED_FILE_ROOT) / archive.file.storage_path).read_bytes().startswith(b"PK")
    priya = Student.objects.get(roll_number="22CS041")
    assert priya.photo_source == "ADMIN"
    assert (Path(settings.PROTECTED_FILE_ROOT) / priya.photo.storage_path).read_bytes().startswith(b"\xff\xd8\xff")


def test_demo_results_runs_once(demo_world):
    call_command("create_demo_results", verbosity=0)
    with pytest.raises(CommandError):
        call_command("create_demo_results", verbosity=0)


def test_demo_results_refuses_without_debug(db, settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("create_demo_results")
