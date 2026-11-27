"""Rebuild the Tabler icon font with only the icons the prototype uses.

The full webfont ships ~6,000 glyphs (~700 KB of CSS + woff2). This scans the
HTML and JS for icon names, then writes a matching subset of the CSS and font
to assets/vendor/icons/. Page markup (`<i class="ti ti-bell">`) is unchanged.

Run after adding a new icon:

    python3 -m venv /tmp/ft && /tmp/ft/bin/pip install fonttools brotli
    /tmp/ft/bin/python tools/subset-icons.py
"""
import logging
import re
from pathlib import Path

from fontTools import subset

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "node_modules" / "@tabler" / "icons-webfont" / "dist"
TARGET = ROOT / "assets" / "vendor" / "icons"

# Literal classes (`ti-bell`) and the sidebar's `icon: 'bell'` entries in app.js.
USAGE_PATTERNS = (re.compile(r"\bti-([a-z0-9-]+)"), re.compile(r"\bicon: '([a-z0-9-]+)'"))
RULE = re.compile(r'\.ti-([a-z0-9-]+):before\{content:"\\([0-9a-f]+)"\}')


def used_icon_names() -> set[str]:
    """Collect icon names referenced by any page or script."""
    names: set[str] = set()
    for path in [*ROOT.glob("*.html"), *(ROOT / "assets" / "js").glob("*.js")]:
        text = path.read_text(encoding="utf-8")
        for pattern in USAGE_PATTERNS:
            names.update(pattern.findall(text))
    return names


def main() -> None:
    """Write the subset CSS and woff2 font."""
    css = (SOURCE / "tabler-icons.min.css").read_text(encoding="utf-8")
    codepoints = {name: code for name, code in RULE.findall(css)}
    names = sorted(n for n in used_icon_names() if n in codepoints)

    header = css[: css.index(".ti-")]  # licence comment, @font-face, .ti base rule
    header = re.sub(r"src:[^}]*\}", 'src:url("./fonts/tabler-icons.woff2") format("woff2")}', header, count=1)
    rules = "".join(f'.ti-{n}:before{{content:"\\{codepoints[n]}"}}' for n in names)
    (TARGET / "tabler-icons.min.css").write_text(header + rules + "\n", encoding="utf-8")

    options = subset.Options()
    options.flavor = "woff2"
    font = subset.load_font(str(SOURCE / "fonts" / "tabler-icons.woff2"), options)
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=[int(codepoints[n], 16) for n in names])
    subsetter.subset(font)
    subset.save_font(font, str(TARGET / "fonts" / "tabler-icons.woff2"), options)
    logger.info("Kept %d icons: %s", len(names), " ".join(names))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("fontTools").setLevel(logging.WARNING)
    main()
