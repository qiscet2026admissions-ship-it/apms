"""Adding and removing students once Batches are finalised: the Mentor asks, the Head or Admin acts."""

import pytest
from django.urls import reverse

from apps.academics import services as academics
from apps.academics.models import Student
from apps.batches import changes, services
from apps.batches.models import BatchChangeRequest, BatchConfirmation, StudentEnrollment
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.evaluations import services as evaluations
from apps.notifications.models import Notification
from conftest import enrollment_ids, service_marks


@pytest.fixture
def finalised(review_world, make_student):
    """Batch 1 (Kumar: 22CS001 Leader, 002, 003) after Review 1 began, and a late student with no Batch."""
    return {**review_world, "late": make_student("22CS077")}


def _id(world, roll):
    return enrollment_ids(world["o"], roll)[0]


def _remove_page(client, world, user):
    client.force_login(user)
    return client.get(reverse("batches:remove_student", args=[world["b1"].pk]))


def _rolls(batch):
    return sorted(batch.members.values_list("enrollment__student__roll_number", flat=True))


def test_removal_waits_for_approval_and_keeps_the_college_record(client, finalised):
    w = finalised
    client.force_login(w["kumar"])
    url = reverse("batches:remove_student", args=[w["b1"].pk])
    page = client.post(url, {"student": _id(w, "22CS002"), "cause": "DETAINED"}, follow=True)
    assert "Removal requested." in page.content.decode() and page.context["section_view"] == "requests"
    assert _rolls(w["b1"]) == ["22CS001", "22CS002", "22CS003"]
    change = BatchChangeRequest.objects.get(kind="REMOVE")
    with pytest.raises(ActionNotAllowed):
        changes.decide_change(w["kumar"], change, approve=True)
    changes.decide_change(w["head"], change, approve=True)
    assert _rolls(w["b1"]) == ["22CS001", "22CS003"]
    student = Student.objects.get(roll_number="22CS002")
    assert student.status == "ACTIVE"
    assert student.enrollments.get(offering=w["o"]).eligibility == "INELIGIBLE"
    board = client.get(reverse("batches:board", args=[w["o"].pk]), {"student": student.roll_number})
    assert board.context["open_pane"] == "not-eligible"
    html = board.content.decode().split('data-pane-id="not-eligible"', 1)[1].split("</ul>", 1)[0]
    assert student.roll_number in html and "Detained" in html
    assert student.pk not in {row["student"].pk for row in board.context["add_rows"]}


def test_a_missing_student_is_added_after_approval(client, finalised, make_user):
    w = finalised
    client.force_login(w["kumar"])
    url = reverse("batches:add_student", args=[w["b1"].pk])
    form = client.get(url).context["form"]
    assert [s.roll_number for s in form.fields["student"].queryset] == ["22CS077"]
    client.post(url, {"student": w["late"].pk, "reason": "Joined late"})
    change = BatchChangeRequest.objects.get(kind="ADD")
    assert Notification.objects.filter(user=w["head"], title="Student addition needs your decision").exists()
    changes.decide_change(make_user(roles=[roles.ADMIN]), change, approve=True)
    assert "22CS077" in _rolls(w["b1"])
    assert "already has a Batch" in client.get(url).content.decode()


def test_find_says_where_a_missing_student_is(client, finalised, make_student, make_user):
    w = finalised
    make_student("22CS078", status="DETAINED")
    make_student("22CS079", section="I")
    url = reverse("batches:add_student", args=[w["b1"].pk])

    def find(user, roll):
        client.force_login(user)
        found = client.get(url, {"roll": roll}).context["found"]
        return found["text"], found.get("action", {}).get("label")

    admin = make_user(roles=[roles.ADMIN])
    expected = [
        ("22cs004", "is in Batch 2", "Move to Batch 1"),
        ("22CS078", "is Detained", "Change status"),
        ("22CS079", "not in this Section", "Edit student record"),
        ("NOPE", "No student has", "Add student record"),
        ("22CS002", "already in this Batch", None),
        ("22CS077", "can be added above", None),
    ]
    for roll, text, action in expected:
        for user, label in ((admin, action), (w["kumar"], None), (w["head"], None)):
            result = find(user, roll)
            assert text in result[0] and result[1] == label
    assert client.get(url, {"roll": "22CS077"}).context["form"].initial["student"] == w["late"].pk
    client.force_login(admin)
    move = client.get(client.get(url, {"roll": "22CS005"}).context["found"]["action"]["href"])
    values = {field["name"]: field["value"] for field in move.context["fields"]}
    assert values == {"student": str(_id(w, "22CS005")), "destination": str(w["b1"].pk)}


def test_declining_changes_nothing(finalised):
    w = finalised
    enrollment = w["o"].enrollments.get(student__roll_number="22CS002")
    change = changes.request_removal(w["kumar"], w["b1"], enrollment.pk, "DETAINED")
    changes.decide_change(w["head"], change, approve=False)
    enrollment.refresh_from_db()
    assert "22CS002" in _rolls(w["b1"]) and enrollment.eligibility == "ELIGIBLE"


def test_removal_rules(finalised):
    w = finalised
    ask = lambda *args, **kw: changes.request_removal(w["kumar"], w["b1"], *args, **kw)  # noqa: E731
    with pytest.raises(ActionNotAllowed, match="Enter a reason"):
        ask(_id(w, "22CS002"), "OTHER")
    with pytest.raises(ActionNotAllowed, match="new Leader"):
        ask(_id(w, "22CS001"), "DISCONTINUED")
    with pytest.raises(ActionNotAllowed):
        changes.request_removal(w["menon"], w["b1"], _id(w, "22CS002"), "DETAINED")
    change = ask(_id(w, "22CS001"), "DISCONTINUED", replacement_id=_id(w, "22CS003"))
    with pytest.raises(ActionNotAllowed, match="pending request"):
        ask(_id(w, "22CS001"), "DISCONTINUED", replacement_id=_id(w, "22CS003"))
    changes.decide_change(w["head"], change, approve=True)
    w["b1"].refresh_from_db()
    assert w["b1"].leader.roll_number == "22CS003"
    with pytest.raises(ActionNotAllowed, match="at least 2"):
        ask(_id(w, "22CS002"), "DETAINED")


def test_a_student_with_marks_cannot_be_removed(client, finalised):
    w = finalised
    evaluation = evaluations.get_or_start(w["kumar"], w["r1"], w["b1"], "MENTOR")
    evaluations.submit(w["kumar"], evaluation, service_marks(evaluation), [])
    for actor in (w["kumar"], w["head"]):
        with pytest.raises(ActionNotAllowed, match="review marks"):
            changes.request_removal(actor, w["b1"], _id(w, "22CS002"), "DETAINED")
        assert "Every student in this Batch has review marks" in _remove_page(client, w, actor).content.decode()
    students = client.get(reverse("batches:board", args=[w["o"].pk]), {"view": "students"}).content.decode()
    assert f"student={_id(w, '22CS002')}" not in students and f"student={_id(w, '22CS005')}" in students


def _act(client, world, user, roll, **data):
    client.force_login(user)
    url = reverse("batches:find_action", args=[world["b1"].pk])
    return client.post(url, {"roll": roll, "reason": "Works on this project", **data}, follow=True)


def test_a_mentor_asks_for_a_student_and_their_mentor_decides(client, finalised):
    w = finalised
    page = _act(client, w, w["kumar"], "22CS005")
    assert "Transfer requested." in page.content.decode()
    assert page.context["request_page"].object_list[0]["waiting_for"] == w["menon"].full_name
    change = BatchChangeRequest.objects.get(kind="TRANSFER")
    assert not can(w["kumar"], "batch.decide_change", change) and can(w["kumar"], "batch.withdraw_change", change)
    assert Notification.objects.filter(user=w["menon"], title="Student transfer needs your decision").exists()
    changes.decide_change(w["menon"], change, approve=True)
    assert "22CS005" in _rolls(w["b1"])
    assert Notification.objects.filter(user=w["kumar"], title="Student transfer approved").exists()


def test_one_click_on_the_card_adds_or_asks(client, finalised):
    w = finalised
    board = reverse("batches:board", args=[w["o"].pk])
    client.force_login(w["kumar"])
    rows = {r["student"].roll_number: r for r in client.get(board, {"view": "batches"}).context["add_rows"]}
    assert next(iter(rows)) == "22CS077" and "batch" not in rows["22CS077"] and rows["22CS004"]["leader"]
    url = reverse("batches:quick_add", args=[w["b1"].pk])
    for roll, kind, who in (("22CS077", "ADD", "the Head or Admin"), ("22CS005", "TRANSFER", w["menon"].full_name)):
        data = {"student": rows[roll]["student"].pk, "reason": "Missing from this Batch", "section_view": "batches"}
        page = client.post(url, data, follow=True)
        assert page.context["section_view"] == "batches" and f"Waiting for {who}." in page.content.decode()
        assert BatchChangeRequest.objects.get(kind=kind).enrollment.student.roll_number == roll
    assert {r["student"].roll_number for r in page.context["add_rows"] if r["waiting"]} == {"22CS077", "22CS005"}

    remove = reverse("batches:remove_student", args=[w["b1"].pk])
    data = {"student": _id(w, "22CS002"), "cause": "DETAINED", "return": "board", "section_view": "batches"}
    page = client.post(remove, data, follow=True)
    assert page.context["section_view"] == "batches" and "Removal waiting" in page.content.decode()
    client.force_login(w["menon"])
    assert client.post(url, {"student": 1}).status_code == 403


def test_asking_for_a_leader_names_the_next_one(client, finalised):
    w = finalised
    assert "Choose" in _act(client, w, w["kumar"], "22CS004").content.decode()
    assert not BatchChangeRequest.objects.exists()
    _act(client, w, w["kumar"], "22CS004", replacement=_id(w, "22CS006"))
    changes.decide_change(w["head"], BatchChangeRequest.objects.get(), approve=True)
    w["b2"].refresh_from_db()
    assert w["b2"].leader.roll_number == "22CS006" and "22CS004" in _rolls(w["b1"])


def test_the_head_moves_a_found_student_at_once(client, finalised):
    w = finalised
    page = _act(client, w, w["head"], "22CS005")
    assert "Student moved to Batch 1." in page.content.decode() and "22CS005" in _rolls(w["b1"])
    assert BatchChangeRequest.objects.get().decided_by == w["head"]


def test_a_record_problem_goes_to_admin_once_a_day(client, finalised, make_student, make_user):
    w = finalised
    admin = make_user(roles=[roles.ADMIN])
    student = make_student("22CS078", status="DETAINED")
    assert "Sent to Admin." in _act(client, w, w["kumar"], "22CS078").content.decode()
    note = Notification.objects.get(user=admin, notification_type="student.record")
    assert note.link == reverse("academics:student_status", args=[student.pk])
    assert "is Detained" in note.message and "Works on this project" in note.message
    assert "already told" in _act(client, w, w["kumar"], "22CS078").content.decode()
    client.force_login(w["menon"])
    assert client.post(reverse("batches:find_action", args=[w["b1"].pk]), {"roll": "NOPE"}).status_code == 403


@pytest.mark.parametrize("role", [roles.HEAD, roles.ADMIN])
def test_head_and_admin_change_members_at_once(client, finalised, make_user, role):
    w = finalised
    user = w["head"] if role == roles.HEAD else make_user(roles=[role])
    client.force_login(user)
    board = client.get(reverse("batches:board", args=[w["o"].pk]), {"view": "batches"}).content.decode()
    add, remove = (reverse(f"batches:{name}_student", args=[w["b1"].pk]) for name in ("add", "remove"))
    assert add in board and remove in board and "data-remove=" in board
    client.post(add, {"student": w["late"].pk, "reason": "Missed at formation"})
    page = client.post(remove, {"student": _id(w, "22CS002"), "cause": "WRONG_BATCH"}, follow=True)
    assert _rolls(w["b1"]) == ["22CS001", "22CS003", "22CS077"]
    assert "Student removed." in page.content.decode()
    assert {change.decided_by for change in BatchChangeRequest.objects.all()} == {user}
    assert Notification.objects.filter(user=w["kumar"], title="Student removal approved").exists()
    # A student put in the wrong Batch still needs one.
    assert StudentEnrollment.objects.get(pk=_id(w, "22CS002")).eligibility == "ELIGIBLE"


def test_while_formation_is_open_the_mentor_edits_and_the_head_can_act(client, section, batch, head):
    offering = section["offering"]
    client.force_login(section["kumar"])
    assert client.get(reverse("batches:remove_student", args=[batch.pk])).status_code == 403
    members = enrollment_ids(offering, "22CS004", "22CS005")
    services.create_batch(section["menon"], offering, 2, members, members[0])
    BatchConfirmation.objects.create(offering=offering, mentor_assignment=batch.mentor_assignment, confirmed=True)
    student = Student.objects.get(roll_number="22CS006")
    changes.request_addition(head, batch, student.pk, "Left out")
    assert batch.members.count() == 4
    assert not offering.confirmations.filter(confirmed=True).exists()


def test_discontinued_removal_stays_out_of_unassigned_during_formation(client, section, batch, make_user):
    offering = section["offering"]
    enrollment = offering.enrollments.get(student__roll_number="22CS002")
    student = enrollment.student
    admin = make_user(roles=[roles.ADMIN])
    client.force_login(admin)
    index = reverse("batches:formation")
    unassigned_before = client.get(index).context["year_totals"]["unassigned"]
    remove = reverse("batches:remove_student", args=[batch.pk])
    client.post(remove, {"student": enrollment.pk, "cause": "DISCONTINUED"})
    assert "22CS002" not in _rolls(batch)
    student.refresh_from_db()
    assert student.status == "ACTIVE" and student.user.is_active

    # Older board visits could reset the enrolment to Eligible after the removal.
    offering.enrollments.filter(pk=enrollment.pk).update(eligibility="ELIGIBLE")
    page = client.get(index, {"open": offering.year_id, "focus": "unassigned", "q": student.roll_number})
    assert page.context["year_totals"]["unassigned"] == unassigned_before
    assert student.pk not in {row["student"].pk for row in page.context["selection_rows"]}
    hit = next(row for row in page.context["search_results"] if row.get("student") == student)
    assert hit["removal_reason"] == "Discontinued"
    assert [action["label"] for action in hit["actions"]] == ["Open"]

    board = client.get(hit["actions"][0]["href"])
    assert board.context["open_pane"] == "not-eligible"
    html = board.content.decode().split('data-pane-id="not-eligible"', 1)[1].split("</ul>", 1)[0]
    assert student.roll_number in html and "Discontinued" in html
    enrollment.refresh_from_db()
    assert enrollment.eligibility == "INELIGIBLE"
    with pytest.raises(ActionNotAllowed, match="not eligible"):
        services.allocate_unassigned(admin, batch, [enrollment.pk])
    with pytest.raises(ActionNotAllowed):
        changes.request_addition(admin, batch, student.pk, "Add again")


def test_reactivated_student_can_rejoin_after_a_detained_removal(section, batch, make_user):
    offering = section["offering"]
    enrollment = offering.enrollments.get(student__roll_number="22CS002")
    student = enrollment.student
    admin = make_user(roles=[roles.ADMIN])
    changes.request_removal(admin, batch, enrollment.pk, "DETAINED")
    academics.change_student_status(admin, student, "DETAINED")
    academics.change_student_status(admin, student, "ACTIVE")

    assert changes.students_without_batch(offering).filter(pk=student.pk).exists()
    changes.request_addition(admin, batch, student.pk, "Reactivated")
    assert "22CS002" in _rolls(batch)
