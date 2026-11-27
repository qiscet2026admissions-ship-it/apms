"""Deadline reminders run by apms_tick (BR-290)."""

import datetime

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.batches import services as batches
from apps.core import roles
from apps.dashboard.tests.test_dashboards import enr, submit
from apps.evaluations import services as evals
from apps.notifications.models import Notification
from apps.reviews import scheduling
from apps.reviews.models import Review
from apps.submissions import services as final
from conftest import mark_published

NOW = timezone.now()


@pytest.fixture
def run(section, head, make_faculty, semester):
    """Batch 1 (Kumar) and Batch 2 (Menon); Review 1 published, Shah reviews both; deadline in 12 hours."""
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002", "22CS003"), enr(o, "22CS001")[0])
    b2 = batches.create_batch(section["menon"], o, 2, enr(o, "22CS004", "22CS005", "22CS006"), enr(o, "22CS004")[0])
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER])
    r1 = semester.reviews.get(number=1)
    Review.objects.filter(pk=r1.pk).update(
        mentor_score_max=4, reviewer_score_max=6, evaluation_deadline=NOW + datetime.timedelta(hours=12)
    )
    for b in (b1, b2):
        scheduling.assign_reviewer(head, r1, b, shah)
    mark_published(r1)
    return {"b1": b1, "b2": b2, "r1": r1, "shah": shah.user, **section, "head": head, "semester": semester}


def reminders(user, kind):
    return list(Notification.objects.filter(user=user, notification_type=kind).values_list("title", flat=True))


def test_evaluators_still_to_submit_are_reminded_once(run):
    submit(run["shah"], run["r1"], run["b1"], "REVIEWER")
    assert evals.send_evaluation_reminders(NOW) == 3  # Kumar, Menon, and Shah for Batch 2 only
    assert reminders(run["shah"], "evaluation.reminder") == [
        "Due tomorrow: Review 1 evaluation of Batch 2, IV Year · CSE · Section II"
    ]
    assert len(reminders(run["kumar"], "evaluation.reminder")) == 1
    assert evals.send_evaluation_reminders(NOW) == 0  # once per deadline


def test_no_reminder_too_early_or_after_the_deadline(run):
    assert evals.send_evaluation_reminders(NOW - datetime.timedelta(days=2)) == 0
    assert evals.send_evaluation_reminders(NOW + datetime.timedelta(days=1)) == 0


def test_a_new_deadline_gets_its_own_reminder(run):
    assert evals.send_evaluation_reminders(NOW) == 4
    Review.objects.filter(pk=run["r1"].pk).update(evaluation_deadline=NOW + datetime.timedelta(days=3))
    later = NOW + datetime.timedelta(days=2, hours=12)
    assert evals.send_evaluation_reminders(later) == 4


def test_final_submission_reminder_goes_to_batches_that_have_not_submitted(run, monkeypatch):
    monkeypatch.setattr(final, "opens_after", lambda project: None)  # final submission open
    semester = run["semester"]
    semester.final_submission_deadline = NOW + datetime.timedelta(hours=20)
    semester.save(update_fields=["final_submission_deadline"])
    from apps.submissions.models import FinalSubmission

    FinalSubmission.objects.create(project=run["b2"].project, status=FinalSubmission.Status.SUBMITTED)
    assert final.send_final_reminders(NOW) == 1  # Batch 1 only
    student = run["b1"].members.first().enrollment.student.user
    assert reminders(student, "final.reminder") == ["Due tomorrow: final submission for Batch 1"]
    assert final.send_final_reminders(NOW) == 0


def test_tick_runs_every_registered_job(run, capsys):
    call_command("apms_tick")
    out = capsys.readouterr().out
    for label in ("Batch formations locked", "Challenge reminders sent", "Evaluation reminders sent"):
        assert label in out
    assert "Final-submission reminders sent" in out
