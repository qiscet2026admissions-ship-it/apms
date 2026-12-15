"""Markdown for engineering posts: fenced code and external links. Raw HTML is escaped.

Links to this site, including a Batch or project page, stay as text.
"""

import re
from urllib.parse import urlsplit

from django.utils.html import escape

_TOKEN = re.compile(r"`([^`\n]+)`|\[([^\]\n]+)\]\(([^)\s]+)\)|(https?://[^\s<>\"']+)")
_TRAILING = ".,);:]"


def _external(url):
    if any(character in url for character in " \t\r\n<>\"'\\"):
        return None
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return url


def _link(href, label):
    return f'<a href="{escape(href)}" rel="noopener noreferrer" target="_blank">{escape(label)}</a>'


def _bare(url):
    trimmed = url.rstrip(_TRAILING)
    href = _external(trimmed) if len(trimmed) >= len("http://a") else None
    if href is None:
        return None, url
    return href, url[len(trimmed) :]


def _inline(text):
    parts, end = [], 0
    for match in _TOKEN.finditer(text):
        parts.append(str(escape(text[end : match.start()])))
        code, label, target, bare = match.groups()
        if code is not None:
            parts.append(f"<code>{escape(code)}</code>")
        elif label is not None:
            href = _external(target)
            parts.append(_link(href, label) if href else str(escape(match.group(0))))
        else:
            href, leftover = _bare(bare)
            parts.append(_link(href, href) + str(escape(leftover)) if href else str(escape(bare)))
        end = match.end()
    parts.append(str(escape(text[end:])))
    return "".join(parts)


def render(text):
    """Return escaped HTML. The caller marks it safe after this."""
    lines, blocks, index = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"), [], 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("```"):
            code, index = [], index + 1
            while index < len(lines) and not lines[index].startswith("```"):
                code.append(lines[index])
                index += 1
            if index < len(lines):
                index += 1
            blocks.append(f'<pre class="q-code"><code>{escape(chr(10).join(code))}</code></pre>')
            continue
        if not line.strip():
            index += 1
            continue
        paragraph = []
        while index < len(lines) and lines[index].strip() and not lines[index].startswith("```"):
            paragraph.append(_inline(lines[index]))
            index += 1
        blocks.append("<p>" + "<br>".join(paragraph) + "</p>")
    return "".join(blocks)
