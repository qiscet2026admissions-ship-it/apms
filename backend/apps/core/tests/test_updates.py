import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.announcements.models import Announcement, Read, Target
from apps.core import roles
from apps.core.updates import SEEN_KEY, _events, feed
from apps.evaluations.models import Evaluation
from apps.projects.models import MilestoneProgress
from apps.reviews.models import ReviewSession, SectionPublication, Venue


def group(data, key):
    return next(g for g in data["groups"] if g["key"] == key)


@pytest.mark.parametrize("role", roles.LEADERS)
def test_the_principal_and_the_chairman_have_no_updates(client, make_user, role):
    client.force_login(make_user(roles=[role]))
    assert client.get(reverse("core:updates")).status_code == 403
    assert "data-updates-open" not in client.get(reverse("accounts:profile")).content.decode()


@pytest.mark.parametrize("role", roles.EXCEPT_LEADERS)
def test_each_role_gets_updates_and_only_acknowledgement_consumes_auto_display(client, make_user, role):
    user = make_user(roles=[role])
    client.force_login(user)
    url = reverse("core:updates")
    first = client.get(url)
    manual = role in roles.MANUAL_UPDATES  # Mentor and Head: Updates opens only on request
    assert first.status_code == 200 and first.json()["role"] == role
    assert first.json()["auto_show"] is not manual
    assert client.get(url).json()["auto_show"] is not manual  # fetching is read-only
    assert "no-store" in first["Cache-Control"]
    dashboard = client.get("/").content.decode()
    assert "data-updates-open" in dashboard
    if role in (roles.MENTOR, roles.REVIEWER):
        assert 'data-auto="false" data-compact="true"' in dashboard
        assert 'id="updates-title">Updates</h2>' in dashboard and "Closes in 40s" not in dashboard
    elif manual:
        assert 'data-auto="false" data-compact="false"' in dashboard
    else:
        assert 'data-auto="true" data-compact="false"' in dashboard
    assert client.post(url, {"role": role}).json() == {"ok": True}
    assert not client.get(url).json()["auto_show"]
    page = client.get("/").content.decode()
    assert 'id="startup-updates"' in page and 'data-auto="false"' in page


def test_switching_roles_and_signing_in_again(client, make_user):
    user = make_user("EMP9000", roles=[roles.MENTOR, roles.REVIEWER])
    client.force_login(user)
    url = reverse("core:updates")
    assert not client.get(url).json()["auto_show"]  # Mentor: never opens by itself
    client.post(url, {"role": roles.MENTOR})
    client.post(reverse("accounts:switch_role"), {"role": roles.REVIEWER})
    assert client.get(url).json()["auto_show"]  # the Reviewer keeps its behaviour
    client.post(url, {"role": roles.REVIEWER})
    client.post(reverse("accounts:switch_role"), {"role": roles.MENTOR})
    assert not client.get(url).json()["auto_show"]
    assert client.post(url, {"role": roles.ADMIN}).status_code == 403
    client.post(reverse("accounts:logout"))
    client.post(reverse("accounts:login"), {"username": user.login_id, "password": "pass-12345"})
    assert not client.get(url).json()["auto_show"]  # signed in again as Mentor
    client.post(reverse("accounts:switch_role"), {"role": roles.REVIEWER})
    assert client.get(url).json()["auto_show"]


def test_authentication_and_forced_password_change(client, make_user):
    url = reverse("core:updates")
    assert client.get(url).status_code == 302
    user = make_user(roles=[roles.STUDENT], must_change_password=True)
    client.force_login(user)
    assert client.get(url).status_code == 302
    html = client.get(reverse("accounts:password_change")).content.decode()
    assert 'id="startup-updates"' not in html
    assert SEEN_KEY not in client.session


def test_announcement_audience_fallback_and_read_state(make_user, head):
    student = make_user(roles=[roles.STUDENT])
    old = Announcement.objects.create(
        title="Old unread notice",
        message="Read me",
        created_by=head,
        created_at=timezone.now() - datetime.timedelta(days=20),
    )
    Target.objects.create(announcement=old, kind="ALL")
    secret = Announcement.objects.create(title="Reviewer-only", message="Private", created_by=head)
    Target.objects.create(announcement=secret, kind="REVIEWERS")
    assert [i["title"] for i in group(feed(student, roles.STUDENT), "announcements")["items"]] == [old.title]
    assert not Read.objects.exists()
    Read.objects.create(announcement=old, user=student)
    assert group(feed(student, roles.STUDENT), "announcements")["items"] == []
    fresh = Announcement.objects.create(title="Fresh read notice", message="News", created_by=head)
    Target.objects.create(announcement=fresh, kind="ALL")
    Read.objects.create(announcement=fresh, user=student)
    assert group(feed(student, roles.STUDENT), "announcements")["items"][0]["title"] == fresh.title
    assert Read.objects.count() == 2


def test_six_item_limit_and_category_balance(monkeypatch, make_user, head):
    from apps.core import updates

    user = make_user(roles=[roles.STUDENT])
    monkeypatch.setattr(updates, "_attention", lambda *a: [updates._item(f"Task {n}", "/") for n in range(8)])
    monkeypatch.setattr(updates, "_events", lambda *a: [updates._item(f"Event {n}", "/") for n in range(8)])
    for n in range(8):
        item = Announcement.objects.create(title=f"News {n}", message="Notice", created_by=head)
        Target.objects.create(announcement=item, kind="ALL")
    data = feed(user, roles.STUDENT)
    assert [len(g["items"]) for g in data["groups"]] == [2, 2, 2]
    assert [g["count"] for g in data["groups"]] == [8, 8, 8]


@pytest.fixture
def upcoming(batch, semester):
    review = semester.reviews.first()
    review.status = "PUBLISHED"
    review.save(update_fields=["status"])
    SectionPublication.objects.create(review=review, offering=batch.offering)
    venue = Venue.objects.create(name="Exhibition Hall")
    session = ReviewSession.objects.create(
        review=review,
        offering=batch.offering,
        venue=venue,
        date=timezone.localdate() + datetime.timedelta(days=1),
        start_time=datetime.time(10),
        end_time=datetime.time(11),
    )
    session.batches.add(batch)
    return session


def test_events_are_scoped_published_and_not_finished(upcoming, section, make_user, make_faculty, head, semester):
    from apps.reviews.models import ReviewerAssignment

    session = upcoming
    student = section["students"][0].user
    reviewer = make_faculty("EMP9010", roles=[roles.REVIEWER])
    ReviewerAssignment.objects.create(
        review=session.review, batch=session.batches.first(), reviewer=reviewer, assigned_by=head
    )
    now = timezone.now()
    assert len(_events(head, roles.HEAD, semester, now)) == 1
    assert len(_events(section["kumar"], roles.MENTOR, semester, now)) == 1
    assert len(_events(reviewer.user, roles.REVIEWER, semester, now)) == 1
    assert len(_events(student, roles.STUDENT, semester, now)) == 1
    assert not _events(section["menon"], roles.MENTOR, semester, now)
    assert not _events(make_user(roles=[roles.STUDENT]), roles.STUDENT, semester, now)
    session.status = "CANCELLED"
    session.save()
    assert not _events(student, roles.STUDENT, semester, now)
    session.status = "SCHEDULED"
    session.date = timezone.localdate()
    session.start_time = datetime.time(0)
    session.end_time = datetime.time(0, 1)
    session.save()
    after = timezone.make_aware(datetime.datetime.combine(session.date, datetime.time(1)))
    assert not _events(student, roles.STUDENT, semester, after)
    SectionPublication.objects.all().delete()
    assert not _events(head, roles.HEAD, semester, now)


def test_effective_milestone_and_reopened_evaluation_deadlines(batch, section, semester, upcoming):
    from apps.core import updates

    now = timezone.now()
    progress = MilestoneProgress.objects.create(
        project=batch.project,
        definition=semester.milestones.first(),
        effective_deadline=now + datetime.timedelta(days=1),
    )
    items = updates._project_attention(section["kumar"], roles.MENTOR, semester, now)
    milestone = next(i for i in items if i["title"].startswith(f"M{progress.definition.sequence_no}:"))
    assert "Due soon" in milestone["detail"] and "Overdue" not in milestone["detail"]
    review = upcoming.review
    # Evaluation reminders become actionable only after this batch's session starts.
    upcoming.date = timezone.localdate() - datetime.timedelta(days=1)
    upcoming.save(update_fields=["date"])
    review.evaluation_deadline = now - datetime.timedelta(days=1)
    review.save()
    evaluation = Evaluation.objects.create(
        review=review,
        batch=batch,
        kind="MENTOR",
        rubric=review.rubric_for("MENTOR"),
        evaluator=batch.mentor_assignment.faculty,
        started_by=section["kumar"],
        status="REOPENED",
        reopened_until=now + datetime.timedelta(days=1),
    )
    items = updates._attention(section["kumar"], roles.MENTOR, semester, now)
    item = next(i for i in items if "correct evaluation" in i["title"])
    assert item["deadline"] == evaluation.reopened_until and "Due soon" in item["detail"]


def test_feed_does_not_create_project_records(batch, section):
    from apps.submissions.models import FinalSubmission

    before = MilestoneProgress.objects.count()
    feed(section["students"][0].user, roles.STUDENT)
    assert MilestoneProgress.objects.count() == before
    assert not FinalSubmission.objects.exists()
