"""Search the business rules, decisions and use cases for explain_rule (D-08).

Passages are cut from the analysis documents: one per BR, one per decision (D-nn) and one per
use case. Decisions take precedence over earlier documents. The ranking formula and weightages
are for the Head and Admin only (BR-245).
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from django.conf import settings

SOURCES = {
    "academic_project_management_business_rules.md": "Business rule",
    "decisions.md": "Decision",
    "academic_project_management_use_cases.md": "Use case",
}
HEADING = re.compile(r"^#{1,3} ((?:BR|UC|D)-\d+)\s+—\s+(.+)$")
ID_IN_QUERY = re.compile(r"\b(BR|UC|D)-?\s?(\d+)\b", re.I)
K1, B = 1.2, 0.4
STOP = set(
    "the a an and or of to in on for is are be can may shall will with by at from as it this that what when "
    "how why who which do does i my me we our you your there their after before into than then if not no".split()
)


@dataclass
class Passage:
    id: str
    title: str
    kind: str
    chapter: str
    text: str
    restricted: bool = False


def _root():
    return Path(getattr(settings, "APMS_RULES_DIR", Path(settings.BASE_DIR).parent / "analysis"))


def _words(text):
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOP or len(w) < 2:
            continue
        for suffix in ("ing", "ed", "es", "s"):
            if len(w) > 4 and w.endswith(suffix):
                w = w[: -len(suffix)]
                break
        out.append(w)
    return out


def _restricted(pid, title):
    if pid in ("D-05", "UC-16"):  # the ranking calculation and its weightages
        return True
    if pid.startswith("BR-") and 221 <= int(pid[3:]) <= 247 and pid != "BR-245":
        return any(k in title.lower() for k in ("formula", "weight"))
    return False


def _split(path, kind):
    passages, current, chapter = [], None, ""
    for line in path.read_text(encoding="utf-8").splitlines():
        m = HEADING.match(line)
        if m:
            if current:
                passages.append(current)
            pid = m.group(1)
            current = Passage(pid, m.group(2).strip(), kind, chapter, "", _restricted(pid, m.group(2)))
            continue
        if line.startswith("# ") and not line.startswith("# Academic"):
            if current:
                passages.append(current)
                current = None
            chapter = line[2:].strip()
            continue
        if current is not None and line.strip() != "---":
            current.text += line + "\n"
    if current:
        passages.append(current)
    for p in passages:
        p.text = p.text.strip()
    return passages


@lru_cache(maxsize=1)
def index():
    root = _root()
    passages = []
    for name, kind in SOURCES.items():
        path = root / name
        if path.exists():
            passages.extend(_split(path, kind))
    docs = [Counter(_words(p.title) * 3 + _words(p.text) + _words(p.chapter)) for p in passages]
    df = Counter(w for d in docs for w in d)
    return passages, docs, df


def search(query, may_see_formula=False, limit=5):
    """BM25 over title (weighted ×3), chapter and text; a rule id in the query goes first."""
    passages, docs, df = index()
    n = len(passages) or 1
    avg = sum(sum(d.values()) for d in docs) / n
    wanted = {_normal_id(k, num) for k, num in ID_IN_QUERY.findall(query)}
    terms = set(_words(query))
    scored = []
    for p, d in zip(passages, docs, strict=True):
        if p.restricted and not may_see_formula:
            continue
        score = 100.0 if p.id in wanted else 0.0
        length = sum(d.values()) or 1
        for t in terms:
            tf = d[t]
            if tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                score += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / avg))
        if score > 0 and p.kind == "Decision":
            score *= 1.2  # decisions take precedence over earlier documents
        if score > 0:
            scored.append((score, p))
    scored.sort(key=lambda x: -x[0])
    return [p for _, p in scored[:limit]]


def _normal_id(kind, number):
    kind = kind.upper()
    return f"D-{int(number):02d}" if kind == "D" else f"{kind}-{int(number)}"
