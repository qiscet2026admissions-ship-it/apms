"""Multi-page demo PDFs with simple figures, written by hand so the demo needs no PDF library.

A document is a list of blocks laid out top to bottom on US Letter pages:

    ("h", "Heading")                          a section heading
    ("p", "Paragraph text")                   wrapped body text
    ("bullets", ["one", "two"])               a bulleted list
    ("table", "Caption", headers, rows)       a ruled table; cells wrap
    ("diagram", "Caption", nodes, edges)      boxes and arrows; edges are (from index, to index)
    ("bars", "Caption", [(label, value)], unit)  a horizontal bar chart
    ("page",)                                 start a new page

Text is Helvetica in WinAnsi encoding, so a viewer can select and search it.
"""

import math

PAGE_W, PAGE_H = 612, 792
LEFT, RIGHT, TOP, BOTTOM = 56, 556, 736, 64
WIDTH = RIGHT - LEFT
BODY, LEAD = 10.5, 14
_ASCII = {"→": "->", "←": "<-", "≥": ">=", "≤": "<=", "✓": "yes", "✗": "no", "−": "-"}


def _text(value):
    for char, plain in _ASCII.items():
        value = value.replace(char, plain)
    return value


def _escape(value):
    return _text(value).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _chars(width, size):
    """Characters of Helvetica that fit in `width` points (average glyph about half the size)."""
    return max(4, int(width / (size * 0.5)))


def wrap(text, width, size=BODY):
    limit, lines, current = _chars(width, size), [], ""
    for word in _text(text).split():
        trial = f"{current} {word}" if current else word
        if len(trial) <= limit:
            current = trial
            continue
        if current:
            lines.append(current)
        while len(word) > limit:
            lines.append(word[:limit])
            word = word[limit:]
        current = word
    if current:
        lines.append(current)
    return lines or [""]


class _Page:
    def __init__(self):
        self.ops = []

    def text(self, x, y, value, size=BODY, bold=False):
        font = "F2" if bold else "F1"
        self.ops.append(f"BT /{font} {size} Tf {x:.1f} {y:.1f} Td ({_escape(value)}) Tj ET")

    def line(self, x1, y1, x2, y2, width=0.8, grey=0.0):
        self.ops.append(f"{grey} G {width} w {x1:.1f} {y1:.1f} m {x2:.1f} {y2:.1f} l S 0 G")

    def rect(self, x, y, w, h, fill=None, stroke=True):
        cmd = []
        if fill is not None:
            cmd.append(f"{fill} g")
        cmd.append(f"{x:.1f} {y:.1f} {w:.1f} {h:.1f} re")
        cmd.append("B" if fill is not None and stroke else "f" if fill is not None else "S")
        cmd.append("0 g")
        self.ops.append(" ".join(cmd))

    def arrow(self, x1, y1, x2, y2):
        self.line(x1, y1, x2, y2, width=1)
        angle = math.atan2(y2 - y1, x2 - x1)
        a1, a2 = angle + math.radians(155), angle - math.radians(155)
        p1 = (x2 + 7 * math.cos(a1), y2 + 7 * math.sin(a1))
        p2 = (x2 + 7 * math.cos(a2), y2 + 7 * math.sin(a2))
        self.ops.append(f"{x2:.1f} {y2:.1f} m {p1[0]:.1f} {p1[1]:.1f} l {p2[0]:.1f} {p2[1]:.1f} l f")


class _Layout:
    def __init__(self, title, subtitle):
        self.title, self.subtitle = title, subtitle
        self.pages = []
        self._new_page(first=True)

    def _new_page(self, first=False):
        self.page = _Page()
        self.pages.append(self.page)
        self.y = TOP
        if first:
            for line in wrap(self.title, WIDTH, 18):
                self.page.text(LEFT, self.y, line, 18, bold=True)
                self.y -= 22
            if self.subtitle:
                self.page.text(LEFT, self.y, self.subtitle, 10)
                self.y -= 12
            self.page.line(LEFT, self.y, RIGHT, self.y, width=1.2)
            self.y -= 22

    def need(self, height):
        if self.y - height < BOTTOM:
            self._new_page()

    # ----------------------------------------------------------------- blocks

    def heading(self, value):
        self.need(LEAD * 3)
        self.y -= 4
        self.page.text(LEFT, self.y, value, 13, bold=True)
        self.y -= LEAD + 4

    def paragraph(self, value, indent=0, bullet=False):
        lines = wrap(value, WIDTH - indent - (12 if bullet else 0))
        for index, line in enumerate(lines):
            self.need(LEAD)
            x = LEFT + indent
            if bullet:
                if index == 0:
                    self.page.text(x, self.y, "•")
                x += 12
            self.page.text(x, self.y, line)
            self.y -= LEAD
        self.y -= 4 if bullet else 8

    def bullets(self, items):
        for item in items:
            self.paragraph(item, indent=6, bullet=True)
        self.y -= 4

    def caption(self, value):
        self.page.text(LEFT, self.y, value, 9, bold=True)
        self.y -= 16

    def table(self, caption, headers, rows):
        weights = [max(len(_text(str(h))), *(len(_text(str(r[i]))) for r in rows), 6) for i, h in enumerate(headers)]
        weights = [min(w, 46) for w in weights]
        total = sum(weights)
        widths = [WIDTH * w / total for w in weights]
        size = 9

        def cells(row):
            return [wrap(str(value), widths[i] - 8, size) for i, value in enumerate(row)]

        def draw(row, header=False):
            wrapped = cells(row)
            height = max(len(c) for c in wrapped) * 11 + 7
            self.need(height)
            top, x = self.y, LEFT
            if header:
                self.page.rect(LEFT, top - height, WIDTH, height, fill=0.9, stroke=False)
            for i, lines in enumerate(wrapped):
                for n, line in enumerate(lines):
                    self.page.text(x + 4, top - 11 - n * 11, line, size, bold=header)
                x += widths[i]
            self.page.line(LEFT, top - height, RIGHT, top - height, width=0.5, grey=0.5)
            self.y = top - height

        self.need(60)
        self.caption(caption)
        start = self.y
        self.page.line(LEFT, start, RIGHT, start, width=0.8)
        draw(headers, header=True)
        for row in rows:
            draw(row)
        self.y -= 14

    def diagram(self, caption, nodes, edges):
        per_row = 4 if len(nodes) > 3 else len(nodes)
        rows = math.ceil(len(nodes) / per_row)
        box_w, box_h, gap_y, detour = 104, 40, 34, 14
        gap_x = (WIDTH - per_row * box_w) / max(per_row - 1, 1)
        places = []
        for index in range(len(nodes)):
            row, col = divmod(index, per_row)
            if row % 2:  # snake the second row back so the flow reads naturally
                col = per_row - 1 - col
            places.append((row, col))
        routed = [(a, b) for a, b in edges if places[a][0] == places[b][0] and abs(places[a][1] - places[b][1]) > 1]
        above = detour + 4 if any(places[a][0] == 0 for a, _ in routed) else 0
        below = detour + 4 if any(places[a][0] > 0 for a, _ in routed) else 0
        height = above + rows * box_h + (rows - 1) * gap_y + below + 30
        self.need(height + 20)
        self.caption(caption)
        top = self.y - 4 - above
        boxes = []
        for name, (row, col) in zip(nodes, places, strict=True):
            x = LEFT + col * (box_w + gap_x) if per_row > 1 else LEFT + (WIDTH - box_w) / 2
            y = top - row * (box_h + gap_y) - box_h
            self.page.rect(x, y, box_w, box_h, fill=0.95)
            lines = wrap(name, box_w - 8, 8.5)[:3]
            start = y + box_h / 2 + (len(lines) - 1) * 5 - 3
            for n, line in enumerate(lines):
                self.page.text(x + 5, start - n * 10, line, 8.5)
            boxes.append((x, y, box_w, box_h))
        for a, b in edges:
            if (a, b) in routed:
                self._detour(boxes[a], boxes[b], up=places[a][0] == 0, depth=detour)
            else:
                self.page.arrow(*_edge(boxes[a], boxes[b]))
        self.y = top - rows * box_h - (rows - 1) * gap_y - below - 22

    def _detour(self, a, b, *, up, depth):
        """Connect two boxes on one row around the boxes between them: out, across, and back in."""
        (ax, ay, aw, ah), (bx, _by, bw, _bh) = a, b
        sx, ex = ax + aw / 2 + 10, bx + bw / 2 - 10
        edge_y = ay + ah if up else ay
        lane = edge_y + depth if up else edge_y - depth
        self.page.line(sx, edge_y, sx, lane, width=1)
        self.page.line(sx, lane, ex, lane, width=1)
        self.page.arrow(ex, lane, ex, edge_y)

    def bars(self, caption, values, unit):
        label_w, bar_h = 170, 14
        top_value = max(v for _, v in values) or 1
        height = len(values) * (bar_h + 8) + 10
        self.need(height + 20)
        self.caption(caption)
        span = WIDTH - label_w - 50
        for label, value in values:
            self.page.text(LEFT, self.y - 10, wrap(label, label_w - 6, 9)[0], 9)
            length = span * value / top_value
            self.page.rect(LEFT + label_w, self.y - bar_h + 2, length, bar_h - 2, fill=0.55, stroke=False)
            shown = f"{value:g}{unit}"
            self.page.text(LEFT + label_w + length + 5, self.y - 10, shown, 9)
            self.y -= bar_h + 8
        self.page.line(LEFT + label_w, self.y + 4, LEFT + label_w, self.y + height - 6, width=0.6)
        self.y -= 12


def _edge(a, b):
    """Arrow from the border of box a to the border of box b, along the line between their centres."""
    (ax, ay, aw, ah), (bx, by, bw, bh) = a, b
    acx, acy, bcx, bcy = ax + aw / 2, ay + ah / 2, bx + bw / 2, by + bh / 2

    def clip(cx, cy, w, h, dx, dy):
        scale = min(abs((w / 2) / dx) if dx else math.inf, abs((h / 2) / dy) if dy else math.inf)
        return cx + dx * scale, cy + dy * scale

    dx, dy = bcx - acx, bcy - acy
    start = clip(acx, acy, aw, ah, dx, dy)
    end = clip(bcx, bcy, bw, bh, -dx, -dy)
    return (*start, *end)


def document_pdf(title, blocks, subtitle=""):
    layout = _Layout(title, subtitle)
    for block in blocks:
        kind = block[0]
        if kind == "h":
            layout.heading(block[1])
        elif kind == "p":
            layout.paragraph(block[1])
        elif kind == "bullets":
            layout.bullets(block[1])
        elif kind == "table":
            layout.table(*block[1:])
        elif kind == "diagram":
            layout.diagram(*block[1:])
        elif kind == "bars":
            layout.bars(*block[1:])
        elif kind == "page":
            layout._new_page()
        else:
            raise ValueError(f"Unknown block {kind!r}")
    return _assemble(layout.pages, title)


def _assemble(pages, title):
    count = len(pages)
    font_regular, font_bold = 3 + 2 * count, 4 + 2 * count
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        font_regular: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        font_bold: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    }
    kids = []
    short = title if len(title) <= 70 else title[:67] + "..."
    for index, page in enumerate(pages):
        page_id, content_id = 3 + index * 2, 4 + index * 2
        kids.append(f"{page_id} 0 R")
        footer = _Page()
        footer.line(LEFT, 48, RIGHT, 48, width=0.4, grey=0.6)
        footer.text(LEFT, 36, short, 8)
        footer.text(RIGHT - 52, 36, f"Page {index + 1} of {count}", 8)
        data = "\n".join(page.ops + footer.ops).encode("cp1252", "replace")
        objects[content_id] = b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] /Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 {font_regular} 0 R /F2 {font_bold} 0 R >> >> >>"
        ).encode()
    objects[2] = f"<< /Type /Pages /Count {count} /Kids [{' '.join(kids)}] >>".encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    last = font_bold
    for number in range(1, last + 1):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode() + objects[number] + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {last + 1}\n".encode() + b"0000000000 65535 f \n"
    for number in range(1, last + 1):
        out += f"{offsets[number]:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {last + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
