"""Turn pasted batch text into drafts. Three formats, detected from the text.

- One batch per line: roll numbers separated by spaces or commas. A leading integer is the batch
  number. A roll ending in * is the leader.
- One student per line, with a blank line between batches.
- Excel-style columns: batch number, roll number, leader. The leader cell may be yes/1 or a roll.
"""

import re
from dataclasses import dataclass, field

_ROLL = re.compile(r"[A-Za-z]")
_YES = {"y", "yes", "true", "leader", "l", "x", "1"}
_NO = {"n", "no", "false", "0"}
_HEADER = {"batch", "batch number", "number", "#", "batch no", "batch no."}


@dataclass
class Draft:
    number: int | None = None
    rolls: list[str] = field(default_factory=list)
    leader: str | None = None
    conflict: bool = False


def _cells(line):
    if "\t" in line:
        return [part.strip() for part in line.split("\t") if part.strip()]
    if "," in line:
        return [part.strip() for part in line.split(",") if part.strip()]
    return line.split()


def _is_roll(token):
    token = token.rstrip("*")
    return bool(_ROLL.search(token)) or (token.isdigit() and len(token) >= 4)


def _batch_no(token):
    if token.isascii() and token.isdecimal() and len(token) <= 3 and int(token) >= 1:
        return int(token)
    return None


def _strip_leader(token):
    if token.endswith("*") and _is_roll(token[:-1]):
        return token[:-1], True
    return token, False


def _leader_cell(token):
    """A leader column is yes/no, or a roll number naming the leader."""
    flag = token.rstrip("*").lower()
    return flag in _YES or flag in _NO or _is_roll(flag)


def _looks_columnar(lines):
    """Every content line is a batch number plus one roll, and optionally a leader cell."""
    numbers = []
    marked_format = False
    for line in lines:
        if not line.strip():
            return False
        cells = _cells(line)
        if cells and cells[0].lower() in _HEADER:
            marked_format = True
            continue
        if len(cells) not in (2, 3) or _batch_no(cells[0]) is None or not _is_roll(cells[1]):
            return False
        if len(cells) == 3 and not _leader_cell(cells[2]):
            return False
        numbers.append(_batch_no(cells[0]))
        marked_format |= len(cells) == 2 or "\t" in line
        if len(cells) == 3:
            marked_format |= cells[2].lower() in _YES | _NO
    return bool(numbers) and (marked_format or len(numbers) != len(set(numbers)))


def _one_student_lines(lines):
    """Every content line is a single roll. Blank lines split batches."""
    saw_roll = False
    for line in lines:
        if not line.strip():
            continue
        cells = _cells(line)
        if len(cells) != 1 or not _is_roll(cells[0].rstrip("*")):
            return False
        saw_roll = True
    return saw_roll


def _add_roll(draft, token):
    roll, marked = _strip_leader(token)
    roll = roll.upper()
    draft.rolls.append(roll)
    if marked:
        if draft.leader and draft.leader != roll:
            draft.conflict = True
        draft.leader = roll


def _apply_first_leader(drafts, first_is_leader):
    if not first_is_leader:
        return
    for draft in drafts:
        if draft.leader is None and draft.rolls and not draft.conflict:
            draft.leader = draft.rolls[0]


def _parse_columns(lines):
    grouped = {}
    order = []
    for line in lines:
        if not line.strip():
            continue
        cells = _cells(line)
        if cells[0].lower() in _HEADER:
            continue
        number = _batch_no(cells[0])
        roll, marked = _strip_leader(cells[1])
        roll = roll.upper()
        draft = grouped.get(number)
        if draft is None:
            draft = Draft(number=number)
            grouped[number] = draft
            order.append(number)
        draft.rolls.append(roll)
        leader = None
        if marked:
            leader = roll
        elif len(cells) == 3:
            flag = cells[2].strip()
            low = flag.lower()
            if low in _YES:
                leader = roll
            elif low in _NO or not flag:
                leader = None
            elif _is_roll(flag.rstrip("*")):
                leader = flag.rstrip("*").upper()
        if leader:
            if draft.leader and draft.leader != leader:
                draft.conflict = True
            draft.leader = leader
    return [grouped[number] for number in order]


def _parse_student_lines(lines):
    drafts = []
    current = Draft()
    for line in lines:
        if not line.strip():
            if current.rolls:
                drafts.append(current)
                current = Draft()
            continue
        _add_roll(current, _cells(line)[0])
    if current.rolls:
        drafts.append(current)
    return drafts


def _parse_batch_lines(lines):
    drafts = []
    for line in lines:
        if not line.strip():
            continue
        cells = _cells(line)
        draft = Draft()
        if cells and _batch_no(cells[0]) is not None and any(_is_roll(c.rstrip("*")) for c in cells[1:]):
            draft.number = _batch_no(cells[0])
            cells = cells[1:]
        for token in cells:
            _add_roll(draft, token)
        if draft.rolls:
            drafts.append(draft)
    return drafts


def _trim(lines):
    while lines and not lines[0].strip():
        del lines[0]
    while lines and not lines[-1].strip():
        del lines[-1]
    return lines


def parse_paste(text, *, first_is_leader=False):
    """Return (format name, drafts). format is columns, students, or lines."""
    lines = _trim(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    if not lines:
        return "lines", []
    if _looks_columnar(lines):
        drafts = _parse_columns(lines)
        kind = "columns"
    elif _one_student_lines(lines):
        drafts = _parse_student_lines(lines)
        kind = "students"
    else:
        drafts = _parse_batch_lines(lines)
        kind = "lines"
    _apply_first_leader(drafts, first_is_leader)
    return kind, drafts


def number_drafts(drafts, used_numbers):
    """Fill in blank batch numbers, skipping numbers already used in the section or the paste."""
    taken = set(used_numbers) | {draft.number for draft in drafts if draft.number is not None}
    nxt = 1
    for draft in drafts:
        if draft.number is None:
            while nxt in taken:
                nxt += 1
            draft.number = nxt
            taken.add(nxt)


def validate_drafts(drafts, roster, taken, used_numbers, *, min_size=2):
    """Check drafts against the section.

    roster: roll -> {"eligible": bool, "enrollment_id": int}
    taken: roll -> batch number the student already belongs to
    used_numbers: batch numbers that already exist
    Returns a list of {"draft", "errors", "enrollment_ids", "leader_id"}.
    """
    errors_at = []
    seen = {}
    numbers = []
    for draft in drafts:
        errors = []
        ids = []
        leader_id = None
        if draft.conflict:
            errors.append("This batch names more than one leader.")
        if draft.number is None or draft.number < 1:
            errors.append("Batch numbers start at 1.")
        elif draft.number in used_numbers:
            errors.append(f"Batch {draft.number} already exists in this Section.")
        elif draft.number in numbers:
            errors.append(f"Batch {draft.number} is used more than once.")
        else:
            numbers.append(draft.number)
        if len(draft.rolls) < min_size:
            errors.append(f"A Batch needs at least {min_size} students (selected {len(draft.rolls)}).")
        for roll in draft.rolls:
            if roll in seen:
                errors.append(f"{roll} is listed more than once.")
                continue
            seen[roll] = draft.number
            row = roster.get(roll)
            if row is None:
                errors.append(f"{roll} is not in this Section.")
                continue
            if not row["eligible"]:
                errors.append(f"{roll} is not eligible for a Batch.")
                continue
            if roll in taken:
                errors.append(f"{roll} already belongs to Batch {taken[roll]}.")
                continue
            ids.append(row["enrollment_id"])
            if draft.leader == roll:
                leader_id = row["enrollment_id"]
        if draft.leader is None:
            errors.append("Choose a Batch Leader.")
        elif leader_id is None and not draft.conflict:
            if draft.leader not in draft.rolls:
                errors.append("The Leader must be one of the students in the batch.")
            elif draft.leader not in roster:
                errors.append(f"{draft.leader} is not in this Section.")
        errors_at.append(
            {"draft": draft, "errors": errors, "enrollment_ids": ids, "leader_id": leader_id}
        )
    return errors_at
