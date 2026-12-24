"""Shared worlds for the Admin dashboard tests: import the fixtures you use (noqa: F401)."""

import datetime
import os

import pytest
from django.utils import timezone

from apps.academics.models import Student
from apps.accounts.models import User
from apps.batches import services
from apps.core import roles
from apps.projects.models import MilestoneProgress, ProblemSubmission
from apps.projects.tests.test_deliverable_review_fixes import _progress
from conftest import enrollment_ids


def signed_in(*users):
    User.objects.filter(pk__in=[u.pk for u in users]).update(last_login=timezone.now())


def make_batch(section, mentor, number, *rolls):
    ids = enrollment_ids(section["offering"], *rolls)
    return services.create_batch(section[mentor], section["offering"], number, ids, ids[0])


def deadline(batch, milestone=1, **ago):
    """That milestone of the Batch was due that long ago."""
    _progress(batch)  # makes the rows of all its milestones
    progress = batch.project.milestones.get(definition__sequence_no=milestone)
    MilestoneProgress.objects.filter(pk=progress.pk).update(
        effective_deadline=timezone.now() - datetime.timedelta(**ago)
    )
    return progress


def send_title(batch, days=0):
    """The Leader sent a project title to the Mentor that many days ago."""
    return ProblemSubmission.objects.create(
        project=batch.project,
        number=batch.project.problem_submissions.count() + 1,
        submitted_by=batch.leader.user,
        submitted_at=timezone.now() - datetime.timedelta(days=days),
    )


@pytest.fixture
def backup(monkeypatch, tmp_path):
    """backup(days) leaves one backup that old; none until called."""
    monkeypatch.setenv("APMS_BACKUP_ROOT", str(tmp_path))

    def _make(days):
        file = tmp_path / "apms-backup-20261201-010000.tar.gz"
        file.write_bytes(b"")
        made = (timezone.now() - datetime.timedelta(days=days)).timestamp()
        os.utime(file, (made, made))

    return _make


@pytest.fixture
def admin(make_user, backup):
    backup(1)
    return make_user("EMP0001", roles=[roles.ADMIN], full_name="Admin Office")


@pytest.fixture
def full(section):
    """Every student of IV CSE II in a Batch, waiting for Kumar and Menon to confirm; Section I left empty."""
    Student.objects.filter(roll_number="22CS091").update(status="INACTIVE")
    make_batch(section, "kumar", 1, "22CS001", "22CS002", "22CS003")
    make_batch(section, "menon", 2, "22CS004", "22CS005", "22CS006")
    return section
