"""Adaptive priorities and targeted reminders (Mentor and Head dashboard plan, phase 4)."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import roles
from apps.dashboard.tests.test_dashboards import page, run  # noqa: F401  (fixture)
from apps.notifications import reminders
from apps.notifications.models import Notification, ReminderHistory
from apps.projects import deliverables
from apps.projects.models import MilestoneProgress
from apps.projects.tests.test_deliverable_review_fixes import _progress, _requirement, _submit

pytestmark = pytest.mark.usefixtures("file_root")


def _student(batch):
    return batch.members.select_related("enrollment__student__user").first().enrollment.student.user


def _waiting(run, days=4):
    """Batch 1's M1 submitted and waiting on Kumar for ``days`` days."""
    b1 = run["b1"]
    progress, _, submission = _submit(b1, _student(b1))
    type(submission).objects.filter(pk=submission.pk).update(
        submitted_at=timezone.now() - datetime.timedelta(days=days)
    )
    return progress, submission


# ----------------------------------------------------------------- the 24-hour rule


def test_one_delivery_per_recipient_and_task_in_24_hours(run):  # noqa: F811
    kumar, now = run["kumar"], timezone.now()
    key = reminders.decision_key(41)
    assert reminders.deliver(kumar, key, "t", "First", now=now)
    assert not reminders.deliver(kumar, key, "t", "Again", now=now)  # the same moment, e.g. a double click
    assert not reminders.deliver(kumar, key, "t", "Late", now=now + datetime.timedelta(hours=23, minutes=59))
    assert reminders.deliver(kumar, key, "t", "Next day", now=now + datetime.timedelta(hours=24))
    assert reminders.deliver(kumar, reminders.decision_key(42), "t", "New version", now=now)  # its own history
    assert reminders.deliver(run["menon"], key, "t", "Other recipient", now=now)
    assert Notification.objects.filter(user=kumar, notification_type="t").count() == 3


def test_clearing_the_inbox_does_not_reset_the_limit(run):  # noqa: F811
    from apps.notifications.services import clear_all

    kumar = run["kumar"]
    assert reminders.deliver(kumar, "decision:7", "t", "First")
    clear_all(kumar)
    assert not reminders.deliver(kumar, "decision:7", "t", "Again")
    assert ReminderHistory.objects.get(recipient=kumar, task_key="decision:7").sends == 1


@pytest.mark.parametrize("manual_first", [True, False])
def test_manual_and_scheduled_share_the_window_and_escalation_is_independent(run, head, manual_first):  # noqa: F811
    progress, submission = _waiting(run, days=8)
    key = reminders.decision_key(submission.pk)
    if manual_first:
        assert reminders.deliver(run["kumar"], key, "reminder.mentor", "Manual")
        deliverables.send_deliverable_reminders()
    else:
        deliverables.send_deliverable_reminders()
        assert not reminders.deliver(run["kumar"], key, "reminder.mentor", "Manual")  # inside the window
    reminded = Notification.objects.filter(
        user=run["kumar"], notification_type__in=["reminder.mentor", "deliverable.waiting"]
    )
    assert reminded.count() == 1
    # The seven-day escalation reaches the Head whatever the Mentor was sent.
    assert Notification.objects.filter(user=head, notification_type="deliverable.escalated").count() == 1


# ----------------------------------------------------------------- Head → Mentors


def test_head_preview_sends_nothing_then_confirm_reports(client, run):  # noqa: F811
    _progress_, submission = _waiting(run)
    page(client, run["head"], roles.HEAD)
    url = reverse("dashboard:remind")
    kumar = run["kumar"].faculty.pk
    preview = client.get(url, {"mentor": [kumar]})
    assert Notification.objects.filter(notification_type="reminder.mentor").count() == 0
    plan = preview.context["plan"]
    tokens = [p.token for p in plan if not p.duplicate]
    assert tokens == [f"{run['kumar'].pk}|{reminders.decision_key(submission.pk)}"]
    done = client.post(url, {"mentor": [kumar], "task": tokens + [f"{run['kumar'].pk}|decision:999999"]})
    assert [len(done.context[k]) for k in ("sent", "skipped", "gone")] == [1, 0, 1]
    assert Notification.objects.filter(user=run["kumar"], notification_type="reminder.mentor").count() == 1
    again = client.post(url, {"mentor": [kumar], "task": tokens})
    assert [len(again.context[k]) for k in ("sent", "skipped", "gone")] == [0, 1, 0]
    assert client.get(url, {"mentor": [kumar]}).context["plan"][0].duplicate  # the preview shows the exclusion
    # The reminder leaves the decision open.
    assert deliverables.is_awaiting(type(submission).objects.get(pk=submission.pk))


def test_a_resolved_task_is_rechecked_before_delivery(client, run):  # noqa: F811
    progress, submission = _waiting(run)
    page(client, run["head"], roles.HEAD)
    url = reverse("dashboard:remind")
    kumar = run["kumar"].faculty.pk
    tokens = [p.token for p in client.get(url, {"mentor": [kumar]}).context["plan"]]
    MilestoneProgress.objects.filter(pk=progress.pk).update(status=MilestoneProgress.Status.APPROVED)
    done = client.post(url, {"mentor": [kumar], "task": tokens})
    assert [len(done.context[k]) for k in ("sent", "gone")] == [0, 1]


def test_only_the_selected_mentors_are_reached(client, run):  # noqa: F811
    _waiting(run)
    page(client, run["head"], roles.HEAD)
    plan = client.get(reverse("dashboard:remind"), {"mentor": [run["menon"].faculty.pk]}).context["plan"]
    assert all(p.recipient != run["kumar"] for p in plan)


# ----------------------------------------------------------------- Mentor → Batches


def test_mentor_reminds_only_own_batches(client, run):  # noqa: F811
    for batch in (run["b1"], run["b2"]):
        progress = _progress(batch)
        if not progress.definition.requirements.exists():
            _requirement(progress.definition)
        MilestoneProgress.objects.filter(pk=progress.pk).update(
            effective_deadline=timezone.now() - datetime.timedelta(days=1)
        )
    page(client, run["kumar"], roles.MENTOR)
    url = reverse("dashboard:remind")
    preview = client.get(url, {"batch": [run["b1"].project.pk, run["b2"].project.pk]})
    recipients = {p.recipient.pk for p in preview.context["plan"]}
    members = {m.enrollment.student.user.pk for m in run["b1"].members.select_related("enrollment__student")}
    assert recipients == members  # Menon's Batch 2 is not Kumar's to remind
    done = client.post(url, {"batch": [run["b1"].project.pk], "task": [p.token for p in preview.context["plan"]]})
    assert len(done.context["sent"]) == len(members)
    assert Notification.objects.filter(notification_type="reminder.batch").count() == len(members)


def test_the_mentor_dashboard_offers_remind_for_overdue_batches(client, run):  # noqa: F811
    progress = _progress(run["b1"])
    _requirement(progress.definition)
    MilestoneProgress.objects.filter(pk=progress.pk).update(
        effective_deadline=timezone.now() - datetime.timedelta(days=1)
    )
    html = page(client, run["kumar"], roles.MENTOR).content.decode()
    assert f'name="batch" value="{run["b1"].project.pk}" form="remind-batches"' in html
    assert ">Overdue</span>" in html


def test_reviewers_and_students_cannot_remind(client, run):  # noqa: F811
    page(client, run["shah"], roles.REVIEWER)
    assert client.get(reverse("dashboard:remind")).status_code == 404


# ----------------------------------------------------------------- adaptive priorities


def test_review_day_promotes_that_days_evaluation(run, monkeypatch):  # noqa: F811
    from apps.core import updates
    from apps.reviews.models import ReviewSession

    session = ReviewSession.objects.filter(review=run["r1"], batches=run["b1"]).first()
    if session is None:
        pytest.skip("fixture has no session for Batch 1")
    now = timezone.now()
    ReviewSession.objects.filter(pk=session.pk).update(
        date=timezone.localdate(now), start_time=datetime.time(0, 0), end_time=datetime.time(23, 59)
    )
    tasks = updates.tasks(run["kumar"], roles.MENTOR)
    evaluation = next(t for t in tasks if "evaluation" in t["title"])
    assert evaluation["today"] and updates.urgency(evaluation, now) == 2
    # A future session never offers an editable evaluation.
    ReviewSession.objects.filter(pk=session.pk).update(date=timezone.localdate(now) + datetime.timedelta(days=2))
    assert not [t for t in updates.tasks(run["kumar"], roles.MENTOR) if "evaluation" in t["title"]]


def test_targeted_reminders_switch_off_on_their_own(client, run, settings):  # noqa: F811
    progress = _progress(run["b1"])
    _requirement(progress.definition)
    MilestoneProgress.objects.filter(pk=progress.pk).update(
        effective_deadline=timezone.now() - datetime.timedelta(days=1)
    )
    settings.APMS_TARGETED_REMINDERS = False
    html = page(client, run["kumar"], roles.MENTOR).content.decode()
    assert 'form="remind-batches"' not in html and "Needs your attention" in html  # the rest stays
    assert client.get(reverse("dashboard:remind")).status_code == 404


def test_the_previous_mentor_landing_page_stays_available(client, run, settings):  # noqa: F811
    settings.APMS_MENTOR_DASHBOARD_V2 = False
    response = page(client, run["kumar"], roles.MENTOR)
    assert "dashboard/faculty.html" in [t.name for t in response.templates]
