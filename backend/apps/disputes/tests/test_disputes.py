import datetime

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.batches import services as batches
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.disputes import services
from apps.disputes.models import Challenge
from apps.notifications.models import Notification
from apps.projects import services as projects
from apps.reviews import scheduling
from conftest import mark_published


def enr(o, *rolls):
    return [o.enrollments.get(student__roll_number=r).pk for r in rolls]


@pytest.fixture
def ctx(section, head, make_faculty, semester):
    """Batch 1 (Kumar) with M1 approved and TRL 4; Review 1 published with Reviewer Shah."""
    o = section["offering"]
    b1 = batches.create_batch(section["kumar"], o, 1, enr(o, "22CS001", "22CS002"), enr(o, "22CS001")[0])
    project = b1.project
    projects.approve_milestone(section["kumar"], projects.milestone_rows(project)[0])
    projects.set_trl(section["kumar"], project, 4)
    shah = make_faculty("EMP1102", roles=[roles.REVIEWER])
    r1 = semester.reviews.get(number=1)
    scheduling.assign_reviewer(head, r1, b1, shah)
    mark_published(r1)
    r1.refresh_from_db()
    m1, m2, _m3 = list(semester.milestones.order_by("sequence_no"))
    return {
        "project": project,
        "r1": r1,
        "kumar": section["kumar"],
        "shah": shah.user,
        "m1": m1,
        "m2": m2,
        "student": section["students"][0].user,
        "o": o,
    }


def test_only_the_assigned_reviewer_raises_and_values_must_differ(ctx, section):
    with pytest.raises(ActionNotAllowed, match="assigned Reviewer"):
        services.raise_challenge(section["menon"], ctx["r1"], ctx["project"], None, 2)
    with pytest.raises(ActionNotAllowed, match="match the Mentor's"):
        services.raise_challenge(ctx["shah"], ctx["r1"], ctx["project"], ctx["m1"], 4)
    last = ctx["project"].semester.milestones.last()
    challenge = services.raise_challenge(ctx["shah"], ctx["r1"], ctx["project"], last, 4)
    assert challenge.current("REVIEWER").milestone == last


def test_open_challenge_blocks_mentor_changes_and_counts(ctx):
    c = services.raise_challenge(ctx["shah"], ctx["r1"], ctx["project"], None, 2)
    assert c.is_open and services.has_open_challenge(ctx["project"])
    assert list(services.unresolved_in_offering(ctx["o"])) == [c]
    with pytest.raises(ActionNotAllowed, match="challenge is open"):
        projects.set_trl(ctx["kumar"], ctx["project"], 5)
    with pytest.raises(ActionNotAllowed, match="challenge is open"):
        projects.approve_milestone(ctx["kumar"], projects.milestone_rows(ctx["project"])[1])
    assert Notification.objects.filter(user=ctx["kumar"], notification_type="dispute.raised").exists()
    with pytest.raises(ActionNotAllowed, match="already has a challenge"):
        services.raise_challenge(ctx["shah"], ctx["r1"], ctx["project"], None, 3)


def test_counter_proposals_until_match_then_values_apply(ctx):
    c = services.raise_challenge(ctx["shah"], ctx["r1"], ctx["project"], None, 2)
    services.propose(ctx["kumar"], c, ctx["m1"], 3)  # Mentor counters
    c.refresh_from_db()
    assert c.is_open
    services.accept(ctx["shah"], c)  # Reviewer accepts M1 · TRL 3
    c.refresh_from_db()
    assert (c.status, c.final_milestone, c.final_trl) == ("RESOLVED", ctx["m1"], 3)
    ctx["project"].refresh_from_db()
    assert ctx["project"].current_trl == 3
    assert AuditLog.objects.filter(action_code="dispute.resolve").exists()
    with pytest.raises(ActionNotAllowed, match="resolved"):
        services.propose(ctx["kumar"], c, ctx["m2"], 5)
    projects.set_trl(ctx["kumar"], ctx["project"], 5)  # normal progress resumes afterwards


def test_agreeing_on_a_higher_milestone_approves_up_to_it(ctx):
    c = services.raise_challenge(ctx["shah"], ctx["r1"], ctx["project"], ctx["m2"], 4)
    services.accept(ctx["kumar"], c)
    rows = projects.milestone_rows(ctx["project"])
    assert [r.is_approved for r in rows] == [True, True, False]


def test_settlement_stays_open_when_mandatory_evidence_is_missing(ctx):
    from apps.years.models import DeliverableRequirement

    DeliverableRequirement.objects.create(
        definition=ctx["m2"], sequence_no=1, name="Design diagram", kind="FILE", required=True
    )
    challenge = services.raise_challenge(ctx["shah"], ctx["r1"], ctx["project"], ctx["m2"], 4)
    before = Notification.objects.count()
    with pytest.raises(ActionNotAllowed, match="accepted"):
        services.accept(ctx["kumar"], challenge)
    challenge.refresh_from_db()
    assert challenge.is_open
    assert challenge.final_milestone_id is None
    assert Notification.objects.count() == before
    assert [row.is_approved for row in projects.milestone_rows(ctx["project"])] == [True, False, False]


def test_agreeing_on_none_revokes_approvals(ctx):
    c = services.raise_challenge(ctx["shah"], ctx["r1"], ctx["project"], None, 4)
    services.accept(ctx["kumar"], c)
    assert not any(r.is_approved for r in projects.milestone_rows(ctx["project"]))


def test_head_sets_deadline_reminds_but_cannot_decide(ctx, head):
    c = services.raise_challenge(ctx["shah"], ctx["r1"], ctx["project"], None, 2)
    with pytest.raises(ActionNotAllowed):
        services.propose(head, c, None, 2)
    tomorrow = timezone.localdate() + datetime.timedelta(days=1)
    services.set_deadline(head, c, tomorrow)
    services.remind(head, c)
    assert Notification.objects.filter(user=ctx["shah"], notification_type="dispute.reminder").count() == 1
    assert services.send_due_reminders() == 1  # one day before (BR-211)
    assert services.send_due_reminders() == 0  # only once
    call_command("apms_tick")


def test_students_see_status_not_proposals(client, ctx):
    c = services.raise_challenge(ctx["shah"], ctx["r1"], ctx["project"], None, 2)
    assert not can(ctx["student"], "dispute.view", c)
    client.force_login(ctx["student"])
    page = client.get(reverse("projects:detail", args=[ctx["project"].pk])).content.decode()
    assert "Milestone/TRL for Review 1 is unresolved." in page and "TRL 2" not in page
    services.accept(ctx["kumar"], c)
    page = client.get(reverse("projects:detail", args=[ctx["project"].pk])).content.decode()
    assert "Milestone/TRL agreed in Review 1: no milestone · TRL 2." in page


def test_pages(client, ctx, head):
    client.force_login(ctx["shah"])
    project_page = client.get(reverse("projects:detail", args=[ctx["project"].pk])).content.decode()
    assert reverse("disputes:raise", args=[ctx["project"].pk]) in project_page
    client.post(
        reverse("disputes:raise", args=[ctx["project"].pk]), {"review": ctx["r1"].pk, "milestone": "", "trl": 2}
    )
    c = Challenge.objects.get()
    client.force_login(ctx["kumar"])
    detail = client.get(reverse("disputes:detail", args=[c.pk])).content.decode()
    assert "Accept Reviewer&#x27;s values" in detail or "Accept Reviewer's values" in detail
    client.post(reverse("disputes:detail", args=[c.pk]), {"action": "accept"})
    c.refresh_from_db()
    assert not c.is_open
    client.force_login(head)
    assert "Resolved" in client.get(reverse("disputes:list")).content.decode()
