"""Pasted batch text: three formats, detection, and validation."""

from apps.batches.paste import number_drafts, parse_paste, validate_drafts


def _rolls(*rolls, eligible=True):
    return {roll: {"eligible": eligible, "enrollment_id": index + 1} for index, roll in enumerate(rolls)}


def test_one_batch_per_line_and_a_marked_leader():
    kind, drafts = parse_paste("22CS001* 22CS002 22CS003\n22CS004 22CS005")
    assert kind == "lines"
    assert drafts[0].leader == "22CS001"
    assert drafts[0].rolls == ["22CS001", "22CS002", "22CS003"]
    assert drafts[1].leader is None and len(drafts[1].rolls) == 2


def test_blank_lines_split_batches_and_the_first_student_can_lead():
    text = "22CS001\n22CS002\n\n22CS003\n22CS004\n"
    kind, drafts = parse_paste(text, first_is_leader=True)
    assert kind == "students"
    assert [d.leader for d in drafts] == ["22CS001", "22CS003"]
    assert [len(d.rolls) for d in drafts] == [2, 2]


def test_an_explicit_leader_wins_over_the_checkbox():
    kind, drafts = parse_paste("1\t22CS001\t\n1\t22CS002\tyes\n", first_is_leader=True)
    assert kind == "columns"
    assert drafts[0].number == 1
    assert drafts[0].leader == "22CS002"
    assert drafts[0].rolls == ["22CS001", "22CS002"]


def test_validation_reports_duplicates_size_and_leaders():
    _, drafts = parse_paste("22CS003\n22CS001 22CS003 22CS090 22CS002")
    number_drafts(drafts, used_numbers=set())
    roster = _rolls("22CS001", "22CS002", "22CS003")
    roster["22CS090"] = {"eligible": False, "enrollment_id": 9}
    checked = validate_drafts(drafts, roster, taken={"22CS002": 4}, used_numbers=set(), min_size=2)
    flat = " ".join(error for row in checked for error in row["errors"])
    assert "at least 2" in flat
    assert "listed more than once" in flat
    assert "not eligible" in flat
    assert "already belongs to Batch 4" in flat
    assert "Choose a Batch Leader" in flat


def test_duplicate_roll_on_one_line_is_reported():
    _, drafts = parse_paste("22CS001 22CS002 22cs002", first_is_leader=True)
    number_drafts(drafts, set())
    rows = validate_drafts(drafts, _rolls("22CS001", "22CS002"), {}, set())
    assert rows[0]["errors"] == ["22CS002 is listed more than once."]


def test_numbered_batch_line_keeps_both_roll_numbers():
    _, drafts = parse_paste("1 22CS001 22CS002", first_is_leader=True)
    assert drafts[0].number == 1 and drafts[0].rolls == ["22CS001", "22CS002"]
