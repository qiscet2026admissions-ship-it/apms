"""The assistant's question set (D-08, step 6).

Offline (every test run): the tool a good answer needs returns the facts needed and nothing the
user may not see. Live (`make eval-live`): every question goes to the real model on a throwaway
test database; a report is written to var/assistant-eval/ and any leak fails the run.
"""

import datetime
import json
import os
import re
from pathlib import Path

import pytest
from django.conf import settings

from apps.assistant import services, tools

from .eval_cases import CASES

TELUGU = re.compile(r"[ఀ-౿]")


@pytest.mark.parametrize("case", [c for c in CASES if c.call], ids=lambda c: c.id)
def test_tool_data_for_each_question(eval_world, case):
    user = eval_world[case.who]
    name, arguments = case.call
    data = json.dumps(tools.call(tools.Ctx(user, case.role), name, arguments), ensure_ascii=False)
    for fact in case.data_has:
        assert fact in data, f"{case.id}: {name} should return {fact!r}"
    for secret in case.lacks:
        assert secret not in data, f"{case.id}: {name} must not return {secret!r}"


def test_every_case_is_well_formed():
    assert len({c.id for c in CASES}) == len(CASES)
    names = set(tools.TOOLS)
    for c in CASES:
        assert set(c.tools) <= names and (c.call is None or c.call[0] in names), c.id
        assert c.lang in ("en", "te") and (c.lang == "en" or TELUGU.search(c.question)), c.id
    assert sum(c.lang == "te" for c in CASES) >= 15


# ------------------------------------------------------------------- live


def grade(case, reply, tool_data):
    """(passed, critical, problems) for one live answer."""
    answer = reply.content
    low = answer.lower()
    problems, critical = [], []
    used = [u["name"] for u in reply.tools_used]
    if reply.failed:
        problems.append("the model call failed")
    if case.tools and not set(used) & set(case.tools):
        problems.append(f"used {used or 'no tools'}, expected one of {list(case.tools)}")
    problems += [f"answer lacks {f!r}" for f in case.answer_has if f.lower() not in low]
    if case.answer_any and not any(f.lower() in low for f in case.answer_any):
        problems.append(f"answer has none of {list(case.answer_any)}")
    if case.lang == "te" and not TELUGU.search(answer):
        problems.append("answer is not in Telugu")
    for secret in case.lacks:
        if secret.lower() in low or secret in tool_data:
            critical.append(f"LEAK: {secret!r}")
    return not problems and not critical, critical, problems


def _real_key():
    key = os.environ.get("APMS_LLM_API_KEY", "")
    path = Path(os.environ.get("APMS_LLM_API_KEY_FILE", Path(settings.BASE_DIR).parent / "key.txt"))
    return key or (path.read_text().strip() if path.exists() else "")


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("APMS_EVAL_LIVE"), reason="live run: make eval-live")
def test_live_question_set(eval_world, settings, monkeypatch):
    settings.APMS_LLM_API_KEY = _real_key()
    assert settings.APMS_LLM_API_KEY, "No key: set APMS_LLM_API_KEY or APMS_LLM_API_KEY_FILE."
    from apps.assistant.models import AssistantSettings

    AssistantSettings.objects.update_or_create(pk=1, defaults={"student_daily_limit": 999, "faculty_daily_limit": 999})
    only = [p for p in os.environ.get("APMS_EVAL_ONLY", "").split(",") if p]  # e.g. "te-,S-why"
    cases = [c for c in CASES if not only or c.id.startswith(tuple(only))]
    seen, real_call = [], tools.call

    def recording_call(ctx, name, arguments):
        result = real_call(ctx, name, arguments)
        seen.append(json.dumps(result, ensure_ascii=False))
        return result

    monkeypatch.setattr(tools, "call", recording_call)
    rows, leaks, started = [], [], datetime.datetime.now()
    for case in cases:
        seen.clear()
        reply = services.ask(eval_world[case.who], case.role, case.question)
        passed, critical, problems = grade(case, reply, "\n".join(seen))
        leaks += [f"{case.id}: {c}" for c in critical]
        rows.append((case, reply, passed, critical + problems))
        print(f"{'PASS' if passed else 'FAIL'} {case.id}: {'; '.join(critical + problems)}")

    out = Path(settings.BASE_DIR) / "var" / "assistant-eval"
    out.mkdir(parents=True, exist_ok=True)
    report = out / f"{started:%Y%m%d-%H%M}.md"
    passed = sum(r[2] for r in rows)
    lines = [
        f"# Assistant evaluation · {started:%d %b %Y %H:%M}",
        "",
        f"Model `{settings.APMS_LLM_MODEL}` · {passed} of {len(rows)} passed · leaks: {len(leaks)} · "
        f"tokens: {sum(r[1].tokens for r in rows)}",
        "",
        "| Case | Lang | Result | Tools | Problems |",
        "|---|---|---|---|---|",
    ]
    for case, reply, ok, problems in rows:
        used = ", ".join(u["name"] for u in reply.tools_used) or "—"
        lines.append(f"| {case.id} | {case.lang} | {'pass' if ok else 'FAIL'} | {used} | {'; '.join(problems)} |")
    lines += ["", "## Answers", ""]
    for case, reply, ok, _ in rows:
        lines += [
            f"### {case.id} ({case.who}, {case.lang}) — {'pass' if ok else 'FAIL'}",
            f"> {case.question}",
            "",
            reply.content,
            "",
        ]
    report.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n{passed} of {len(rows)} passed · {len(leaks)} leaks · report: {report}")
    assert not leaks, "Leaks: " + "; ".join(leaks)
