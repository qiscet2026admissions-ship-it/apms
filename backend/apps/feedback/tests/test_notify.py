from django.urls import reverse

from apps.core import roles
from apps.feedback import services
from apps.feedback.models import Note, Report
from apps.notifications.models import Notification

Status = Report.Status


def test_new_feedback_notifies_other_active_admins(admin, make_user, make_report):
    other_admin = make_user(roles=[roles.ADMIN])
    second_admin = make_user(roles=[roles.ADMIN])
    make_user(roles=[roles.ADMIN], is_active=False)
    make_user(roles=[roles.HEAD])
    make_user(roles=[roles.MENTOR])
    report = make_report(admin, kind=Report.Kind.SUGGESTION)
    notifications = list(Notification.objects.filter(notification_type="feedback.submitted"))
    assert {notice.user for notice in notifications} == {other_admin, second_admin}
    for notice in notifications:
        assert notice.title == f"Suggestion: {report.title}"
        assert notice.message == admin.full_name
        assert notice.link == reverse("feedback:detail", args=[report.pk])
        assert notice.related_entity_type == "feedback.report"
        assert notice.related_entity_id == report.pk


def test_status_and_public_note_send_one_update(admin, submitter, make_report):
    report = make_report(submitter)
    services.reply(admin, report, body="More information would help.", status=Status.NEEDS_INFO)
    notification = Notification.objects.get(notification_type="feedback.updated")
    assert notification.user == submitter
    assert notification.title == "Feedback update: Needs information"
    assert notification.message == report.title
    assert notification.related_entity_id == report.pk


def test_note_only_public_replies_notify_the_other_side(admin, submitter, make_report):
    report = make_report(submitter)
    services.reply(admin, report, body="A public response.", status=Status.OPEN)
    services.reply(submitter, report, body="More details for the admin.", status=Status.DONE)
    admin_reply = Notification.objects.get(notification_type="feedback.updated")
    assert admin_reply.user == submitter
    assert admin_reply.message == report.title
    submitter_reply = Notification.objects.get(notification_type="feedback.replied")
    assert submitter_reply.user == admin
    assert submitter_reply.title == f"Reply on feedback #{report.pk}"
    assert submitter_reply.message == report.title


def test_internal_notes_send_no_notification_including_after_withdrawal(admin, submitter, make_report):
    report = make_report(submitter)
    services.reply(admin, report, body="Internal note on an open report.", visibility=Note.Visibility.INTERNAL)
    services.withdraw(submitter, report)
    services.reply(admin, report, body="Internal note on a withdrawn report.", visibility=Note.Visibility.INTERNAL)
    assert set(Notification.objects.values_list("notification_type", flat=True)) == {
        "feedback.submitted",
        "feedback.withdrawn",
    }


def test_internal_note_with_status_change_notifies_only_about_status(admin, submitter, make_report):
    report = make_report(submitter)
    services.reply(admin, report, body="Internal rationale.", visibility=Note.Visibility.INTERNAL, status=Status.DONE)
    notification = Notification.objects.get(notification_type="feedback.updated")
    assert notification.title == "Feedback update: Done"
    assert notification.message == report.title


def test_withdrawal_notifies_active_admins_except_actor(admin, make_user, make_report):
    other_admin = make_user(roles=[roles.ADMIN])
    make_user(roles=[roles.ADMIN], is_active=False)
    make_user(roles=[roles.HEAD])
    report = make_report(admin)
    services.withdraw(admin, report)
    notification = Notification.objects.get(notification_type="feedback.withdrawn")
    assert notification.user == other_admin
    assert notification.title == f"Withdrawn: {report.title}"
    assert notification.message == ""
    assert notification.related_entity_id == report.pk


def test_admin_does_not_get_a_notification_for_updating_their_own_report(admin, make_report):
    report = make_report(admin)
    services.reply(admin, report, body="I fixed it.", status=Status.DONE)
    assert not Notification.objects.exists()


def test_redaction_overwrites_notification_content_by_reference_or_link(admin, submitter, make_report):
    report = make_report(submitter, title="A pasted password in the title")
    services.reply(admin, report, body="A public response.", status=Status.ACKNOWLEDGED)
    href = reverse("feedback:detail", args=[report.pk])
    Notification.objects.filter(notification_type="feedback.submitted").update(link="")
    legacy = Notification.objects.create(user=admin, title=report.title, message="Old message", link=href)
    unrelated = Notification.objects.create(user=admin, title="Unrelated", related_entity_id=report.pk)

    services.redact(admin, report)

    notices = Notification.objects.exclude(pk=unrelated.pk)
    assert notices.count() == 3
    assert set(notices.values_list("user_id", flat=True)) == {admin.pk, submitter.pk}
    assert set(notices.values_list("title", "message")) == {("Feedback removed", "")}
    assert notices.filter(pk=legacy.pk).exists()
    unrelated.refresh_from_db()
    assert unrelated.title == "Unrelated"
