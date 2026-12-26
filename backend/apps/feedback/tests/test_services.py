from datetime import timedelta

import pytest
from django.contrib.auth.models import AnonymousUser
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.feedback import services
from apps.feedback.models import Note, Report

Status = Report.Status
Visibility = Note.Visibility


@pytest.mark.parametrize("role", roles.EXCEPT_CHAIRMAN)
def test_every_role_can_submit_both_kinds(make_user, make_report, role):
    user = make_user(roles=[role])
    reports = [make_report(user, kind=kind) for kind in Report.Kind.values]
    assert reports[0].pk != reports[1].pk
    for report in reports:
        assert report.submitted_by == user
        assert report.active_role == role
        assert report.status == Status.OPEN


def test_submission_requires_active_signed_in_role(make_user, make_report):
    for user in (AnonymousUser(), make_user(), make_user(roles=[roles.STUDENT], is_active=False)):
        with pytest.raises(ActionNotAllowed):
            make_report(user)


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "OTHER"},
        {"title": "Short"},
        {"title": "a" * 121},
        {"title": "\nReview page layout breaks"},
        {"title": "Review page layout\tbreaks"},
        {"title": "Review page layout\x7fbreaks"},
        {"body": "Too short"},
        {"body": "a" * 4001},
        {"body": "The review timetable is hidden.\x00"},
    ],
)
def test_invalid_report_text(submitter, make_report, changes):
    with pytest.raises(ActionNotAllowed):
        make_report(submitter, **changes)
    assert not Report.objects.exists()


@pytest.mark.parametrize(
    ("raw_path", "path"),
    [
        ("https://evil.example/x", ""),
        ("//evil", ""),
        ("/\\evil", ""),
        ("/reviews/../", ""),
        ("/" + "a" * 300, ""),
        ("/reviews/1/", "/reviews/1/"),
        ("/reviews/?q=Ada", "/reviews/"),
    ],
)
def test_capture_path_and_trim_text(submitter, make_report, raw_path, path):
    body = "The timetable overlaps the footer.\r\n\tI saw this on a phone."
    report = make_report(
        submitter,
        title="  A broken timetable  ",
        body=f" {body} ",
        page_path=raw_path,
        active_role=None,
        user_agent="x" * 500,
    )
    assert report.page_path == path
    assert report.title == "A broken timetable"
    assert report.body == body
    assert report.active_role == ""
    assert report.user_agent == "x" * 400


def test_rate_limit_counts_only_new_reports_in_rolling_day(admin, submitter, make_report):
    expired = make_report(submitter, title="A report from yesterday")
    Report.objects.filter(pk=expired.pk).update(created_at=timezone.now() - timedelta(hours=25))
    for index in range(5):
        recent = make_report(submitter, title=f"Recent problem number {index}")
    services.reply(admin, recent, status=Status.ACKNOWLEDGED)
    matched = make_report(submitter, title=f" {recent.title} ")
    assert matched.pk == recent.pk
    assert matched.already_submitted
    with pytest.raises(ActionNotAllowed, match="5 reports in a rolling 24 hours"):
        make_report(submitter, title="A different new problem")
    assert Report.objects.count() == 6


def test_different_body_does_not_collapse(submitter, make_report):
    report = make_report(submitter)
    other = make_report(submitter, body="Another screen has the same problem in a different place.")
    assert other.pk != report.pk


@pytest.mark.parametrize("status", [Status.WITHDRAWN, Status.DONE, Status.DECLINED, Status.DUPLICATE, Status.REDACTED])
def test_closed_report_does_not_collapse(admin, submitter, make_report, status):
    report = make_report(submitter)
    if status == Status.WITHDRAWN:
        services.withdraw(submitter, report)
    elif status == Status.REDACTED:
        services.redact(admin, report)
        # Check the lookup's status condition even if the scrubbed text were to match.
        Report.objects.filter(pk=report.pk).update(title=report.title, body=report.body)
    else:
        target = make_report(admin) if status == Status.DUPLICATE else None
        services.reply(admin, report, status=status, duplicate_of_id=target.pk if target else None)
    assert make_report(submitter).pk != report.pk


def test_duplicate_requires_a_different_report_and_can_be_reopened(admin, submitter, make_report):
    report = make_report(submitter)
    target = make_report(admin)
    for target_id in (None, report.pk, target.pk + 10, "unknown"):
        with pytest.raises(ActionNotAllowed, match="different feedback report"):
            services.reply(admin, report, status=Status.DUPLICATE, duplicate_of_id=target_id)
    report.refresh_from_db()
    assert report.status == Status.OPEN
    report = services.reply(admin, report, status=Status.DUPLICATE, duplicate_of_id=target.pk)
    assert report.duplicate_of_id == target.pk
    assert report.closed_at is not None
    report = services.reply(admin, report, status=Status.ACKNOWLEDGED, body="Reopened for investigation.")
    assert report.duplicate_of_id is None
    assert report.closed_at is None
    assert report.notes.get().visibility == Visibility.PUBLIC


def test_accepted_can_be_marked_duplicate(admin, submitter, make_report):
    report = make_report(submitter)
    target = make_report(admin)
    services.reply(admin, report, status=Status.ACCEPTED)
    report = services.reply(admin, report, status=Status.DUPLICATE, duplicate_of_id=target.pk)
    assert report.status == Status.DUPLICATE
    assert report.duplicate_of == target


@pytest.mark.parametrize(
    ("status", "pointer"), [(Status.DUPLICATE, "self"), (Status.DUPLICATE, None), (Status.DONE, "other")]
)
def test_database_rejects_invalid_duplicate_pointer(submitter, make_report, status, pointer):
    report = make_report(submitter)
    other = make_report(submitter, title="Another report for the constraint")
    report.status = status
    report.duplicate_of_id = {"self": report.pk, "other": other.pk, None: None}[pointer]
    with pytest.raises(IntegrityError), transaction.atomic():
        report.save()


@pytest.mark.parametrize("starting_status", [Status.OPEN, Status.NEEDS_INFO])
def test_public_reply_can_close_or_reopen_but_cannot_stay_closed(admin, submitter, make_report, starting_status):
    report = make_report(submitter)
    if starting_status == Status.NEEDS_INFO:
        services.reply(admin, report, status=starting_status)
    report = services.reply(admin, report, status=Status.DONE, body="Fixed the timetable.")
    assert report.status == Status.DONE
    assert report.closed_at is not None
    assert report.notes.get().body == "Fixed the timetable."
    with pytest.raises(ActionNotAllowed, match="Reopen this feedback"):
        services.reply(admin, report, status=Status.DONE, body="It is still fixed.")
    report = services.reply(admin, report, status=Status.ACKNOWLEDGED, body="Looking at another device.")
    assert report.closed_at is None
    assert report.notes.count() == 2


@pytest.mark.parametrize(("status", "label"), [(Status.WITHDRAWN, "Withdrawn"), (Status.REDACTED, "Removed")])
def test_locked_terminal_states_allow_internal_notes(admin, submitter, make_report, status, label):
    report = make_report(submitter)
    if status == Status.WITHDRAWN:
        services.withdraw(submitter, report)
    else:
        services.redact(admin, report)
    with pytest.raises(ActionNotAllowed, match=f"{label} feedback cannot be reopened"):
        services.reply(admin, report, body="Trying to reopen.", status=Status.ACKNOWLEDGED)
    result = services.reply(admin, report, body="Private follow-up.", status=status, visibility=Visibility.INTERNAL)
    assert result.status == status
    assert result.notes.get().visibility == Visibility.INTERNAL


def test_withdraw_requires_owner_and_no_public_admin_reply(admin, submitter, make_report):
    report = make_report(submitter)
    with pytest.raises(ActionNotAllowed, match="only your own feedback"):
        services.withdraw(admin, report)
    services.reply(admin, report, body="Private note.", visibility=Visibility.INTERNAL)
    result = services.withdraw(submitter, report)
    assert result.status == Status.WITHDRAWN
    assert result.closed_at is not None
    report = make_report(submitter)
    services.reply(admin, report, body="A public answer.")
    with pytest.raises(ActionNotAllowed, match="already replied"):
        services.withdraw(submitter, report)
    services.reply(admin, report, status=Status.ACCEPTED)
    with pytest.raises(ActionNotAllowed, match="before it is accepted or closed"):
        services.withdraw(submitter, report)


def test_submitter_reply_forces_public_visibility_and_ignores_status(submitter, make_report):
    report = make_report(submitter)
    result = services.reply(
        submitter,
        report,
        body="More details.\nStill seeing the bug.",
        visibility=Visibility.INTERNAL,
        status=Status.DONE,
        duplicate_of_id=report.pk,
    )
    assert result.status == Status.OPEN
    assert result.duplicate_of_id is None
    assert result.notes.get().visibility == Visibility.PUBLIC
    assert not AuditLog.objects.filter(entity_type="feedback.report").exists()


def test_reply_rate_limit_ignores_older_notes_and_status_only_changes(admin, submitter, make_report):
    report = make_report(submitter)
    Note.objects.create(report=report, author=admin, body="Old note", created_at=timezone.now() - timedelta(hours=25))
    Note.objects.bulk_create(Note(report=report, author=admin, body="Recent note") for _ in range(19))
    services.reply(admin, report, body="One more note.")
    with pytest.raises(ActionNotAllowed, match="20 replies in a rolling 24 hours"):
        services.reply(admin, report, body="A further note.", status=Status.DONE)
    assert services.reply(admin, report, status=Status.DONE).status == Status.DONE
    assert report.notes.count() == 21


def test_status_and_redaction_audits_only_keep_workflow_data(admin, submitter, make_report):
    report = make_report(submitter)
    target = make_report(admin)
    services.reply(admin, report, status=Status.DUPLICATE, duplicate_of_id=target.pk, body="Another report exists.")
    redacted = services.redact(admin, report)
    assert redacted.status == Status.REDACTED
    assert redacted.redacted_at is not None
    assert redacted.title == "Removed report"
    assert redacted.body == "[Removed by an administrator.]"
    assert redacted.page_path == redacted.user_agent == ""
    assert redacted.duplicate_of_id is None
    assert redacted.notes.get().body == "[Removed.]"
    audit = AuditLog.objects.filter(entity_type="feedback.report", entity_id=report.pk)
    status_entry = audit.get(action_code="feedback.status")
    assert status_entry.old_value == {"status": Status.OPEN}
    assert status_entry.new_value == {"status": Status.DUPLICATE, "duplicate_of": target.pk}
    redact_entry = audit.get(action_code="feedback.redact")
    assert redact_entry.old_value is None
    assert redact_entry.new_value == {"redacted": True}
