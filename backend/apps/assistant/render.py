"""Render the assistant's Markdown as escaped HTML with local links only."""

import re

from django.utils.html import escape
from django.utils.safestring import mark_safe

INLINE = re.compile(r"`([^`\n]+)`|\[([^\]\n]+)\]\(([^)\s]+)\)|\*\*(.+?)\*\*|(?<!\*)\*([^*\n]+)\*(?!\*)")
BULLET = re.compile(r"^(\s*)(?:(\d{1,6})[.)]|[-*•])\s+(.+)$")
HEADING = re.compile(r"^\s*(#{1,6})\s+(.+)$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})[^`~]*$")
SEPARATOR = re.compile(r"^:?-{3,}:?$")


def _inline(text):
    parts, end = [], 0
    for match in INLINE.finditer(text):
        parts.append(str(escape(text[end : match.start()])))
        code, label, link, bold, emphasis = match.groups()
        if code is not None:
            parts.append(f"<code>{escape(code)}</code>")
        elif link is not None:
            if link.startswith("/") and not link.startswith("//") and "\\" not in link:
                parts.append(f'<a href="{escape(link)}">{_inline(label)}</a>')
            else:
                parts.append(str(escape(match.group(0))))
        elif bold is not None:
            parts.append(f"<strong>{_inline(bold)}</strong>")
        else:
            parts.append(f"<em>{_inline(emphasis)}</em>")
        end = match.end()
    parts.append(str(escape(text[end:])))
    return "".join(parts)


def _indent(line):
    return len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip())


def _list(lines, index):
    first = BULLET.match(lines[index])
    indent, ordered = _indent(lines[index]), first[2] is not None
    tag = "ol" if ordered else "ul"
    start = int(first[2]) if ordered else 1
    items, number = [], start
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            following = index + 1
            while following < len(lines) and not lines[following].strip():
                following += 1
            if following < len(lines) and BULLET.match(lines[following]) and _indent(lines[following]) >= indent:
                index = following
                continue
            break
        bullet = BULLET.match(line)
        depth = _indent(line)
        if bullet and depth == indent and (bullet[2] is not None) == ordered:
            value = int(bullet[2]) if ordered else number
            attr = f' value="{value}"' if ordered and value != number else ""
            items.append([attr, _inline(bullet[3])])
            number = value + 1
            index += 1
        elif bullet and depth > indent and items:
            nested, index = _list(lines, index)
            items[-1][1] += nested
        elif not bullet and depth > indent and items and not HEADING.match(line) and not FENCE.match(line):
            items[-1][1] += "<br>" + _inline(line.strip())
            index += 1
        else:
            break
    attr = f' start="{start}"' if ordered and start != 1 else ""
    return f"<{tag}{attr}>" + "".join(f"<li{a}>{text}</li>" for a, text in items) + f"</{tag}>", index


def _cells(line):
    """Split a table row without splitting escaped pipes or inline code."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    cells, cell, code, escaped = [], [], False, False
    for character in text:
        if escaped:
            if character != "|":
                cell.append("\\")
            cell.append(character)
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == "`":
            code = not code
            cell.append(character)
        elif character == "|" and not code:
            cells.append("".join(cell).strip())
            cell = []
        else:
            cell.append(character)
    if escaped:
        cell.append("\\")
    cells.append("".join(cell).strip())
    return cells


def _table_header(lines, index):
    if index + 1 >= len(lines) or "|" not in lines[index]:
        return False
    headers, separators = _cells(lines[index]), _cells(lines[index + 1])
    return len(headers) == len(separators) and all(SEPARATOR.fullmatch(s) for s in separators)


def _table(lines, index):
    headers, separators = _cells(lines[index]), _cells(lines[index + 1])
    alignment = [
        "center" if s.startswith(":") and s.endswith(":") else "end" if s.endswith(":") else "start" for s in separators
    ]
    head = "".join(
        f'<th scope="col" class="text-{align}">{_inline(cell)}</th>'
        for cell, align in zip(headers, alignment, strict=True)
    )
    rows = []
    index += 2
    while index < len(lines) and lines[index].strip() and "|" in lines[index]:
        cells = _cells(lines[index])
        if len(cells) != len(headers):
            break
        rows.append(
            "<tr>"
            + "".join(
                f'<td class="text-{align}">{_inline(cell)}</td>' for cell, align in zip(cells, alignment, strict=True)
            )
            + "</tr>"
        )
        index += 1
    return (
        '<div class="assistant-table-wrap" tabindex="0" role="region" aria-label="Answer comparison">'
        f'<table class="assistant-table"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
        "</div>"
    ), index


def answer_html(text):
    lines, blocks, index = (text or "").splitlines(), [], 0
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue
        heading, fence = HEADING.match(line), FENCE.match(line)
        if fence:
            marker, code = fence[1], []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith(marker):
                code.append(lines[index])
                index += 1
            blocks.append(f'<pre class="assistant-code"><code>{escape(chr(10).join(code))}</code></pre>')
            index += 1
        elif heading:
            level = min(4, len(heading[1]) + 2)
            blocks.append(f'<h{level} class="assistant-answer-heading">{_inline(heading[2])}</h{level}>')
            index += 1
        elif _table_header(lines, index):
            table, index = _table(lines, index)
            blocks.append(table)
        elif BULLET.match(line):
            items, index = _list(lines, index)
            blocks.append(items)
        else:
            paragraph = []
            while index < len(lines) and lines[index].strip():
                if (
                    HEADING.match(lines[index])
                    or FENCE.match(lines[index])
                    or BULLET.match(lines[index])
                    or _table_header(lines, index)
                ):
                    break
                paragraph.append(_inline(lines[index].strip()))
                index += 1
            blocks.append("<p>" + "<br>".join(paragraph) + "</p>")
    return mark_safe("".join(blocks))  # noqa: S308 (raw text and attributes are escaped above)
