"""The Requests tab: whose turn it is, and what each person can do about a waiting request."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.batches import changes, services
from apps.batches.models import BatchChangeRequest
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.notifications.models import Notification, ReminderHistory
from conftest import enrollment_ids


@pytest.fixture
def transfer(section, batch):
    offering = section["offering"]
    members = enrollment_ids(offering, "22CS004", "22CS005", "22CS006")
    target = services.create_batch(section["menon"], offering, 2, members, members[0])
    moved = enrollment_ids(offering, "22CS002")[0]
    return changes.transfer_student(section["kumar"], batch, target, moved, None, "Fits the other project")


def _row(client, user, change):
    client.force_login(user)
    response = client.get(reverse("batches:board", args=[change.offering_id]), {"view": "requests"})
    return response, response.context["request_page"].object_list[0]


def _a_day_later():
    ReminderHistory.objects.update(last_sent_at=timezone.now() - datetime.timedelta(hours=25))


def _values(row):
    return {cell["label"]: cell["value"] for cell in row["cells"] if cell["value"]}


def _allowed(row):
    return [name for name in ("decide", "withdraw", "remind") if row[f"may_{name}"]]


def test_each_person_sees_their_own_actions(client, section, transfer, head, make_user):
    page, row = _row(client, section["menon"], transfer)
    assert _allowed(row) == ["decide"] and page.context["decide_count"] == 1
    values = _values(row)
    assert (values["From size after"], values["To size after"]) == ("2 students", "4 students")
    assert (values["From Batch"], values["To Batch"], values["Roll no."]) == (1, 2, "22CS002")
    assert values["Waiting for"] == "You" and "Status" not in values and "Decision by" not in values
    assert _allowed(_row(client, section["kumar"], transfer)[1]) == ["withdraw", "remind"]
    for overseer in (head, make_user(roles=[roles.ADMIN])):
        row = _row(client, overseer, transfer)[1]
        assert _allowed(row) == ["decide", "remind"] and not row["is_mine"]


def test_requests_have_their_own_tab_with_a_count(client, section, transfer):
    client.force_login(section["menon"])
    url = reverse("batches:board", args=[transfer.offering_id])
    batches = client.get(url, {"view": "batches"}).content.decode()
    assert "Fits the other project" not in batches and 'class="tab-count is-mine">1<' in batches
    # A Mentor of one Section skips the list and lands on the decision.
    assert client.get(reverse("batches:formation")).url == f"{url}?view=requests"
    client.force_login(section["kumar"])
    assert client.get(reverse("batches:formation")).url == url


def test_the_mentor_who_asked_can_withdraw(client, section, transfer, make_user):
    url = reverse("batches:withdraw_change", args=[transfer.pk])
    for other in (section["menon"], make_user(roles=[roles.ADMIN])):
        assert not can(other, "batch.withdraw_change", transfer)
        client.force_login(other)
        client.post(url)
        transfer.refresh_from_db()
        assert transfer.status == "PENDING"
    client.force_login(section["kumar"])
    page = client.post(url, {"section_view": "requests"}, follow=True)
    assert page.context["section_view"] == "requests" and "Request withdrawn." in page.content.decode()
    transfer.refresh_from_db()
    assert transfer.outcome == "Withdrawn" and transfer.batch.members.count() == 3
    with pytest.raises(ActionNotAllowed, match="already been decided"):
        changes.decide_change(section["menon"], transfer, approve=True)
    # The student is free to be asked for again.
    again = changes.transfer_student(
        section["kumar"], transfer.batch, transfer.destination, transfer.enrollment_id, None, "Second try"
    )
    assert again.status == BatchChangeRequest.Status.PENDING


def test_the_decider_is_told_once_a_day(client, section, transfer, head):
    told = Notification.objects.filter(user=section["menon"], notification_type="batch.change")
    assert told.count() == 1 and "view=requests" in told[0].link
    assert _row(client, head, transfer)[1]["told_at"]
    with pytest.raises(ActionNotAllowed, match="last 24 hours"):
        changes.remind_deciders(head, transfer)
    _a_day_later()
    client.force_login(section["kumar"])
    page = client.post(
        reverse("batches:remind_change", args=[transfer.pk]), {"section_view": "requests"}, follow=True
    )
    assert "Reminder sent." in page.content.decode() and told.count() == 2


def test_the_decision_is_sent_back_to_the_mentor_who_asked(section, transfer):
    changes.decide_change(section["menon"], transfer, approve=False)
    note = Notification.objects.get(user=section["kumar"], notification_type="batch.change")
    assert note.title == "Student transfer declined"


@pytest.mark.parametrize("role", [roles.HEAD, roles.ADMIN])
@pytest.mark.parametrize("decision", ["approve", "decline"])
def test_head_and_admin_decide_a_transfer_for_the_mentor(client, section, transfer, head, make_user, role, decision):
    user = head if role == roles.HEAD else make_user(roles=[role])
    client.force_login(user)
    url = reverse("batches:decide_change", args=[transfer.pk])
    page = client.post(url, {"decision": decision, "section_view": "requests"}, follow=True)
    transfer.refresh_from_db()
    approved = decision == "approve"
    assert transfer.status == ("APPROVED" if approved else "DECLINED") and transfer.decided_by == user
    assert transfer.destination.members.filter(enrollment_id=transfer.enrollment_id).exists() == approved
    assert not page.context["request_page"].object_list
    page = client.get(reverse("batches:board", args=[transfer.offering_id]), {"view": "requests", "show": "past"})
    assert _values(page.context["request_page"].object_list[0])["Decision by"] == user.full_name
    for mentor in (section["kumar"], section["menon"]):
        note = Notification.objects.filter(user=mentor, notification_type="batch.change").first()
        assert note.title == f"Student transfer {transfer.status.lower()}" and user.full_name in note.message


def test_admin_decides_a_reassignment(client, section, batch, make_user):
    target = changes.reassignment_candidates(batch).get(faculty__user=section["menon"])
    change = changes.request_reassignment(section["kumar"], batch, target, "Leave")
    changes.decide_change(make_user(roles=[roles.ADMIN]), change, approve=True)
    batch.refresh_from_db()
    assert batch.mentor_assignment == target


def test_a_reassignment_goes_to_the_head(client, section, batch, head):
    target = changes.reassignment_candidates(batch).get(faculty__user=section["menon"])
    change = changes.request_reassignment(section["kumar"], batch, target, "Leave")
    assert Notification.objects.filter(user=head, notification_type="batch.change").count() == 1
    row = _row(client, head, change)[1]
    assert _allowed(row) == ["decide"]
    values = _values(row)
    assert (values["From size after"], values["To size after"]) == ("0 Batches", "1 Batch") and "Student" not in values
    _a_day_later()
    client.force_login(head)
    client.post(reverse("batches:remind_change", args=[change.pk]))
    assert Notification.objects.filter(user=head, notification_type="batch.change").count() == 1


def test_current_and_past_requests_are_separate_and_paged(client, section, transfer, monkeypatch):
    monkeypatch.setattr("apps.batches.workspace.REQUESTS_PER_PAGE", 2)
    old = [
        BatchChangeRequest.objects.create(
            offering=transfer.offering, kind="TRANSFER", status="DECLINED", batch=transfer.batch, batch_number=1,
            destination=transfer.destination, destination_number=2, outgoing=transfer.outgoing,
            incoming=transfer.incoming, enrollment=transfer.enrollment, reason=f"Earlier {n}",
        )
        for n in range(3)
    ]
    client.force_login(section["menon"])
    url = reverse("batches:board", args=[transfer.offering_id])

    def shown(**query):
        page = client.get(url, {"view": "requests", **query})
        return page, [row["change"].pk for row in page.context["request_page"].object_list]

    current, keys = shown()
    assert keys == [transfer.pk] and not current.context["request_past"]
    assert "show=past" in current.content.decode()
    first, keys = shown(show="past")
    assert keys == [old[2].pk, old[1].pk] and "view=requests&amp;show=past&page=2" in first.content.decode()
    assert "Fits the other project" not in first.content.decode()
    assert shown(show="past", page=2)[1] == [old[0].pk]
    # A notification opens the list and page its request is on.
    assert shown(request=old[0].pk)[1] == [old[0].pk]
    assert shown(request=transfer.pk)[1] == shown(request="x", page="x")[1] == [transfer.pk]
    every = client.get(reverse("batches:changes"), {"show": "past"}).context
    assert every["request_page"].paginator.count == 3 and _values(every["request_page"].object_list[0])["Section"]
