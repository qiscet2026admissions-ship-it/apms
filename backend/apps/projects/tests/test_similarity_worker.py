"""The similarity check's reading thread, driven one step at a time with fake models (no thread, no network)."""

import pytest

from apps.projects import similarity, similarity_worker
from apps.projects import similarity_client as client
from apps.projects.tests import test_similarity
from apps.projects.tests.test_similarity import FakeModels, approve, brief

world = test_similarity.world  # the three Batches of one Section


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def worker_with(models, clock):
    return similarity_worker.Worker(make_models=lambda: (models.ask, models.embed), clock=clock)


def test_a_preview_goes_before_the_semester_s_reading_and_only_its_owner_sees_it(world):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("storm"))
    models = FakeModels()
    worker = worker_with(models, Clock())
    preview = similarity.Preview(world["c"], brief("parking", words="draft"), user_id=7)
    worker.add_preview(preview)
    assert worker.run_once()
    assert models.asked == ["specific"]  # the preview's first question, before any stored text is read
    assert worker.preview(preview.token, user_id=7) is preview
    assert worker.preview(preview.token, user_id=8) is None
    while worker.run_once():
        pass
    assert worker.preview(preview.token, user_id=7).result.count == 1


def test_a_newer_check_by_the_same_person_replaces_the_older_and_unwatched_ones_are_dropped(world):
    clock = Clock()
    worker = worker_with(FakeModels(), clock)
    first = similarity.Preview(world["a"], brief("parking"), user_id=7)
    second = similarity.Preview(world["a"], brief("storm"), user_id=7)
    worker.add_preview(first)
    worker.add_preview(second)
    assert worker.preview(first.token, user_id=7) is None
    clock.now += similarity_worker.PREVIEW_IDLE + 1
    worker.run_once()
    assert worker.preview(second.token, user_id=7) is None


def test_the_day_s_limit_pauses_the_reading_until_it_resets(world):
    approve(world["a"], brief("parking"))
    approve(world["b"], brief("parking", words="again"))
    clock = Clock()
    models = FakeModels()
    limited = {"on": True}

    def ask(messages, schema, max_tokens):
        if limited["on"]:
            raise client.AccountStopped("the day's limit is reached", resume_at=clock.now + 3600)
        return models.ask(messages, schema, max_tokens)

    worker = similarity_worker.Worker(make_models=lambda: (ask, models.embed), clock=clock)
    assert worker.step() is False
    assert (worker.paused_until, worker.limited) == (clock.now + 3600, True)
    limited["on"] = False
    assert worker.step() is False  # still paused
    clock.now += 3601
    while worker.step():
        pass
    assert similarity.result(world["a"], similarity.APPROVED).count == 1


def test_a_missing_key_pauses_the_reading_and_says_why(world):
    approve(world["a"], brief("parking"))

    def no_key():
        raise client.AccountStopped("no OpenRouter key is configured")

    clock = Clock()
    worker = similarity_worker.Worker(make_models=no_key, clock=clock)
    assert worker.step() is False
    assert worker.paused_until > clock.now
    assert "key" in worker.note and not worker.limited


@pytest.mark.parametrize("enabled", [False, True])
def test_the_thread_starts_only_when_the_check_is_on_and_allowed_to_run(settings, enabled, monkeypatch):
    settings.APMS_SIMILARITY_ENABLED = enabled
    settings.APMS_SIMILARITY_WORKER = True
    started = []
    monkeypatch.setattr(similarity_worker.Worker, "start", lambda self: started.append(self))
    monkeypatch.setattr(similarity_worker, "_worker", None)
    worker = similarity_worker.get()
    assert (worker is not None) == enabled
    assert len(started) == (1 if enabled else 0)
    assert similarity_worker.get() is worker
    assert len(started) == (1 if enabled else 0)
