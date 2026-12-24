"""The similarity check's reading thread: one per web process, started by the first page that asks for a result.

It sends one request at a time to OpenRouter, paced under the free models' limit. Private previews go first, then the
texts someone is waiting for, then the rest of the semester. When the day's free requests run out, the paid model at
the end of the chain carries on, and without one it pauses until they reset; when every chat model has stopped it
waits a while and tries again. Nothing here blocks a page: pages read the
stored results and, for previews, poll this thread's memory. The live server has no scheduled task, so a thread inside
the web process needs no new service to run.
"""

import logging
import threading
import time

from django.conf import settings
from django.db import close_old_connections

from apps.core import lockdown, restore

from . import similarity
from . import similarity_client as client

log = logging.getLogger("apms.similarity")

SYNC_EVERY = 120  # seconds between looks at the semesters' current versions
IDLE_WAIT = 60  # longest sleep when there is nothing to read
PREVIEW_IDLE = 10 * 60  # a preview nobody has looked at for this long is dropped
NO_ANSWER_WAIT = 15 * 60  # every chat model stopped: try again after this
REFUSED_WAIT = 60 * 60  # no key, or the key refused: look again after this
ERROR_WAIT = 60


def _openrouter():
    """The chat chain's and the embedder's request functions, sharing one paced session."""
    session = client.Session()
    chain = client.Chain(client.parse_chain(settings.APMS_SIMILARITY_MODELS), session)
    return chain.ask, client.Embedder(settings.APMS_SIMILARITY_EMBEDDER, session).embed


class Worker:
    def __init__(self, make_models=_openrouter, clock=time.time):
        self._make_models = make_models
        self._models = None
        self._clock = clock
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._previews = {}  # token -> Preview
        self._current = {}
        self._synced = None
        self.paused_until = 0.0
        self.note = ""  # why it paused, for the log and the server's own pages
        self.limited = False  # paused for the day's free requests, rather than unable to run

    # -- what pages call

    def kick(self):
        """Something changed: look at the versions again and get on with it."""
        self._synced = None
        self._wake.set()

    def add_preview(self, preview):
        """Queue a private check. A newer check by the same person of the same project replaces the older one."""
        with self._lock:
            for token, older in list(self._previews.items()):
                if older.user_id == preview.user_id and older.project_id == preview.project_id:
                    del self._previews[token]
            preview.created = preview.seen = self._clock()
            self._previews[preview.token] = preview
        self._wake.set()

    def preview(self, token, user_id):
        """The person's own preview, or None: a token never shows anyone else's check."""
        with self._lock:
            found = self._previews.get(token)
            if found is None or found.user_id != user_id:
                return None
            found.seen = self._clock()
            return found

    def paused(self):
        return self._clock() < self.paused_until

    # -- the work

    def run_once(self):
        """Do one request's worth of work; False when there is nothing to do now. Model errors are raised."""
        now = self._clock()
        with self._lock:
            for token, preview in list(self._previews.items()):
                if now - preview.seen > PREVIEW_IDLE:
                    del self._previews[token]
            waiting = sorted((p for p in self._previews.values() if not p.finished), key=lambda p: p.created)
        if self._models is None:
            self._models = self._make_models()
        ask, embed = self._models
        if self._synced is None or now - self._synced > SYNC_EVERY:
            self._current = similarity.sync_all()
            self._synced = now
        for preview in waiting:
            if similarity.advance_preview(preview, ask, embed):
                return True
        return similarity.work_once(ask, embed, self._current)

    def step(self):
        """run_once, pausing on the account's limit or when no model answers; False when it did nothing."""
        if self.paused() or restore.in_progress() or lockdown.is_locked():
            return False
        try:
            did = self.run_once()
        except client.AccountStopped as exc:
            self.paused_until = exc.resume_at or self._clock() + REFUSED_WAIT
            self.note, self.limited = str(exc), exc.resume_at is not None
            self._models = None  # a key added meanwhile is picked up after the pause
            log.warning("Similarity reading paused: %s", exc)
            return False
        except client.ModelStopped as exc:
            self.paused_until = self._clock() + NO_ANSWER_WAIT
            self.note, self.limited = str(exc), False
            log.warning("Similarity reading paused: %s", exc)
            return False
        except Exception:
            self.paused_until = self._clock() + ERROR_WAIT
            self.note, self.limited = "an unexpected error; see the log", False
            log.exception("Similarity reading failed")
            return False
        finally:
            close_old_connections()
        self.note = ""
        return did

    def loop(self):
        while True:
            if not self.step():
                wait = IDLE_WAIT if not self.paused() else min(IDLE_WAIT, self.paused_until - self._clock())
                self._wake.wait(timeout=max(1.0, wait))
                self._wake.clear()

    def start(self):
        threading.Thread(target=self.loop, name="apms-similarity", daemon=True).start()


_worker = None
_start_lock = threading.Lock()


def get():
    """The process's worker, started on first use; None while the check is switched off."""
    global _worker
    if not settings.APMS_SIMILARITY_ENABLED:
        return None
    with _start_lock:
        if _worker is None:
            _worker = Worker()
            if settings.APMS_SIMILARITY_WORKER:
                _worker.start()
        return _worker
