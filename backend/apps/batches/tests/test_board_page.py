"""The simplified Form Batches board: one progress strip, a New Batch picker, one Batches list."""

import re

import pytest
from django.urls import reverse

from apps.batches import services
from conftest import enrollment_ids


@pytest.fixture
def board(client, section):
    o = section["offering"]
    return {**section, "url": reverse("batches:board", args=[o.pk]), "o": o}


def _html(client, user, url):
    client.force_login(user)
    return client.get(url).content.decode()


def _batch(section, mentor, number, rolls):
    o = section["offering"]
    ids = enrollment_ids(o, *rolls)
    return services.create_batch(section[mentor], o, number, ids, ids[0])


def test_progress_is_said_once(client, board):
    _batch(board, "kumar", 1, ["22CS001", "22CS002"])
    html = _html(client, board["kumar"], board["url"])
    assert "<strong>2</strong> / 6 assigned" in html and "to place" not in html
    assert 'aria-valuenow="2"' in html
    assert "eligible students are not in a Batch" not in html  # said by the bar, not repeated
    assert 'data-auto="false" data-compact="true"' in html and "Find the evidence" not in html


def test_other_problems_still_show(client, board):
    o = board["o"]
    batch = _batch(board, "kumar", 1, ["22CS001", "22CS002"])
    batch.members.filter(enrollment__student__roll_number="22CS002").delete()  # leaves a 1-student Batch
    html = _html(client, board["kumar"], board["url"])
    assert "Batch 1 has 1 student; it needs 2–6." in html
    assert o.formation_status == "OPEN"


def test_new_batch_picker_has_one_leader_choice_per_row_shown_only_when_ticked(client, board):
    html = _html(client, board["kumar"], board["url"])
    assert html.count('class="small text-secondary pick-leader text-nowrap"') == 6
    assert "data-picker" in html and "data-pick-status" in html and 'data-min="2"' in html and 'data-max="6"' in html
    css = reverse("dashboard:home") and open("static/css/app.css").read()
    assert ".is-enhanced .pick-row:not(.is-picked) .pick-leader { visibility: hidden; }" in css


def test_batches_are_one_list_with_mine_first(client, board):
    _batch(board, "menon", 1, ["22CS001", "22CS002"])
    _batch(board, "kumar", 2, ["22CS003", "22CS004"])
    html = _html(client, board["kumar"], board["url"])
    assert "Other Mentors" not in html and "My Batches</h2>" not in html
    assert html.index("Batch 2</strong>") < html.index("Batch 1</strong>")  # own Batch first
    batch1 = html[html.index("Batch 1</strong>") :][:400]
    assert "User EMP1090" in batch1  # another Mentor's Batch names its Mentor
    assert 'class="card card-sm batch-card' not in html  # no cards inside the card


def test_only_own_batches_have_edit(client, board):
    mine = _batch(board, "kumar", 1, ["22CS001", "22CS002"])
    theirs = _batch(board, "menon", 2, ["22CS003", "22CS004"])
    html = _html(client, board["kumar"], board["url"])
    assert reverse("batches:edit", args=[mine.pk]) in html
    assert reverse("batches:edit", args=[theirs.pk]) not in html


def test_head_sees_who_is_not_in_a_batch_without_a_picker(client, board, head):
    _batch(board, "kumar", 1, ["22CS001", "22CS002"])
    html = _html(client, head, board["url"])
    assert "Unassigned</h2>" in html and "22CS003" in html
    assert (
        'class="card" data-picker' not in html and "Create Batch" not in html and "Confirm Batches</button>" not in html
    )


def test_finalised_board_offers_reopen_and_no_picker(client, board):
    _batch(board, "kumar", 1, ["22CS001", "22CS002", "22CS003"])
    _batch(board, "menon", 2, ["22CS004", "22CS005", "22CS006"])
    services.confirm_formation(board["kumar"], board["o"])
    services.confirm_formation(board["menon"], board["o"])
    html = _html(client, board["kumar"], board["url"])
    assert "Reopen Batches" in html and 'class="card" data-picker' not in html
    assert "Finalised" in html and "All mentors must agree." in html
    assert re.search(r'class="col-12"', html)  # Batches take the full width when nobody is left to place


def test_empty_board_shows_only_the_picker(client, board):
    html = _html(client, board["kumar"], board["url"])
    assert "New Batch</h2>" in html and "Select 2–6 students." in html
    assert "No Batches yet" not in html and 'card-title">Batches</h2>' not in html


# ------------------------------------------------------------- second cut


def test_confirmation_reset_is_shown_after_a_mentor_confirms(client, board):
    _batch(board, "kumar", 1, ["22CS001", "22CS002", "22CS003"])
    _batch(board, "menon", 2, ["22CS004", "22CS005", "22CS006"])
    assert "Changes reset confirmations." not in _html(client, board["kumar"], board["url"])
    assert not services.confirm_formation(board["kumar"], board["o"])
    html = _html(client, board["kumar"], board["url"])
    assert "Changes reset confirmations." in html
    assert 'name="action" value="confirm"' not in html


def test_batch_number_is_automatic_and_can_be_changed(client, board):
    _batch(board, "kumar", 1, ["22CS001", "22CS002"])
    html = _html(client, board["kumar"], board["url"])
    assert "Create Batch <span data-number-label>2</span>" in html
    assert '<details class="disclosure mt-2 small">' in html  # tucked away by default
    assert 'name="number" id="number" value="2"' in html


def test_a_failed_create_keeps_the_number_field_open(client, board):
    o = board["o"]
    client.force_login(board["kumar"])
    ids = enrollment_ids(o, "22CS001")  # one student: too few
    html = client.post(
        board["url"], {"action": "create", "number": 7, "members": ids, "leader": ids[0]}
    ).content.decode()
    assert "A Batch needs 2–6 students" in html
    assert re.search(r'<details class="disclosure mt-2 small" open>', html)
    assert "Create Batch <span data-number-label>7</span>" in html


def test_each_batch_is_one_line_until_opened(client, board):
    _batch(board, "kumar", 1, ["22CS001", "22CS002", "22CS003"])
    html = _html(client, board["kumar"], board["url"])
    row = html[html.index('<details class="list-group-item disclosure') :]
    row = row[: row.index("</details>")]
    summary = row[: row.index("</summary>")]
    assert "Batch 1</strong>" in summary and "3 students · Leader User 22CS001" in summary
    assert "22CS002" not in summary and "22CS002" in row  # members inside, shown when opened
    assert "Batches</h2>" in html and 'Batches <span class="badge' not in html  # no count badge


def test_ineligible_member_is_flagged_once_on_the_closed_row(client, board):
    batch = _batch(board, "kumar", 1, ["22CS001", "22CS002", "22CS003"])
    for m in batch.members.all()[:2]:  # Detained students stop being eligible when the board syncs
        m.enrollment.student.status = "DETAINED"
        m.enrollment.student.save()
    html = _html(client, board["kumar"], board["url"])
    assert html.count("Ineligible members") == 1


# ---------------------------------------------------- Edit Batch matches the board


def test_edit_batch_uses_the_same_picker(client, board):
    batch = _batch(board, "kumar", 1, ["22CS001", "22CS002"])
    html = _html(client, board["kumar"], reverse("batches:edit", args=[batch.pk]))
    assert 'data-picker data-min="2" data-max="6"' in html and "data-pick-status" in html and "data-create" in html
    assert html.count('class="small text-secondary pick-leader text-nowrap"') == 6  # 2 members + 4 who can be added
    assert "data-filter-students" in html and "Unassigned</div>" in html
    assert 'data-auto="false" data-compact="true"' in html
    assert "js/batch-picker.js" in html


def test_board_and_edit_share_one_script(client, board):
    html = _html(client, board["kumar"], board["url"])
    assert "js/batch-picker.js" in html and "function update()" not in html  # no inline copy left
    with open("static/js/batch-picker.js") as f:
        script = f.read()
    assert "[data-picker]" in script and "selected" in script and "minimum" in script
