from django.test import override_settings
from django.urls import reverse

from apps.core import roles
from apps.dashboard import services
from apps.feedback.models import Report


@override_settings(APMS_FEEDBACK_ENABLED=True)
def test_feedback_attention_is_admin_only_and_flagged(client, make_user):
    admin = make_user(roles=[roles.ADMIN])
    head = make_user(roles=[roles.HEAD])
    url = reverse("feedback:list")
    report = Report.objects.create(submitted_by=head, kind=Report.Kind.BUG, title="An open report")
    attention = services.admin(admin)["attention"]
    assert {"text": "1 feedback report needs a look.", "link": url, "level": "warning"} in attention

    Report.objects.create(
        submitted_by=admin, kind=Report.Kind.SUGGESTION, title="Question to answer", status=Report.Status.NEEDS_INFO
    )
    Report.objects.create(submitted_by=admin, kind=Report.Kind.SUGGESTION, status=Report.Status.ACCEPTED)
    attention = services.admin(admin)["attention"]
    assert {"text": "2 feedback reports need a look.", "link": url, "level": "warning"} in attention

    client.force_login(head)
    dashboard = client.get(reverse("dashboard:home"))
    assert dashboard.status_code == 200
    assert b"feedback reports need a look" not in dashboard.content

    with override_settings(APMS_FEEDBACK_ENABLED=False):
        assert all(item["link"] != url for item in services.admin(admin)["attention"])
    report.status = Report.Status.ACKNOWLEDGED
    report.save(update_fields=["status"])
    attention = services.admin(admin)["attention"]
    assert {"text": "1 feedback report needs a look.", "link": url, "level": "info"} in attention
