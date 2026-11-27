"""Chat completions with tool calls, over plain HTTPS (Sarvam's OpenAI-style API; D-08)."""

import json
import logging
import time
import urllib.error
import urllib.request

from django.conf import settings

log = logging.getLogger("apms.assistant")


class LLMError(Exception):
    """kind: 'quota', 'auth', 'unavailable' or 'bad_request'."""

    def __init__(self, kind, detail=""):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


def complete(messages, tools=None, max_tokens=3000):
    """One model turn, retried once after a temporary failure. Returns (message dict, total tokens)."""
    try:
        return _complete(messages, tools, max_tokens)
    except LLMError as exc:
        log.warning("Assistant model call failed (%s): %s", exc.kind, exc.detail)
        if exc.kind != "unavailable":
            raise
    time.sleep(1)
    return _complete(messages, tools, max_tokens)


def _complete(messages, tools, max_tokens):
    if not settings.APMS_LLM_API_KEY:
        raise LLMError("auth", "No API key is configured.")
    body = {
        "model": settings.APMS_LLM_MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.1,
        "reasoning_effort": "low",  # still ~500 reasoning tokens a turn, hence the generous max_tokens
    }
    if tools:
        body["tools"] = tools
    key = settings.APMS_LLM_API_KEY
    request = urllib.request.Request(
        settings.APMS_LLM_URL,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "api-subscription-key": key, "Authorization": f"Bearer {key}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.APMS_LLM_TIMEOUT) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:300]
        kind = {401: "auth", 403: "auth", 429: "quota", 400: "bad_request", 422: "bad_request"}.get(
            exc.code, "unavailable"
        )
        raise LLMError(kind, f"HTTP {exc.code} {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LLMError("unavailable", str(exc)) from exc
    choice = (data.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    if choice.get("finish_reason") == "length" and not message.get("content") and not message.get("tool_calls"):
        raise LLMError("unavailable", "The answer was cut off.")
    return message, (data.get("usage") or {}).get("total_tokens", 0)
