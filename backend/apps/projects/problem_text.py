"""How the plain text of a problem definition is laid out for reading.

Batches type plain text, so the layout is read from the lines: numbers and bullets make lists, a short line in title
case is a heading and any other line is a paragraph. The words stay as written and the stored text never changes.
"""

import re
from dataclasses import dataclass

from django.utils.html import escape
from django.utils.safestring import mark_safe

# The patterns read lines whose words are one space apart.
NUMBER = re.compile(r"(\d{1,3})[.)](?: |$|(?=[^\W\d_]))")  # "1. Sense", "1) Sense" and "1.Sense", but not "1.5 V"
BULLET = re.compile(r"[-–—*] |[•●○▪■➢✓] ?")
HASHES = re.compile(r"#{1,6} ")  # a heading pasted from Markdown
NEXT_NUMBER = re.compile(r" (?=\d{1,3}[.)] )")
WRAPPED = 70  # a line at least this long that stops in mid-sentence was broken by a paste, not by its writer

_CAPITAL = r"\(?[^\W_a-z][\w'’/&+-]*\)?"
_JOINING = r"a|an|and|as|at|by|for|from|in|of|on|or|the|to|via|with|&|-|–"
_TITLE = rf"(?!\d){_CAPITAL}(?: (?:{_CAPITAL}|{_JOINING})){{0,7}}"
HEADING = re.compile(rf"{_TITLE}:?")
LABEL = re.compile(rf"{_TITLE}:(?= )")  # "Expected Result: ..."
ITEM_LABEL = re.compile(r"[^\W_a-z][^.:!?]{1,60}:(?= )")  # "Donor alert: ...", when every item of a list has one


@dataclass
class _Row:
    mark: str  # "1" for a number, "-" for a bullet, "#" for a marked heading, "" for plain text
    number: int
    words: str
    apart: bool  # a blank line comes before it
    indented: bool
    next_number: int = 0  # of the next numbered row


def text_html(text, *, numbered=False):
    """The text as headings, paragraphs and lists. `numbered` counts the items of a bulleted list."""
    rows, out, at = _rows(text or ""), [], 0
    while at < len(rows):
        if rows[at].mark in ("1", "-"):
            html, at = _list(rows, at, numbered)
        else:
            html = _heading_html(rows[at]) if _is_heading(rows, at) else _paragraph(rows[at])
            at += 1
        out.append(html)
    return mark_safe("".join(out))


def _rows(text):
    rows, apart = [], False
    for typed in text.replace("\u200b", "").splitlines():
        words = " ".join(typed.split())
        if not words:
            apart = True
            continue
        for line in _one_number_each(words):
            mark, number, words = _marked(line)
            if mark == "" and rows and not apart and _runs_on(rows[-1], words):
                rows[-1].words = f"{rows[-1].words} {words}".strip()
            else:
                rows.append(_Row(mark, number, words, apart, typed[0].isspace()))
            apart = False
    following = 0
    for row in reversed(rows):
        row.next_number = following
        if row.mark == "1":
            following = row.number
    return rows


def _one_number_each(line):
    """A whole list typed on one line, "1. Sense 2. Dim 3. Test", as a line for each number."""
    parts = NEXT_NUMBER.split(line)
    numbers = [int(found[1]) if (found := NUMBER.match(part)) else 0 for part in parts]
    return parts if len(parts) > 2 and numbers == list(range(1, len(parts) + 1)) else [line]


def _marked(line):
    """(mark, number, words) of one line."""
    mark, number = "", 0
    if found := NUMBER.match(line):
        mark, number = "1", int(found[1])
    elif found := BULLET.match(line):
        mark = "-"
    elif found := HASHES.match(line):
        mark = "#"
    return mark, number, line[found.end() if found else 0 :]


def _finished(words):
    return words.rstrip("\"'”’)]").endswith((".", "!", "?", ":", ";"))


def _runs_on(above, words):
    """Whether a line goes on from the row above it: a mark alone on its line, or a sentence broken in the middle."""
    if not above.words:
        return True
    if not words[0].islower() or _finished(above.words):
        return False
    if above.words.endswith(",") or len(above.words) >= WRAPPED:
        return True
    return above.mark in ("1", "-") and not HEADING.fullmatch(above.words)


def _titles(rows, at):
    """Whether the words of this row are a short title in title case with something of its own under them."""
    under = rows[at + 1] if at + 1 < len(rows) else None
    return bool(HEADING.fullmatch(rows[at].words) and under and (under.mark or not under.words[0].islower()))


def _is_heading(rows, at):
    """A title outside a list. Several such lines together are a list without marks, not headings."""

    def alike(n):
        return 0 <= n < len(rows) and rows[n].mark == "" and HEADING.fullmatch(rows[n].words)

    return rows[at].mark == "#" or (_titles(rows, at) and not alike(at - 1) and not alike(at + 1))


def _heading_html(row):
    return f'<p class="pd-subhead">{escape(row.words)}</p>'


def _paragraph(row, label=LABEL):
    found = label.match(row.words)
    at = found.end() if found else 0
    return f"<p>{f'<b>{escape(row.words[:at])}</b>' if at else ''}{escape(row.words[at:])}</p>"


def _list(rows, at, numbered=False):
    """The list that starts at this row, and the row after it."""
    mark, items = rows[at].mark, []
    while at < len(rows):
        row = rows[at]
        if row.mark == mark:
            items.append((at, []))
            at += 1
        elif not _inside(rows, at, items):
            break
        elif row.mark == "-":
            nested, at = _list(rows, at)
            items[-1][1].append(nested)
        else:
            items[-1][1].append(_paragraph(row))
            at += 1
    label = ITEM_LABEL if len(items) > 1 and all(ITEM_LABEL.match(rows[n].words) for n, _ in items) else LABEL
    titled = all(_titles(rows, n) for n, inner in items if inner)
    out, expected = [], 1
    for n, inner in items:
        row = rows[n]
        value = f' value="{row.number}"' if mark == "1" and row.number != expected else ""
        first = f"<p><b>{escape(row.words)}</b></p>" if inner and titled else _paragraph(row, label)
        out.append(f"<li{value}>{first}{''.join(inner)}</li>")
        expected = row.number + 1
    tag = "ol" if mark == "1" or numbered else "ul"
    return f'<{tag} class="pd-list">{"".join(out)}</{tag}>', at


def _inside(rows, at, items):
    """Whether an unnumbered line belongs to the list item above it and not to the text after the list."""
    row, item = rows[at], rows[items[-1][0]]
    if row.mark not in ("", "-"):
        return False
    if item.mark == "1" and row.next_number == item.number + 1:
        return True  # it stands between two numbers of the same list
    like_the_others = len(items) == 1 or bool(items[-2][1])
    if row.mark == "-":
        return like_the_others or not row.apart
    if row.apart:
        return False
    if row.indented or row.words[0].islower():
        return True
    return like_the_others and not _finished(item.words) and not _is_heading(rows, at)
