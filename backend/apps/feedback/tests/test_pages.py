from html import unescape
from urllib.parse import parse_qs

import pytest
from django.test import override_settings
from django.urls import reverse

from apps.core import roles
from apps.core.navigation import menu_for
from apps.core.status import badge_colour
from apps.feedback import services
from apps.feedback.models import Note, Report

Status = Report.Status


@pytest.fixture(autouse=True)
def feedback_enabled(settings):
    settings.APMS_FEEDBACK_ENABLED = True


def test_feedback_and_academic_issues_have_their_own_urls():
    assert reverse("feedback:list") == "/feedback/"
    assert reverse("disputes:list") == "/issues/"


def test_anonymous_redirects_to_sign_in(client):
    response = client.get(reverse("feedback:list"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login") + "?next=")


def test_default_password_must_be_changed_first(client, make_user):
    client.force_login(make_user(roles=[roles.STUDENT], must_change_password=True))
    response = client.get(reverse("feedback:list"))
    assert response.status_code == 302
    assert response.url == reverse("accounts:password_change")


@pytest.mark.parametrize("role", [roles.STUDENT, roles.HEAD, roles.MENTOR, roles.REVIEWER])
def test_other_peoples_reports_are_hidden(client, make_user, submitter, make_report, role):
    report = make_report(submitter)
    other = make_user(roles=[role])
    own_report = make_report(other, title="My own suggestion for the page", kind=Report.Kind.SUGGESTION)
    client.force_login(other)
    response = client.get(reverse("feedback:detail", args=[report.pk]))
    assert response.status_code == 404
    assert report.title.encode() not in response.content
    for action in ("reply", "withdraw", "redact"):
        assert client.post(reverse(f"feedback:{action}", args=[report.pk])).status_code == 404
    listing = client.get(reverse("feedback:list"), {"status": "all", "q": report.title, "role": roles.STUDENT})
    assert listing.status_code == 200
    assert list(listing.context["page"].object_list) == [own_report]
    assert submitter.full_name.encode() not in listing.content
    assert b'name="status"' not in listing.content


def test_internal_notes_and_diagnostics_are_admin_only(client, admin, submitter, make_report):
    report = make_report(submitter)
    public = "Public explanation for the submitter."
    internal = "Private discussion for the admins."
    services.reply(admin, report, status=Status.ACCEPTED, body=public)
    services.reply(admin, report, status=Status.ACCEPTED, body=internal, visibility=Note.Visibility.INTERNAL)
    detail = reverse("feedback:detail", args=[report.pk])

    client.force_login(submitter)
    response = client.get(detail)
    assert response.status_code == 200
    assert [note.body for note in response.context["notes"]] == [public]
    assert public.encode() in response.content
    assert internal.encode() not in response.content
    assert report.user_agent.encode() not in response.content
    assert b"Release date unconfirmed." in response.content

    client.force_login(admin)
    response = client.get(detail)
    assert response.status_code == 200
    assert report.title.encode() in response.content
    assert internal.encode() in response.content
    assert report.user_agent.encode() in response.content
    assert b'<option value="ACCEPTED" selected>Accepted</option>' in response.content
    assert b'<option value="DUPLICATE">Duplicate</option>' in response.content
    assert b"data-auto-submit" not in response.content


def test_header_prefills_bug_and_submit_captures_server_context(client, make_user):
    user = make_user(roles=[roles.MENTOR, roles.REVIEWER])
    client.force_login(user)
    session = client.session
    session["active_role"] = roles.REVIEWER
    session.save()
    create = reverse("feedback:create")
    profile = reverse("accounts:profile")
    response = client.get(profile, {"q": "Private search text"})
    assert f'{create}?kind=BUG&amp;page={profile}"'.encode() in response.content
    form = client.get(create, {"kind": "BUG", "page": profile + "?q=Private search text"})
    assert b'<option value="BUG" selected>' in form.content
    assert form.context["form"]["page"].value() == profile

    data = {
        "kind": "BUG",
        "title": "The reviewer filter disappears",
        "body": "The filter is hidden when the browser is narrow.",
        "page": profile + "?q=Private search text",
        "active_role": roles.ADMIN,
        "user_agent": "Spoofed form data",
    }
    response = client.post(create, data, HTTP_USER_AGENT="Browser header")
    report = Report.objects.get()
    assert response.url == reverse("feedback:detail", args=[report.pk])
    assert report.submitted_by == user
    assert report.page_path == profile
    assert report.user_agent == "Browser header"
    assert report.active_role == roles.REVIEWER

    duplicate = client.post(create, data, follow=True)
    assert b"You already sent this." in duplicate.content
    assert Report.objects.count() == 1


def test_invalid_page_context_does_not_block_submission(client, submitter):
    client.force_login(submitter)
    response = client.post(
        reverse("feedback:create"),
        {"kind": "BUG", "title": "A broken review page", "body": "The review page cannot be opened.", "page": "/\x00"},
    )
    assert response.status_code == 302
    assert Report.objects.get().page_path == ""


@pytest.mark.parametrize("role", roles.EXCEPT_CHAIRMAN)
def test_feedback_is_in_every_roles_nav(role):
    menu = menu_for(role, reverse("feedback:create"))
    item = next(entry for entry in menu if entry["href"] == reverse("feedback:list"))
    assert item["label"] == "Feedback"
    assert item["icon"] == "message-report"
    assert item["active"]


def test_feedback_badges_are_local(client, submitter, make_report):
    make_report(submitter)
    client.force_login(submitter)
    response = client.get(reverse("feedback:list"))
    assert b'<span class="badge bg-blue-lt">Open</span>' in response.content
    assert badge_colour("Open") == "secondary"


def test_type_filter_stays_available_when_no_reports_match(client, submitter, make_report):
    client.force_login(submitter)
    url = reverse("feedback:list")
    assert b'name="kind"' not in client.get(url).content

    make_report(submitter, kind=Report.Kind.BUG)
    filtered = client.get(url, {"kind": Report.Kind.SUGGESTION})
    assert not filtered.context["page"].object_list
    assert b'name="kind"' in filtered.content


def test_flag_hides_entry_points_and_blocks_direct_access(settings, client, admin, make_report):
    report = make_report(admin)
    client.force_login(admin)
    with override_settings(APMS_FEEDBACK_ENABLED=False):
        assert not settings.APMS_FEEDBACK_ENABLED
        for role in roles.ALL_ROLES:
            assert all(item["href"] != reverse("feedback:list") for item in menu_for(role, "/"))
        profile = client.get(reverse("accounts:profile"))
        assert b"Report a problem" not in profile.content
        for action in ("list", "create", "detail", "reply", "withdraw", "redact"):
            args = [] if action in ("list", "create") else [report.pk]
            result = client.get(reverse(f"feedback:{action}", args=args))
            assert result.status_code == 403
            assert b"Feedback is turned off." in result.content


def test_admin_filters_search_and_mine(client, admin, submitter, make_user, make_report):
    student_report = make_report(submitter, kind=Report.Kind.SUGGESTION, body="Please simplify the fallback timetable.")
    own = make_report(admin, kind=Report.Kind.SUGGESTION, title="A fallback for the bell menu")
    closed = make_report(make_user(roles=[roles.MENTOR]), title="A broken fallback timetable")
    services.reply(admin, closed, status=Status.DONE)
    client.force_login(admin)
    url = reverse("feedback:list")
    assert set(client.get(url).context["page"].object_list) == {student_report, own}
    assert list(client.get(url, {"mine": "1"}).context["page"].object_list) == [own]
    assert list(client.get(url, {"status": "DONE"}).context["page"].object_list) == [closed]
    filters = {"status": "all", "kind": "SUGGESTION", "role": roles.STUDENT, "q": "fallback"}
    result = client.get(url, filters)
    assert list(result.context["page"].object_list) == [student_report]
    assert b'<input type="search"' in result.content
    assert b'<button class="btn" type="submit">Show</button>' in result.content
    assert b"data-auto-submit-button" not in result.content


def test_list_paginates_and_preserves_filters(client, admin):
    Report.objects.bulk_create(
        Report(
            submitted_by=admin,
            kind=Report.Kind.BUG,
            title=f"A pagination problem {n}",
            body="Long enough report body.",
        )
        for n in range(41)
    )
    client.force_login(admin)
    response = client.get(reverse("feedback:list"), {"q": "pagination", "mine": "1", "page": 2})
    assert response.status_code == 200
    assert response.context["page"].number == 2
    assert len(response.context["page"].object_list) == 1
    querystring = response.context["querystring"]
    assert parse_qs(querystring) == {"q": ["pagination"], "mine": ["1"]}
    assert f'?{querystring}&page=1"' in unescape(response.content.decode())


def test_duplicate_link_is_shown_only_for_visible_target(client, admin, submitter, make_report):
    report = make_report(submitter)
    target = make_report(admin, title="Private title of a different report")
    services.reply(admin, report, status=Status.DUPLICATE, duplicate_of_id=target.pk)
    detail = reverse("feedback:detail", args=[report.pk])
    other_detail = reverse("feedback:detail", args=[target.pk])
    client.force_login(submitter)
    response = client.get(detail)
    assert b">Duplicate</span>" in response.content
    assert target.title.encode() not in response.content
    assert f'href="{other_detail}"'.encode() not in response.content
    assert b"Send reply" not in response.content
    assert reverse("feedback:withdraw", args=[report.pk]).encode() not in response.content
    client.force_login(admin)
    response = client.get(detail)
    assert f'href="{other_detail}"'.encode() in response.content
    assert target.title.encode() not in response.content


def test_post_forms_enforce_workflow_and_confirmation(client, admin, submitter, make_report):
    report = make_report(submitter)
    url = lambda action: reverse(f"feedback:{action}", args=[report.pk])  # noqa: E731
    client.force_login(submitter)
    assert client.post(url("redact"), {"confirm": "on"}).status_code == 403
    response = client.post(url("reply"), {"body": "My details", "status": "DONE", "visibility": "INTERNAL"})
    assert response.status_code == 302
    report.refresh_from_db()
    assert report.status == Status.OPEN
    assert report.notes.get().visibility == Note.Visibility.PUBLIC

    client.force_login(admin)
    assert client.get(url("redact")).status_code == 405
    assert client.post(url("redact"), follow=True).status_code == 200
    assert Report.objects.get().status == Status.OPEN
    response = client.post(url("reply"), {"body": "", "status": "OPEN", "visibility": "PUBLIC"})
    assert b"Enter a reply or change the status." in response.content
    response = client.post(url("reply"), {"body": "Fixed the overlap.", "status": "DONE", "visibility": "PUBLIC"})
    assert response.status_code == 302
    assert Report.objects.get().status == Status.DONE
    response = client.post(url("redact"), {"confirm": "on"}, follow=True)
    assert b"Removed report" in response.content
    assert report.title.encode() not in response.content


def test_report_and_replies_render_as_plain_text(client, submitter, make_report):
    report = make_report(submitter, title="<b>Broken page title</b>", body="<script>alert('report')</script>")
    services.reply(submitter, report, body="<b>This reply is plain text.</b>")
    client.force_login(submitter)
    response = client.get(reverse("feedback:detail", args=[report.pk]))
    assert b"&lt;b&gt;Broken page title&lt;/b&gt;" in response.content
    assert b"&lt;script&gt;" in response.content
    assert b"&lt;b&gt;This reply is plain text.&lt;/b&gt;" in response.content
