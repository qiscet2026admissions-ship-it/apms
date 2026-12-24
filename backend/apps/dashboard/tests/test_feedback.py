from django.test import override_settings
from django.urls import reverse

from apps.core import roles
from apps.feedback.models import Report


@override_settings(APMS_FEEDBACK_ENABLED=True)
def test_only_admin_is_told_about_feedback(client, make_user):
    admin, head = make_user(roles=[roles.ADMIN]), make_user(roles=[roles.HEAD])
    Report.objects.create(submitted_by=head, kind=Report.Kind.BUG, title="An open report")
    client.force_login(admin)
    assert b"New feedback report" in client.get(reverse("dashboard:home")).content
    client.force_login(head)
    dashboard = client.get(reverse("dashboard:home"))
    assert dashboard.status_code == 200
    assert b"New feedback report" not in dashboard.content
