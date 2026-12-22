"""Requests to OpenRouter for the similarity check (ported from the pilot's tested client).

The user chose OpenRouter's free models on 18 December 2026, knowing that free providers may keep what they are sent.
Free models allow about 20 requests a minute and, on this account, 1,000 a day shared by every free model, so one
Session sends at most one request every APMS_SIMILARITY_PACE seconds. A Chain lists chat models in order of
preference: when one stops answering, later requests go to the next for a while, then try the first again. When the
day's free requests run out, every free model waits for the reset and a paid model further down the chain answers (the
user asked for this on 18 December 2026); with none listed, the chain stops until the reset. The embedding model has
no fallback, because vectors from two models don't compare, so it is a paid one.
"""

import json
import logging
import time
import urllib.error
import urllib.request
from typing import NamedTuple

from django.conf import settings

log = logging.getLogger("apms.similarity")

MAX_ATTEMPTS = 5
LONGEST_WAIT = 15 * 60  # a longer wait means the day's free requests are used up
COOL_OFF = 30 * 60  # how long a stopped model is skipped before the chain tries it again
RETRY_STATUS = {408, 500, 502, 503, 504, None}  # None: no reply at all
ACCOUNT_STATUS = {401, 402, 403}  # the key or the account is refused, whichever model is asked
REASONING = ("off", "low", "medium", "high")
EMBED_BATCH = 32
MODEL_LIST_AGE = 6 * 3600


class SimilarityError(RuntimeError):
    """A request that failed for good."""


class ModelStopped(SimilarityError):
    """This model cannot answer now: its provider stays busy, OpenRouter no longer lists it, or it refuses a setting."""


class AccountStopped(SimilarityError):
    """No model can answer: the day's free requests are used up, or the key or account is refused."""

    def __init__(self, message, resume_at=None):
        super().__init__(message)
        self.resume_at = resume_at  # seconds since 1970, when known


class FreeDayOver(AccountStopped):
    """The day's free requests are used up: no free model answers until resume_at, but a paid one can."""


def is_free(model):
    return model.endswith(":free")


class Entry(NamedTuple):
    model: str
    reasoning: str = "off"
    provider: str = ""  # OpenRouter's provider slug: requests go to it alone


def label(model, reasoning, provider=""):
    """A model as stored with each answer: answers given with one setting never stand in for another's."""
    return f"{model} (reasoning {reasoning}, {provider})" if provider else f"{model} (reasoning {reasoning})"


def parse_chain(spec):
    """Models in order of preference, separated by commas, each with an optional @reasoning, then an optional
    @provider: "a/one:free,b/two:free@low,c/three@off@crusoe"."""
    chain = []
    for entry in spec.split(","):
        model, *options = entry.strip().split("@")
        if len(options) > 2 or (options and options[0] not in REASONING):
            raise ValueError(f"reasoning must be one of {REASONING}, then an optional provider: {entry.strip()!r}")
        if model:
            chain.append(Entry(model, options[0] if options else "off", options[1] if len(options) == 2 else ""))
    return chain


def request_body(model, messages, schema, max_tokens, supported, reasoning="off", provider=""):
    """The chat request, with only the settings the model takes, so a provider that ignores one is never chosen."""
    if reasoning not in REASONING:
        raise ValueError(f"reasoning must be one of {REASONING}")
    body = {"model": model, "messages": messages, "provider": {"require_parameters": True}}
    if provider:
        body["provider"]["only"] = [provider]
    for name, value in (("temperature", 0), ("seed", 1), ("max_tokens", max_tokens)):
        if name in supported:
            body[name] = value
    if "structured_outputs" in supported:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "reply", "strict": True, "schema": schema},
        }
    elif "response_format" in supported:
        body["response_format"] = {"type": "json_object"}
    if "reasoning" in supported:
        body["reasoning"] = {"enabled": False} if reasoning == "off" else {"effort": reasoning, "exclude": True}
    return body


def retry_wait(status, headers, attempt, now):
    """Seconds to wait before trying a failed request again, or None when trying again cannot help."""
    if attempt >= MAX_ATTEMPTS:
        return None
    header = {name.lower(): value for name, value in headers.items()}
    if status == 429:
        if "retry-after" in header:
            return float(header["retry-after"])
        if "x-ratelimit-reset" in header:  # milliseconds since 1970
            return max(1.0, int(header["x-ratelimit-reset"]) / 1000 - now)
        return 10.0 * 2**attempt
    if status in RETRY_STATUS:
        return 5.0 * 2**attempt
    return None


def has_answer(reply):
    choices = reply.get("choices") or [{}]
    return bool((choices[0].get("message") or {}).get("content"))


def has_vectors(count):
    """A check that an embedding reply holds one vector for each text sent."""
    return lambda reply: len(reply.get("data") or []) == count


_models = {"at": 0.0, "list": ()}


def model_list():
    """OpenRouter's public list of chat models, read again every few hours."""
    if time.time() - _models["at"] > MODEL_LIST_AGE or not _models["list"]:
        try:
            with urllib.request.urlopen(f"{settings.APMS_SIMILARITY_URL}/models", timeout=60) as response:
                _models["list"] = tuple(json.loads(response.read())["data"])
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError, KeyError) as exc:
            raise ModelStopped(f"OpenRouter cannot be reached: {exc}") from exc
        _models["at"] = time.time()
    return _models["list"]


def supported_parameters(model, models):
    """The settings the model takes. A model OpenRouter no longer lists has stopped."""
    for m in models:
        if m["id"] == model:
            return set(m.get("supported_parameters") or ())
    raise ModelStopped(f"OpenRouter has no model {model}")


class Session:
    """Sends one request at a time, at most one every APMS_SIMILARITY_PACE seconds, and tries again when that helps."""

    def __init__(self, key=None, send=None, sleep=time.sleep):
        self._key = key or settings.APMS_SIMILARITY_API_KEY
        if not self._key:
            raise AccountStopped("no OpenRouter key is configured")
        self._send = send or self._post
        self._sleep = sleep
        self._pace = settings.APMS_SIMILARITY_PACE
        self._last = -self._pace

    def post(self, path, body, usable):
        """The first usable reply, with how long it took and how many attempts it needed."""
        data = json.dumps(body).encode()
        name = body.get("model", path)
        for attempt in range(MAX_ATTEMPTS + 1):
            self._sleep(max(0.0, self._last + self._pace - time.monotonic()))
            self._last = time.monotonic()
            status, headers, reply = self._send(path, data)
            if status == 200 and not reply.get("error") and usable(reply):
                return reply, {"wall_ms": round((time.monotonic() - self._last) * 1000), "attempts": attempt + 1}
            if status == 200:  # an error from the provider inside a normal reply, or an empty answer
                status = (reply.get("error") or {}).get("code", 502)
            wait = retry_wait(status, headers, attempt, time.time())
            if wait is None:
                detail = str((reply.get("error") or {}).get("message", ""))[:200]
                stopped = AccountStopped if status in ACCOUNT_STATUS else ModelStopped
                raise stopped(f"{name}: request failed with status {status}: {detail}")
            if wait > LONGEST_WAIT:
                stopped = FreeDayOver if is_free(name) else AccountStopped
                raise stopped(
                    f"the day's limit is reached; it resets in {wait / 3600:.1f} hours", resume_at=time.time() + wait
                )
            log.info("Similarity request to %s got status %s; trying again in %.0fs", name, status, wait)
            self._sleep(wait)
        raise ModelStopped(f"{name}: no answer after {MAX_ATTEMPTS + 1} attempts")

    def _post(self, path, data):
        request = urllib.request.Request(
            f"{settings.APMS_SIMILARITY_URL}{path}",
            data=data,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.status, dict(response.headers), json.loads(response.read())
        except urllib.error.HTTPError as exc:
            try:
                reply = json.loads(exc.read())
            except ValueError:
                reply = {}
            return exc.code, dict(exc.headers or {}), reply if isinstance(reply, dict) else {}
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError):
            return None, {}, {}


class Chain:
    """Chat models in order of preference. A model that stops is skipped for COOL_OFF seconds, and every free model
    until the reset once the day's free requests are used up; when the account stops, so does every model."""

    def __init__(self, entries, session, models=None, clock=time.time):
        self.entries = [Entry(*entry) for entry in entries]
        self.session = session
        self._models = models
        self._clock = clock
        self._stopped_until = {}
        self._free_until = 0.0

    def ask(self, messages, schema, max_tokens):
        """The reply's text, what it took, and the label of the model that answered."""
        for model, reasoning, provider in self.entries:
            name = label(model, reasoning, provider)
            now = self._clock()
            if self._stopped_until.get(name, 0) > now or (is_free(model) and self._free_until > now):
                continue
            try:
                supported = supported_parameters(model, self._models if self._models is not None else model_list())
                body = request_body(model, messages, schema, max_tokens, supported, reasoning, provider)
                reply, info = self.session.post("/chat/completions", body, has_answer)
            except FreeDayOver as exc:
                self._free_until = exc.resume_at
                log.warning("Similarity: %s; free models wait for the reset", exc)
                continue
            except ModelStopped as exc:
                self._stopped_until[name] = self._clock() + COOL_OFF
                log.warning("Similarity model %s stopped (%s); trying the next one", name, exc)
                continue
            usage = reply.get("usage") or {}
            info = {
                **info,
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
            }
            return reply["choices"][0]["message"]["content"], info, name
        if self._free_until > self._clock() and all(is_free(entry.model) for entry in self.entries):
            raise FreeDayOver("the day's free limit is reached and no paid model is listed", self._free_until)
        raise ModelStopped("every model in the chain has stopped")


class Embedder:
    """An embedding model on OpenRouter: texts in, vectors out, EMBED_BATCH texts a request."""

    def __init__(self, model, session):
        self.model = model
        self.session = session

    def embed(self, texts):
        vectors = []
        for start in range(0, len(texts), EMBED_BATCH):
            batch = texts[start : start + EMBED_BATCH]
            body = {"model": self.model, "input": batch, "encoding_format": "float"}
            reply, _ = self.session.post("/embeddings", body, has_vectors(len(batch)))
            vectors += [row["embedding"] for row in sorted(reply["data"], key=lambda row: row["index"])]
        return vectors
