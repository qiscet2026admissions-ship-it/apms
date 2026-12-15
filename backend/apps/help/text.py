"""Plain help text. Web addresses become links. HTML and links into APMS stay as text."""

import re
from urllib.parse import urlsplit

from django.utils.html import escape

_URL = re.compile(r"https?://[^\s<>\"']+")
_TRAILING = ".,);:]"


def _external(url):
    if any(character in url for character in " \t\r\n<>\"'\\"):
        return None
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return url


def _inline(text):
    parts, end = [], 0
    for match in _URL.finditer(text):
        parts.append(str(escape(text[end : match.start()])))
        raw = match.group(0)
        trimmed = raw.rstrip(_TRAILING)
        href = _external(trimmed) if len(trimmed) >= len("http://a") else None
        if href is None:
            parts.append(str(escape(raw)))
        else:
            safe = escape(href)
            parts.append(f'<a href="{safe}" rel="noopener noreferrer" target="_blank">{safe}</a>')
            parts.append(str(escape(raw[len(trimmed) :])))
        end = match.end()
    parts.append(str(escape(text[end:])))
    return "".join(parts)


def render_body(text):
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks, index = [], 0
    while index < len(lines):
        if not lines[index].strip():
            index += 1
            continue
        paragraph = []
        while index < len(lines) and lines[index].strip():
            paragraph.append(_inline(lines[index]))
            index += 1
        blocks.append("<p>" + "<br>".join(paragraph) + "</p>")
    return "".join(blocks)
