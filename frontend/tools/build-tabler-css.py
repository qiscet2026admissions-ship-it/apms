"""Build assets/vendor/tabler/css/tabler.min.css from the Tabler package.

The prototype is a light UI with one dark region (the sidebar,
`data-bs-theme="dark"`). Tabler expresses its themes with CSS `light-dark()`,
which only resolves once a `color-scheme` is known; static analysers resolve it
to the dark branch. This build makes both themes explicit:

* each `light-dark(L, D)` becomes `L`, and a copy of the rule scoped to
  `[data-bs-theme=dark]` carries `D`, so dark regions render as before;
* unused `.bg-pattern-*` utilities are dropped;
* progress bars are static readouts, so their width transition is removed.

Run after updating @tabler/core:  python3 tools/build-tabler-css.py
"""
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "node_modules" / "@tabler" / "core" / "dist" / "css" / "tabler.min.css"
TARGET = ROOT / "assets" / "vendor" / "tabler" / "css" / "tabler.min.css"

DARK_SCOPES = ("[data-bs-theme=dark]", "[data-theme=dark]")
ROOT_SELECTORS = {":root", ":host", "[data-bs-theme=light]", "[data-theme=light]"}
RULE = re.compile(r"([^{}]*)\{([^{}]*)\}")


def split_top_level(text: str, sep: str = ",") -> list[str]:
    """Split on `sep` outside parentheses and brackets."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def resolve_light_dark(value: str, pick: int) -> str:
    """Replace every light-dark(a, b) in `value` with its a (pick=0) or b (pick=1) branch."""
    out, i = [], 0
    while (j := value.find("light-dark(", i)) != -1:
        out.append(value[i:j])
        k, depth = j + len("light-dark("), 1
        while depth:
            depth += {"(": 1, ")": -1}.get(value[k], 0)
            k += 1
        args = split_top_level(value[j + len("light-dark("):k - 1])
        out.append(resolve_light_dark(args[pick].strip(), pick))
        i = k
    out.append(value[i:])
    return "".join(out)


def dark_selector(selector: str) -> str:
    """Scope a selector list to dark regions."""
    parts = [s.strip() for s in split_top_level(selector)]
    if all(p in ROOT_SELECTORS for p in parts):
        return ",".join(DARK_SCOPES)
    scoped = []
    for p in parts:
        for scope in DARK_SCOPES:
            scoped.append(f"{scope} {p}")
            if not p.startswith(("::", ":root", ":host")):
                scoped.append(f"{scope}{p}")  # the dark element itself
    return ",".join(scoped)


def rewrite_rule(match: re.Match) -> str:
    """Emit the light rule, plus a dark-scoped copy when it used light-dark()."""
    prefix, body = match.group(1), match.group(2)
    if "light-dark(" not in body:
        return match.group(0)
    # Keep any leading comment/at-rule text attached to the selector untouched.
    head, _, selector = prefix.rpartition("*/") if "*/" in prefix else ("", "", prefix)
    head = head + "*/" if head else ""
    decls = split_top_level(body, ";")
    dark = ";".join(resolve_light_dark(d, 1) for d in decls if "light-dark(" in d)
    light = ";".join(resolve_light_dark(d, 0) for d in decls)
    return f"{head}{selector}{{{light}}}{dark_selector(selector)}{{{dark}}}"


def drop_patterns(css: str) -> str:
    """Remove rules whose selectors are only .bg-pattern-* utilities."""
    def keep(m: re.Match) -> str:
        sels = [s.strip() for s in split_top_level(m.group(1).rpartition("}")[2])]
        return "" if sels and all(s.startswith(".bg-pattern") for s in sels) else m.group(0)
    return RULE.sub(keep, css)


def main() -> None:
    """Write the adjusted stylesheet."""
    css = SOURCE.read_text(encoding="utf-8")
    before = css.count("light-dark(")
    css = drop_patterns(css)
    css = RULE.sub(rewrite_rule, css)
    css = re.sub(r"--tblr-progress-bar-transition:[^;}]*", "--tblr-progress-bar-transition:none", css)
    css = re.sub(r"(\.progress-bar\{[^}]*?)transition:[^;}]*", r"\1transition:none", css)
    TARGET.write_text(css, encoding="utf-8")
    logger.info("light-dark(): %d -> %d; patterns left: %d; size %d KB",
                before, css.count("light-dark("), css.count("bg-pattern"), len(css) // 1024)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
