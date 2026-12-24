import datetime
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.batches import changes, services
from apps.batches.models import BatchChangeRequest
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.evaluations import services as evaluations
from apps.evaluations.models import Evaluation, EvaluationMark, ReviewSeat
from conftest import enrollment_ids, full_marks, service_marks


def test_mentor_moves_their_batch_leader_in_one_save(client, batch, section):
    offering = section["offering"]
    first, successor = enrollment_ids(offering, "22CS001", "22CS002")
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["kumar"], offering, 2, members, members[0])
    client.force_login(section["kumar"])
    board = reverse("batches:board", args=[offering.pk])
    url = reverse("batches:transfer", args=[batch.pk])
    assert url in client.get(board).content.decode()

    response = client.post(url, {"student": first, "destination": target.pk, "replacement": successor}, follow=True)

    assert "Student transferred to Batch 2." in response.content.decode()
    assert response.request["PATH_INFO"] == board
    batch.refresh_from_db()
    assert batch.leader.roll_number == "22CS002"
    client.force_login(section["students"][0].user)
    assert client.get(reverse("projects:mine")).url == reverse("projects:detail", args=[target.project.pk])


def test_cross_mentor_transfer_waits_for_the_receiving_mentor(client, batch, section):
    offering = section["offering"]
    student_id = enrollment_ids(offering, "22CS002")[0]
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["menon"], offering, 2, members, members[0])
    board_url = reverse("batches:board", args=[offering.pk])
    student = section["students"][1].user
    client.force_login(section["kumar"])
    page = client.post(
        reverse("batches:transfer", args=[batch.pk]),
        {"student": student_id, "destination": target.pk, "reason": "Move to the accessibility project"},
        follow=True,
    )
    assert "Transfer requested." in page.content.decode()

    client.force_login(student)
    assert client.get(reverse("projects:mine")).url == reverse("projects:detail", args=[batch.project.pk])

    client.force_login(section["menon"])
    html = client.get(board_url, {"view": "requests"}).content.decode()
    assert "Move to the accessibility project" in html
    decision = re.search(r'action="([^"]+/decide/)"', html).group(1)
    client.force_login(section["kumar"])
    assert client.post(decision, {"decision": "approve"}).status_code == 403

    client.force_login(section["menon"])
    html = client.post(decision, {"decision": "approve"}, follow=True).content.decode()
    assert "Change approved." in html
    client.force_login(student)
    assert client.get(reverse("projects:mine")).url == reverse("projects:detail", args=[target.project.pk])


def test_finalising_keeps_a_pending_transfer_for_the_receiving_mentor(client, batch, section):
    offering = section["offering"]
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["menon"], offering, 2, members, members[0])
    board = reverse("batches:board", args=[offering.pk])
    student = enrollment_ids(offering, "22CS002")[0]
    client.force_login(section["kumar"])
    assert client.post(
        reverse("batches:transfer", args=[batch.pk]),
        {"student": student, "destination": target.pk, "reason": "Balance group sizes"},
    ).status_code == 302
    client.force_login(section["menon"])
    decision = re.search(r'action="([^"]+/decide/)"', client.get(board, {"view": "requests"}).content.decode()).group(1)

    client.force_login(section["kumar"])
    client.post(board, {"action": "confirm"})
    client.force_login(section["menon"])
    page = client.post(board, {"action": "confirm", "section_view": "requests"}, follow=True)
    assert "Batches finalised." in page.content.decode() and len(page.context["request_page"].object_list) == 1
    assert page.context["request_page"].object_list[0]["change"].reason == "Balance group sizes"

    approved = client.post(decision, {"decision": "approve"}, follow=True)
    assert "Change approved." in approved.content.decode()
    offering.refresh_from_db()
    assert offering.formation_status == "FINALISED"
    assert offering.confirmations.filter(confirmed=True).count() == 2
    assert offering.batches.get(members__enrollment_id=student).pk == target.pk


def test_releasing_a_student_expires_the_transfer_and_allows_another_mentor_to_add_them(client, batch, section):
    offering = section["offering"]
    leader, moved, remaining = enrollment_ids(offering, "22CS001", "22CS002", "22CS003")
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["menon"], offering, 2, members, members[0])
    client.force_login(section["kumar"])
    assert client.post(
        reverse("batches:transfer", args=[batch.pk]),
        {"student": moved, "destination": target.pk, "reason": "Balance group sizes"},
    ).status_code == 302
    response = client.post(
        reverse("batches:edit", args=[batch.pk]),
        {"number": 1, "members": [leader, remaining], "leader": leader},
        follow=True,
    )
    earlier = client.get(reverse("batches:board", args=[offering.pk]), {"view": "requests", "show": "past"})
    assert [row["change"].outcome for row in earlier.context["request_page"].object_list] == ["Expired"]

    client.force_login(section["menon"])
    response = client.post(
        reverse("batches:edit", args=[target.pk]), {"number": 2, "members": [*members, moved], "leader": members[0]}
    )
    assert response.status_code == 302
    client.force_login(section["students"][1].user)
    assert client.get(reverse("projects:mine")).url == reverse("projects:detail", args=[target.project.pk])


@pytest.mark.parametrize("submitted", [False, True], ids=["draft", "submitted"])
def test_head_approves_reassignment_of_one_batch_after_review_one_starts(client, review_world, submitted):
    world = review_world
    batch = world["b1"]
    review = world["r1"]
    evaluation_url = reverse("evaluations:form", args=[review.pk, batch.pk, "mentor"])
    board_url = reverse("batches:board", args=[world["o"].pk])
    request_url = reverse("batches:reassign", args=[batch.pk])
    incoming = world["b2"].mentor_assignment_id
    client.force_login(world["kumar"])
    evaluation = evaluations.get_or_start(world["kumar"], review, batch, "MENTOR")
    evaluation_data = {"remarks": "Notes recorded before the reassignment"}
    if submitted:
        evaluation_data.update(action="submit", **full_marks(evaluation))
    client.post(evaluation_url, evaluation_data)
    assert request_url in client.get(board_url).content.decode()
    page = client.post(request_url, {"mentor": incoming, "reason": "Share mentoring duties"}, follow=True)
    assert "Reassignment requested." in page.content.decode()

    client.force_login(world["head"])
    html = client.get(board_url, {"view": "requests"}).content.decode()
    assert "Share mentoring duties" in html
    decision = re.search(r'action="([^"]+/decide/)"', html).group(1)
    client.force_login(world["menon"])
    assert client.post(decision, {"decision": "approve"}).status_code == 403

    client.force_login(world["head"])
    assert "Change approved." in client.post(decision, {"decision": "approve"}, follow=True).content.decode()
    client.force_login(world["kumar"])
    page = client.get(board_url)
    assert page.status_code == 200
    assert request_url not in page.content.decode()
    client.force_login(world["menon"])
    assert "User EMP1090" in client.get(reverse("projects:detail", args=[batch.project.pk])).content.decode()
    evaluation_page = client.get(evaluation_url)
    assert evaluation_page.status_code == 200
    assert "Notes recorded before the reassignment" in evaluation_page.content.decode()
    if submitted:
        client.force_login(world["head"])
        progress = reverse("evaluations:progress", args=[review.pk])
        html = client.get(progress + "?state=all").content.decode()
        batch_row = html.split("Batch 1</td>", 1)[1].split("</tr>", 1)[0]
        assert "User EMP1088" in batch_row
        assert ">Submitted</span>" in batch_row
    else:
        client.force_login(world["kumar"])
        assert client.get(evaluation_url).status_code == 403


def _place_everyone(section, batch):
    offering = section["offering"]
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    other = services.create_batch(section["menon"], offering, 2, members, members[0])
    services.confirm_formation(section["kumar"], offering)
    services.confirm_formation(section["menon"], offering)
    return other


def test_make_leader_keeps_confirmations_and_works_after_review_one(batch, section):
    offering = section["offering"]
    _place_everyone(section, batch)
    successor = enrollment_ids(offering, "22CS002")[0]
    services.set_leader(section["kumar"], batch, successor)
    batch.refresh_from_db()
    offering.refresh_from_db()
    assert batch.leader.roll_number == "22CS002"
    assert offering.formation_status == "FINALISED"
    assert offering.confirmations.filter(confirmed=True).count() == 2

    services.lock_formation(offering)
    services.set_leader(section["kumar"], batch, enrollment_ids(offering, "22CS003")[0])
    batch.refresh_from_db()
    offering.refresh_from_db()
    assert batch.leader.roll_number == "22CS003"
    assert offering.formation_status == "LOCKED"
    assert offering.confirmations.filter(confirmed=True).count() == 2
    with pytest.raises(ActionNotAllowed, match="Review 1 has begun"):
        services.update_batch(
            section["kumar"], batch, 1, enrollment_ids(offering, "22CS001", "22CS002", "22CS003"), successor
        )


def test_make_leader_and_move_show_on_the_board_the_project_and_edit(client, batch, section):
    offering = section["offering"]
    _place_everyone(section, batch)  # finalised: Edit is closed, the board and the project still offer both actions
    client.force_login(section["kumar"])
    final_board = client.get(reverse("batches:board", args=[offering.pk])).content.decode()
    assert "Make leader" in final_board and ">Move</button>" in final_board
    assert client.get(reverse("batches:edit", args=[batch.pk])).status_code == 403
    services.request_reopen(section["kumar"], offering)
    services.request_reopen(section["menon"], offering)  # open again so Edit is reachable
    client.force_login(section["kumar"])
    board = client.get(reverse("batches:board", args=[offering.pk])).content.decode()
    edit = client.get(reverse("batches:edit", args=[batch.pk])).content.decode()
    project = client.get(reverse("projects:detail", args=[batch.project.pk])).content.decode()
    for page in (board, edit, project):
        assert "Make leader" in page and ">Move</button>" in page
    client.force_login(section["menon"])
    readonly = client.get(reverse("projects:detail", args=[batch.project.pk])).content.decode()
    assert "Make leader" not in readonly and ">Move</button>" not in readonly
    client.force_login(section["students"][1].user)
    own = client.get(reverse("projects:detail", args=[batch.project.pk])).content.decode()
    assert "Make leader" not in own


def test_make_leader_from_the_project_page(client, batch, section):
    offering = section["offering"]
    client.force_login(section["kumar"])
    response = client.post(
        reverse("batches:set_leader", args=[batch.pk]),
        {"leader": enrollment_ids(offering, "22CS003")[0], "return": "project"},
        follow=True,
    )
    assert response.request["PATH_INFO"] == reverse("projects:detail", args=[batch.project.pk])
    assert "User 22CS003 is the Leader of Batch 1." in response.content.decode()
    batch.refresh_from_db()
    assert batch.leader.roll_number == "22CS003"


def test_a_move_after_review_one_stays_in_the_section_as_it_was(batch, section):
    offering = section["offering"]
    second_members = enrollment_ids(offering, "22CS004", "22CS005")
    second = services.create_batch(section["kumar"], offering, 2, second_members, second_members[0])
    services.lock_formation(offering)
    moved = enrollment_ids(offering, "22CS002")[0]
    assert changes.transfer_student(section["kumar"], batch, second, moved, None) is None
    offering.refresh_from_db()
    assert offering.formation_status == "LOCKED"
    assert offering.batches.get(members__enrollment_id=moved).pk == second.pk
    with pytest.raises(ActionNotAllowed, match="at least 2"):
        changes.transfer_student(section["kumar"], batch, second, enrollment_ids(offering, "22CS003")[0], None)


def test_a_closed_project_blocks_a_move_and_still_allows_a_new_leader(batch, section):
    offering = section["offering"]
    target_members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["menon"], offering, 2, target_members, target_members[0])
    batch.project.status = "COMPLETED"
    batch.project.save(update_fields=["status"])
    with pytest.raises(ActionNotAllowed, match="closed"):
        changes.transfer_student(section["kumar"], batch, target, enrollment_ids(offering, "22CS002")[0], None, "Later")
    services.set_leader(section["kumar"], batch, enrollment_ids(offering, "22CS002")[0])
    batch.refresh_from_db()
    assert batch.leader.roll_number == "22CS002"


def test_an_ended_semester_blocks_the_leader_and_the_move(batch, section):
    offering = section["offering"]
    target_members = enrollment_ids(offering, "22CS004", "22CS005")
    target = services.create_batch(section["kumar"], offering, 2, target_members, target_members[0])
    offering.semester.status = "COMPLETED"
    offering.semester.save(update_fields=["status"])
    with pytest.raises(ActionNotAllowed, match="completed"):
        services.set_leader(section["kumar"], batch, enrollment_ids(offering, "22CS002")[0])
    with pytest.raises(ActionNotAllowed, match="completed"):
        changes.transfer_student(section["kumar"], batch, target, enrollment_ids(offering, "22CS002")[0], None)


def test_only_the_batch_mentor_names_a_current_member(batch, section):
    offering = section["offering"]
    with pytest.raises(ActionNotAllowed, match="own Batches"):
        services.set_leader(section["menon"], batch, enrollment_ids(offering, "22CS002")[0])
    with pytest.raises(ActionNotAllowed, match="Choose a student in this Batch"):
        services.set_leader(section["kumar"], batch, enrollment_ids(offering, "22CS004")[0])


def test_the_receiving_mentor_decides_a_move_on_the_destination_project(client, review_world):
    world = review_world
    source, destination = world["b1"], world["b2"]
    moved = source.members.get(enrollment__student__roll_number="22CS002")
    evaluation = evaluations.get_or_start(world["kumar"], world["r1"], source, "MENTOR")
    criterion = evaluation.rubric.sections.prefetch_related("criteria").first().criteria.first()
    mark = EvaluationMark.objects.create(evaluation=evaluation, criterion=criterion, member=moved, score=4)
    before = world["o"].formation_status
    client.force_login(world["kumar"])
    sent = client.post(
        reverse("batches:transfer", args=[source.pk]),
        {
            "student": moved.enrollment_id,
            "destination": destination.pk,
            "reason": "Join the other project",
            "return": "project",
        },
        follow=True,
    )
    assert "Transfer requested." in sent.content.decode()
    assert sent.request["PATH_INFO"] == reverse("projects:detail", args=[source.project.pk])
    client.force_login(world["menon"])
    page = client.get(reverse("projects:detail", args=[destination.project.pk])).content.decode()
    assert "Join the other project" in page and "from Batch 1" in page
    decision = re.search(r'action="([^"]+/decide/)"', page).group(1)
    approved = client.post(decision, {"decision": "approve", "return": "project"}, follow=True)
    assert "Change approved." in approved.content.decode()
    assert approved.request["PATH_INFO"] == reverse("projects:detail", args=[destination.project.pk])
    world["o"].refresh_from_db()
    moved.refresh_from_db()
    mark.refresh_from_db()
    assert world["o"].formation_status == before
    assert world["o"].confirmations.filter(confirmed=True).count() == 2
    assert moved.batch_id == destination.pk
    assert mark.evaluation_id == evaluation.pk and mark.member_id == moved.pk
    assert BatchChangeRequest.objects.get(enrollment_id=moved.enrollment_id).status == "APPROVED"


def test_transfer_student_runs_inside_a_transaction():
    assert getattr(changes.transfer_student, "__wrapped__", None) is not None
    assert getattr(changes.move_targets, "__wrapped__", None) is None


def test_an_admin_cannot_change_a_batch_they_do_not_mentor(batch, section, make_user):
    admin = make_user("EMP9001", roles=[roles.ADMIN])
    assert not can(admin, "batch.set_leader", batch)
    assert not can(admin, "batch.move_member", batch)
    with pytest.raises(ActionNotAllowed, match="own Batches"):
        services.set_leader(admin, batch, enrollment_ids(section["offering"], "22CS002")[0])


def test_naming_the_moving_student_leader_expires_the_pending_request(batch, section):
    offering = section["offering"]
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["menon"], offering, 2, members, members[0])
    moved = enrollment_ids(offering, "22CS002")[0]
    changes.transfer_student(section["kumar"], batch, target, moved, None, "Balance group sizes")
    services.set_leader(section["kumar"], batch, moved)
    request = BatchChangeRequest.objects.get(enrollment_id=moved)
    assert request.status == "EXPIRED"
    replacement = enrollment_ids(offering, "22CS003")[0]
    changes.transfer_student(section["kumar"], batch, target, moved, replacement, "Balance group sizes")
    assert BatchChangeRequest.objects.filter(enrollment_id=moved, status="PENDING").exists()


def test_closing_a_project_expires_a_pending_move(batch, section):
    offering = section["offering"]
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["menon"], offering, 2, members, members[0])
    moved = enrollment_ids(offering, "22CS002")[0]
    changes.transfer_student(section["kumar"], batch, target, moved, None, "Balance group sizes")
    batch.project.status = "COMPLETED"
    batch.project.save(update_fields=["status"])
    services.expire_project_transfers(batch.project)
    assert BatchChangeRequest.objects.get(enrollment_id=moved).status == "EXPIRED"


def test_recorded_marks_stay_with_the_review_that_gave_them(review_world):
    world = review_world
    source, destination = world["b1"], world["b2"]
    moved = source.members.select_related("enrollment__student").get(enrollment__student__roll_number="22CS002")
    source_eval = evaluations.get_or_start(world["kumar"], world["r1"], source, "MENTOR")
    dest_eval = evaluations.get_or_start(world["menon"], world["r1"], destination, "MENTOR")
    section = next(row for row in source_eval.rubric.sections.all() if row.kind == "INDIVIDUAL")
    criterion = section.criteria.first()
    EvaluationMark.objects.create(evaluation=source_eval, criterion=criterion, member=moved, score=4)
    when = timezone.now() - datetime.timedelta(days=1)
    Evaluation.objects.filter(pk__in=[source_eval.pk, dest_eval.pk]).update(status="SUBMITTED", submitted_at=when)
    changes.transfer_student(world["kumar"], source, destination, moved.enrollment_id, None, "After the review")
    pending = BatchChangeRequest.objects.get(enrollment_id=moved.enrollment_id)
    changes.decide_change(world["menon"], pending, approve=True)
    moved.refresh_from_db()
    source_eval = Evaluation.objects.select_related("rubric", "review", "batch").get(pk=source_eval.pk)
    dest_eval = Evaluation.objects.select_related("rubric", "review", "batch").get(pk=dest_eval.pk)
    assert moved.pk in {row.member.pk for row in evaluations.student_scores(source_eval)}
    assert moved.pk not in {row.member.pk for row in evaluations.student_scores(dest_eval)}


def _approve_move(world, source, destination, member, reason):
    changes.transfer_student(world["kumar"], source, destination, member.enrollment_id, None, reason)
    pending = BatchChangeRequest.objects.get(enrollment_id=member.enrollment_id)
    changes.decide_change(world["menon"], pending, approve=True)


def test_submitting_after_a_student_left_does_not_give_them_the_group_score(review_world):
    world = review_world
    source, destination = world["b1"], world["b2"]
    moved = source.members.select_related("enrollment__student").get(enrollment__student__roll_number="22CS002")
    evaluation = evaluations.get_or_start(world["kumar"], world["r1"], source, "MENTOR")
    _approve_move(world, source, destination, moved, "Before the submit")
    ReviewSeat.objects.all().delete()  # as for a Mentor's move made before those kept review seats
    evaluation = Evaluation.objects.select_related("rubric", "review", "batch").get(pk=evaluation.pk)
    evaluations.submit(world["kumar"], evaluation, service_marks(evaluation), [])
    evaluation = Evaluation.objects.select_related("rubric", "review", "batch").get(pk=evaluation.pk)
    assert moved.pk not in {row.member.pk for row in evaluations.student_scores(evaluation)}
    assert not evaluation.roster.filter(pk=moved.pk).exists()


def test_a_submitted_evaluation_still_lists_a_student_who_left_afterwards(client, review_world):
    world = review_world
    source, destination = world["b1"], world["b2"]
    moved = source.members.select_related("enrollment__student").get(enrollment__student__roll_number="22CS002")
    evaluation = evaluations.get_or_start(world["kumar"], world["r1"], source, "MENTOR")
    evaluations.submit(world["kumar"], evaluation, service_marks(evaluation), [])
    _approve_move(world, source, destination, moved, "After the submit")
    evaluation = Evaluation.objects.select_related("rubric", "review", "batch").get(pk=evaluation.pk)
    assert moved.pk in {row.member.pk for row in evaluations.student_scores(evaluation)}
    client.force_login(world["kumar"])
    page = client.get(reverse("evaluations:form", args=[world["r1"].pk, source.pk, "mentor"])).content.decode()
    assert moved.enrollment.student.user.full_name in page
    assert page.count(moved.enrollment.student.user.full_name) >= 1


def test_coming_back_keeps_a_legacy_evaluation(review_world):
    world = review_world
    source, destination = world["b1"], world["b2"]
    moved = source.members.select_related("enrollment__student").get(enrollment__student__roll_number="22CS002")
    unmarked = source.members.exclude(pk=moved.pk).first()
    evaluation = evaluations.get_or_start(world["kumar"], world["r1"], source, "MENTOR")
    section = next(row for row in evaluation.rubric.sections.all() if row.kind == "INDIVIDUAL")
    EvaluationMark.objects.create(evaluation=evaluation, criterion=section.criteria.first(), member=moved, score=4)
    Evaluation.objects.filter(pk=evaluation.pk).update(
        status="SUBMITTED", submitted_at=timezone.now() - datetime.timedelta(days=1)
    )
    _approve_move(world, source, destination, moved, "Leave after the review")
    changes.transfer_student(world["menon"], destination, source, moved.enrollment_id, None, "Come back")
    pending = BatchChangeRequest.objects.get(enrollment_id=moved.enrollment_id, status="PENDING")
    changes.decide_change(world["kumar"], pending, approve=True)
    evaluation = Evaluation.objects.select_related("rubric", "review", "batch").get(pk=evaluation.pk)
    scored = {row.member.pk for row in evaluations.student_scores(evaluation)}
    assert moved.pk in scored
    assert unmarked.pk not in scored


def test_ranking_uses_the_submission_that_included_the_student():
    from apps.rankings.services import _batch_review_averages, _chosen_score

    earlier = timezone.now() - datetime.timedelta(days=2)
    later = timezone.now() - datetime.timedelta(days=1)
    parts = {(1, 10): {5: (1, 0, 0)}, (2, 10): {5: (2, 0, 0)}}
    included = {(1, 10, 5): later, (2, 10, 5): earlier}
    assert _chosen_score(parts, included, 5, 10)[1] == 2
    averages = _batch_review_averages(
        [type("Row", (), {"review_scores": {1: 4, 2: 2}})(), type("Row", (), {"review_scores": {2: 6}})()],
        0,
    )
    assert averages == {1: 4, 2: 4}


def test_saving_a_draft_keeps_marks_of_a_student_who_left(review_world):
    world = review_world
    source, destination = world["b1"], world["b2"]
    moved = source.members.select_related("enrollment__student").get(enrollment__student__roll_number="22CS002")
    source_eval = evaluations.get_or_start(world["kumar"], world["r1"], source, "MENTOR")
    section = next(row for row in source_eval.rubric.sections.all() if row.kind == "INDIVIDUAL")
    criterion = section.criteria.first()
    EvaluationMark.objects.create(evaluation=source_eval, criterion=criterion, member=moved, score=4)
    remaining = source.members.exclude(pk=moved.pk).first()
    changes.transfer_student(world["kumar"], source, destination, moved.enrollment_id, None, "After the draft")
    pending = BatchChangeRequest.objects.get(enrollment_id=moved.enrollment_id)
    changes.decide_change(world["menon"], pending, approve=True)
    ReviewSeat.objects.all().delete()  # as for a Mentor's move made before those kept review seats
    source_eval.refresh_from_db()
    evaluations.save_draft(world["kumar"], source_eval, {(criterion.pk, remaining.pk): "3"}, [])
    assert EvaluationMark.objects.filter(evaluation=source_eval, member=moved, score=4).exists()
    assert EvaluationMark.objects.filter(evaluation=source_eval, member=remaining, score=3).exists()


def test_my_batches_picker_keeps_the_tab_and_offers_only_owned_batches(
    client, batch, section, semester, head, master, make_student
):
    offering = section["offering"]
    other_members = enrollment_ids(offering, "22CS004", "22CS005")
    other_mentor_batch = services.create_batch(section["menon"], offering, 2, other_members, other_members[0])
    make_student("22CS092", section="I")
    assignment = services.assign_mentor(
        head, semester, master["years"][4], master["cse"], master["sections"]["I"], section["kumar"].faculty
    )
    services.sync_enrollments(assignment.offering)
    second_members = enrollment_ids(assignment.offering, "22CS091", "22CS092")
    second_batch = services.create_batch(section["kumar"], assignment.offering, 1, second_members, second_members[0])

    client.force_login(section["kumar"])
    url = reverse("projects:detail", args=[batch.project.pk])
    html = client.get(url + "?tab=progress").content.decode()
    target = reverse("projects:detail", args=[second_batch.project.pk]) + "?tab=progress"
    excluded = reverse("projects:detail", args=[other_mentor_batch.project.pk])
    assert f'<option value="{target}">Batch 1</option>' in html
    assert f'<optgroup label="{assignment.offering}">' in html
    assert f'<option value="{excluded}' not in html
