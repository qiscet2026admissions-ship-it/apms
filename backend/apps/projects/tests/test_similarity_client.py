"""OpenRouter requests for the similarity check, without the network (ported from the pilot's tested client)."""

import time
import urllib.error

import pytest

from apps.projects import similarity_client as client

MESSAGES = [{"role": "user", "content": "Title: Test"}]
SCHEMA = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}
EVERYTHING = {"structured_outputs", "response_format", "temperature", "seed", "max_tokens", "reasoning"}
MODELS = [
    {"id": "a/one:free", "supported_parameters": sorted(EVERYTHING)},
    {"id": "b/two:free", "supported_parameters": ["response_format"]},
]
ANSWER = (200, {}, {"choices": [{"message": {"content": '{"a": "yes"}'}}], "usage": {"prompt_tokens": 9}})


def test_request_body_asks_for_the_reply_schema_without_reasoning_when_the_model_supports_both():
    body = client.request_body("a/one:free", MESSAGES, SCHEMA, 40, EVERYTHING)
    assert (body["model"], body["messages"]) == ("a/one:free", MESSAGES)
    assert (body["temperature"], body["seed"], body["max_tokens"]) == (0, 1, 40)
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "reply", "strict": True, "schema": SCHEMA},
    }
    assert body["reasoning"] == {"enabled": False}
    assert body["provider"] == {"require_parameters": True}


def test_request_body_falls_back_to_plain_json_and_sends_only_settings_the_model_takes():
    body = client.request_body("b/two:free", MESSAGES, SCHEMA, 40, {"response_format", "temperature"})
    assert body["response_format"] == {"type": "json_object"}
    assert not {"seed", "max_tokens", "reasoning"} & body.keys()
    assert client.request_body("a/one:free", MESSAGES, SCHEMA, 40, EVERYTHING, "low")["reasoning"] == {
        "effort": "low",
        "exclude": True,
    }


def test_retry_wait_follows_the_rate_limit_headers_and_gives_up_when_trying_again_cannot_help():
    assert client.retry_wait(429, {"Retry-After": "7"}, attempt=0, now=0.0) == 7
    assert client.retry_wait(429, {"X-RateLimit-Reset": "65000"}, attempt=0, now=5.0) == 60
    assert client.retry_wait(429, {}, attempt=2, now=0.0) == 40
    assert client.retry_wait(502, {}, attempt=1, now=0.0) == 10
    assert client.retry_wait(None, {}, attempt=0, now=0.0) == 5  # no reply at all: a network error
    assert client.retry_wait(502, {}, attempt=client.MAX_ATTEMPTS, now=0.0) is None
    for status in (400, 401, 402, 404):
        assert client.retry_wait(status, {}, attempt=0, now=0.0) is None


def test_parse_chain_reads_models_in_order_each_with_an_optional_reasoning_setting_and_provider():
    assert client.parse_chain("a/one:free, b/two:free@low, c/three@off@crusoe, d/four@high@crusoe") == [
        ("a/one:free", "off", ""),
        ("b/two:free", "low", ""),
        ("c/three", "off", "crusoe"),
        ("d/four", "high", "crusoe"),
    ]
    for typo in ("a/one:free@lots", "c/three@crusoe", "c/three@off@crusoe@other"):
        with pytest.raises(ValueError, match="reasoning"):
            client.parse_chain(typo)


def test_a_pinned_model_is_sent_only_to_its_provider():
    assert client.request_body("c/three", MESSAGES, SCHEMA, 40, EVERYTHING, provider="crusoe")["provider"] == {
        "require_parameters": True,
        "only": ["crusoe"],
    }
    assert client.request_body("a/one:free", MESSAGES, SCHEMA, 40, EVERYTHING)["provider"] == {
        "require_parameters": True
    }


def fake_session(*replies):
    """A session whose requests get the given (status, headers, reply) answers in turn, and whose waits are noted."""
    answers, waits = iter(replies), []
    session = client.Session(key="test", send=lambda path, data: next(answers), sleep=waits.append)
    return session, waits


def test_session_tries_again_after_a_rate_limit_or_an_empty_reply():
    empty = (200, {}, {"choices": [{"message": {"content": ""}}]})
    session, waits = fake_session((429, {"Retry-After": "2"}, {"error": {"code": 429}}), empty, ANSWER)
    reply, info = session.post("/chat/completions", {}, client.has_answer)
    assert reply["choices"][0]["message"]["content"] == '{"a": "yes"}'
    assert info["attempts"] == 3
    assert 2 in waits


def test_a_provider_that_stays_busy_or_a_refused_setting_stops_that_model_only():
    busy = (429, {}, {"error": {"code": 429, "message": "Provider returned error"}})
    session, _ = fake_session(*[busy] * (client.MAX_ATTEMPTS + 1))
    with pytest.raises(client.ModelStopped, match="Provider returned error"):
        session.post("/chat/completions", {"model": "a/one:free"}, client.has_answer)
    session, _ = fake_session((400, {}, {"error": {"code": 400, "message": "Reasoning is mandatory"}}))
    with pytest.raises(client.ModelStopped, match="Reasoning is mandatory"):
        session.post("/chat/completions", {"model": "a/one:free"}, client.has_answer)


def test_the_day_s_limit_stops_every_model_and_says_when_it_resets():
    reset = time.time() + 20 * 3600
    session, _ = fake_session((429, {"X-RateLimit-Reset": str(int(reset * 1000))}, {"error": {"code": 429}}))
    with pytest.raises(client.AccountStopped, match="limit") as stopped:
        session.post("/chat/completions", {}, client.has_answer)
    assert abs(stopped.value.resume_at - reset) < 5
    session, _ = fake_session((401, {}, {"error": {"code": 401, "message": "No auth credentials found"}}))
    with pytest.raises(client.AccountStopped, match="No auth"):
        session.post("/chat/completions", {}, client.has_answer)


def test_a_missing_key_stops_the_account():
    with pytest.raises(client.AccountStopped, match="key"):
        client.Session(key="")


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_a_chain_moves_to_the_next_model_when_one_stops_and_returns_to_it_after_a_while():
    busy = (429, {}, {"error": {"code": 429, "message": "Provider returned error"}})
    session, _ = fake_session(*[busy] * (client.MAX_ATTEMPTS + 1), ANSWER, ANSWER, ANSWER)
    clock = Clock()
    chain = client.Chain([("a/one:free", "off"), ("b/two:free", "low")], session, models=MODELS, clock=clock)
    content, info, label = chain.ask(MESSAGES, SCHEMA, 40)
    assert (content, label) == ('{"a": "yes"}', "b/two:free (reasoning low)")
    assert info["prompt_tokens"] == 9
    assert chain.ask(MESSAGES, SCHEMA, 40)[2] == "b/two:free (reasoning low)"
    clock.now += client.COOL_OFF + 1
    assert chain.ask(MESSAGES, SCHEMA, 40)[2] == "a/one:free (reasoning off)"


def test_a_chain_skips_a_model_openrouter_no_longer_lists():
    session, _ = fake_session(ANSWER)
    chain = client.Chain([("gone/model:free", "off"), ("b/two:free", "off")], session, models=MODELS)
    assert chain.ask(MESSAGES, SCHEMA, 40)[2] == "b/two:free (reasoning off)"


def test_a_chain_stops_at_the_account_limit_and_when_every_model_has_stopped():
    session, _ = fake_session((402, {}, {"error": {"code": 402, "message": "Insufficient credits"}}))
    chain = client.Chain([("a/one:free", "off"), ("b/two:free", "off")], session, models=MODELS)
    with pytest.raises(client.AccountStopped):
        chain.ask(MESSAGES, SCHEMA, 40)
    refused = (400, {}, {"error": {"code": 400, "message": "bad"}})
    session, _ = fake_session(refused, refused)
    chain = client.Chain([("a/one:free", "off"), ("b/two:free", "off")], session, models=MODELS)
    with pytest.raises(client.ModelStopped, match="every model"):
        chain.ask(MESSAGES, SCHEMA, 40)


PAID = [*MODELS, {"id": "c/three", "supported_parameters": sorted(EVERYTHING)}]


def free_day_over(reset):
    headers = {"X-RateLimit-Reset": str(int(reset * 1000))}
    return 429, headers, {"error": {"code": 429, "message": "Rate limit exceeded: free-models-per-day"}}


def test_when_the_free_day_is_over_a_paid_model_answers_and_no_free_model_is_asked_until_the_reset():
    reset = time.time() + 20 * 3600
    sent = []
    answers = iter([free_day_over(reset), ANSWER, ANSWER, ANSWER])

    def send(path, data):
        import json

        sent.append(json.loads(data))
        return next(answers)

    session = client.Session(key="test", send=send, sleep=lambda seconds: None)
    clock = Clock()
    clock.now = time.time()
    entries = client.parse_chain("a/one:free, b/two:free, c/three@off@crusoe")
    chain = client.Chain(entries, session, models=PAID, clock=clock)
    assert chain.ask(MESSAGES, SCHEMA, 40)[2] == "c/three (reasoning off, crusoe)"
    assert chain.ask(MESSAGES, SCHEMA, 40)[2] == "c/three (reasoning off, crusoe)"
    assert [body["model"] for body in sent] == ["a/one:free", "c/three", "c/three"]
    assert sent[1]["provider"] == {"require_parameters": True, "only": ["crusoe"]}
    clock.now = reset + 1
    assert chain.ask(MESSAGES, SCHEMA, 40)[2] == "a/one:free (reasoning off)"


def test_with_only_free_models_the_free_day_pauses_the_chain_until_the_reset():
    reset = time.time() + 20 * 3600
    session, _ = fake_session(free_day_over(reset), ANSWER)
    chain = client.Chain(client.parse_chain("a/one:free, b/two:free"), session, models=PAID)
    with pytest.raises(client.AccountStopped, match="limit") as stopped:
        chain.ask(MESSAGES, SCHEMA, 40)
    assert abs(stopped.value.resume_at - reset) < 5


def test_without_a_network_every_model_stops_instead_of_failing(monkeypatch):
    def unreachable(*args, **kwargs):
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(client.urllib.request, "urlopen", unreachable)
    monkeypatch.setitem(client._models, "list", ())
    with pytest.raises(client.ModelStopped, match="cannot be reached"):
        client.model_list()
    session, _ = fake_session(ANSWER)
    chain = client.Chain([("a/one:free", "off"), ("b/two:free", "off")], session)
    with pytest.raises(client.ModelStopped, match="every model"):
        chain.ask(MESSAGES, SCHEMA, 40)


def test_the_embedder_sends_at_most_32_texts_a_request_and_keeps_their_order():
    sent = []

    def send(path, data):
        import json

        texts = json.loads(data)["input"]
        sent.append(len(texts))
        rows = [{"index": i, "embedding": [float(len(text))]} for i, text in enumerate(texts)]
        return 200, {}, {"data": list(reversed(rows))}

    session = client.Session(key="test", send=send, sleep=lambda seconds: None)
    vectors = client.Embedder("e/embed:free", session).embed(["a" * n for n in range(1, 41)])
    assert sent == [32, 8]
    assert vectors == [[float(n)] for n in range(1, 41)]
