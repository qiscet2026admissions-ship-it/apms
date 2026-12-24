"""Moving a student: what each screen offers, who is told, and which Batch keeps each review (BR-71)."""

import re

import pytest
from django.urls import reverse

from apps.batches import admin_corrections, changes, services
from apps.core import roles
from apps.core.permissions import ActionNotAllowed
from apps.evaluations import services as evaluations
from apps.evaluations.models import ReviewSeat
from apps.notifications.models import Notification
from apps.results.models import ResultRelease
from conftest import enrollment_ids, service_marks


@pytest.fixture
def second(batch, section):
    """Batch 2 of Menon: 22CS004 (Leader), 22CS005, 22CS006."""
    ids = enrollment_ids(section["offering"], "22CS004", "22CS005", "22CS006")
    return services.create_batch(section["menon"], section["offering"], 2, ids, ids[0])


def member_row(html, roll):
    return re.search(rf'<li class="member-row[^>]*data-find="{roll}.*?</li>', html, re.S).group(0)


def test_admin_move_asks_where_to_move_from_the_start(client, batch, second, section, make_user):
    client.force_login(make_user(roles=[roles.ADMIN]))
    url = reverse("batches:admin_move", args=[batch.pk])
    fields = {row["name"]: row for row in client.get(url).context["fields"]}
    assert [row["value"] for row in fields["destination"]["options"]] == [str(second.pk)]
    assert "replacement" in fields and not fields["replacement"]["required"]
    chosen = client.get(url, {"student": section["students"][1].pk}).context["fields"]
    assert [row["name"] for row in chosen] == ["student", "destination"]
    leader = client.get(url, {"student": section["students"][0].pk}).context["fields"]
    assert leader[-1]["name"] == "replacement" and leader[-1]["required"]


@pytest.mark.parametrize("route", ["mentor", "head"])
def test_a_started_review_stays_with_the_original_batch(client, review_world, route):
    world = review_world
    source, destination, student = world["b1"], world["b2"], world["students"][1]
    evaluation = evaluations.get_or_start(world["kumar"], world["r1"], source, "MENTOR")
    evaluations.submit(world["kumar"], evaluation, service_marks(evaluation), [])
    enrollment = source.members.get(enrollment__student=student).enrollment_id
    if route == "mentor":
        change = changes.transfer_student(world["kumar"], source, destination, enrollment, None, "Better fit")
        changes.decide_change(world["menon"], change, approve=True)
    else:
        changes.request_pull(world["head"], destination, enrollment, "Better fit")

    assert ReviewSeat.objects.get(student=student, review=world["r1"]).batch_id == source.pk
    assert ReviewSeat.objects.filter(student=student).count() == 1  # later reviews belong to the new Batch
    theirs = evaluations.get_or_start(world["menon"], world["r1"], destination, "MENTOR")
    assert student.pk not in {row.member.enrollment.student_id for row in evaluations.student_scores(theirs)}
    evaluations.submit(world["menon"], theirs, service_marks(theirs), [])
    ResultRelease.objects.create(review=world["r1"], offering=world["o"], released_by=world["head"])
    client.force_login(student.user)
    page = client.get(reverse("projects:detail", args=[destination.project.pk]) + "?tab=results")
    item = page.context["result_items"][0]
    assert len(item["rows"]) == 1 and "Batch 1" in item["where"]


def test_the_original_mentor_still_marks_a_student_who_moves_mid_review(review_world):
    world = review_world
    evaluation = evaluations.get_or_start(world["kumar"], world["r1"], world["b1"], "MENTOR")
    everyone = service_marks(evaluation)
    moved = world["b1"].members.get(enrollment__student=world["students"][1])
    without = {key: value for key, value in everyone.items() if key[1] != moved.pk}
    change = changes.transfer_student(world["kumar"], world["b1"], world["b2"], moved.enrollment_id, None, "Better fit")
    changes.decide_change(world["menon"], change, approve=True)
    evaluation = type(evaluation).objects.get(pk=evaluation.pk)
    with pytest.raises(ActionNotAllowed, match="required marks are missing"):
        evaluations.submit(world["kumar"], evaluation, without, [])
    evaluations.submit(world["kumar"], evaluation, everyone, [])
    assert evaluation.roster.filter(pk=moved.pk).exists()


def test_a_mentor_move_tells_the_student_and_the_new_leader(batch, second, section):
    leader, heir = enrollment_ids(section["offering"], "22CS001", "22CS002")
    change = changes.transfer_student(section["kumar"], batch, second, leader, heir, "Balance group sizes")
    moved, successor = section["students"][0].user, section["students"][1].user
    assert not Notification.objects.filter(user__in=[moved, successor]).exists()
    changes.decide_change(section["menon"], change, approve=True)
    assert Notification.objects.get(user=moved).title == f"You are in Batch 2, {section['offering']}."
    assert Notification.objects.get(user=successor).title == "You are the Leader of Batch 1."


def test_move_is_offered_only_when_it_can_work(client, batch, second, section):
    offering = section["offering"]
    waiting, ineligible = enrollment_ids(offering, "22CS002", "22CS003")
    changes.transfer_student(section["kumar"], batch, second, waiting, None, "Better fit")
    services.confirm_formation(section["kumar"], offering)
    services.confirm_formation(section["menon"], offering)
    offering.enrollments.filter(pk=ineligible).update(eligibility="INELIGIBLE")
    client.force_login(section["kumar"])
    html = client.get(reverse("batches:board", args=[offering.pk])).content.decode()
    row = member_row(html, "22CS002")
    assert row.count("Move waiting") == 1 and "member-move" not in row
    assert "member-move" not in member_row(html, "22CS003")
    project = client.get(reverse("projects:detail", args=[batch.project.pk])).content.decode()
    assert project.count("Move waiting") == 1


def test_only_another_mentors_batch_is_marked_as_needing_a_reason(client, batch, second, section):
    offering = section["offering"]
    ids = enrollment_ids(offering, "22CS005", "22CS006")
    second.members.filter(enrollment_id__in=ids).delete()
    own = services.create_batch(section["kumar"], offering, 3, ids, ids[0])
    client.force_login(section["kumar"])
    html = client.get(reverse("batches:board", args=[offering.pk])).content.decode()
    assert f'<option value="{second.pk}" data-needs-reason>' in html
    assert f'<option value="{own.pk}">' in html


def test_preview_names_the_request_that_expires(batch, second, section):
    offering = section["offering"]
    services.confirm_formation(section["kumar"], offering)
    services.confirm_formation(section["menon"], offering)
    batch.refresh_from_db()
    student = enrollment_ids(offering, "22CS002")[0]
    changes.request_removal(section["kumar"], batch, student, "WRONG_BATCH")
    effects = admin_corrections.preview_move(batch, second, student, None, "Placed wrongly")["effects"]
    assert effects[-1] == "The pending removal from Batch 1 expires."
