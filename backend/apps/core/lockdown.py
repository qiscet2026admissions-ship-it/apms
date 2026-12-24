"""Emergency lockdown (BR-329): one designated Admin shuts everyone else out of the portal and the database.

The state is one small file outside the database, the uploads and the backups. It is read on every request. A file
that cannot be read opens the portal, by the user's decision of 22 Dec 2026, and locks it again once it can be read.
"""

import datetime
import json
import logging
import os
import secrets
import threading
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.sessions.models import Session
from django.db import Error as DatabaseError
from django.utils import timezone

from apps.audit.services import record

from . import lockdown_db, restore

log = logging.getLogger("apms.lockdown")

MIN_PASSPHRASE = 15
MAX_TRIES = 5
TRIES_WAIT = 15 * 60
DB_RETRY = 30  # seconds before the database is made to match the state again after a failure
SESSION_KEY = "lockdown_id"  # set once the passphrase was given for this lock
WRONG = "The password or passphrase is not correct."

ENTITY = ("lockdown", None)


class LockdownError(Exception):
    """Nothing was changed; the message is shown to the Admin."""


class Unreadable(Exception):
    pass


@dataclass(frozen=True)
class State:
    admin_id: int
    admin_login: str
    passphrase: str = ""  # a password hash; empty after a hand-over, until the new Admin sets their own
    lock_id: str = ""  # empty while open
    locked_at: float = 0.0
    tries: int = 0
    wait_until: float = 0.0

    @property
    def locked(self):
        return bool(self.lock_id)


_guard = threading.RLock()  # Windows refuses to replace a file while another thread has it open
_last_seen = None  # what the database was last made to match: "", "unreadable" or a lock id
_retry_at = 0.0
database_problem = ""


def configured():
    return bool(settings.APMS_LOCKDOWN_ROOT)


def _path():
    return Path(settings.APMS_LOCKDOWN_ROOT) / "state.json"


def _read():
    """The saved state, or None before lockdown is set up."""
    if not configured():
        return None
    with _guard:
        for attempt in range(3):
            try:
                return State(**json.loads(_path().read_text(encoding="utf-8")))
            except FileNotFoundError:
                return None
            except OSError as exc:  # a virus scanner or backup tool may hold the file for a moment
                problem = exc
                if attempt < 2 and _last_seen != "unreadable":
                    time.sleep(0.05)
            except (ValueError, TypeError) as exc:
                raise Unreadable(str(exc)) from exc
        raise Unreadable(str(problem)) from problem


def _write(state):
    path = _path()
    temporary = path.with_suffix(".new")
    with _guard:
        with temporary.open("w", encoding="utf-8") as out:
            json.dump(asdict(state), out)
            out.flush()
            os.fsync(out.fileno())
        for attempt in range(10):
            try:
                os.replace(temporary, path)
                return
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.05)


def current():
    """The state, or None when lockdown is not set up or its file cannot be read."""
    try:
        return _read()
    except Unreadable:
        return None  # sync() logs and audits it


def unreadable():
    try:
        _read()
    except Unreadable:
        return True
    return False


def is_locked():
    state = current()
    return state is not None and state.locked


def is_designated(user):
    state = current()
    return state is not None and user is not None and user.pk == state.admin_id


def sync():
    """Make the database match the state file when it changed. Called at startup and on every request."""
    global _last_seen, _retry_at, database_problem
    if not configured():
        return None
    with _guard:
        problem = None
        try:
            state = _read()
            seen = state.lock_id if state else ""
        except Unreadable as exc:
            state, seen, problem = None, "unreadable", exc
        if seen == _last_seen or (database_problem and time.time() < _retry_at):
            return state
        before = _last_seen
        try:
            if seen and seen != "unreadable":
                lockdown_db.block()
                if before == "unreadable":
                    Session.objects.all().delete()
                    log.warning("The lock file can be read again: APMS is locked again")
                    record(None, "lockdown.relocked", ENTITY)
            else:
                # `before` is None at startup, when an unlock may have been cut short.
                lockdown_db.allow()
                if problem:
                    log.error("The lock file cannot be read, so APMS is open: %s", problem)
                    record(None, "lockdown.reopened", ENTITY, new={"reason": str(problem)[:300]})
        except (DatabaseError, lockdown_db.DatabaseLockError) as exc:
            log.exception("The database could not be made to match the lockdown state")
            database_problem, _retry_at = str(exc), time.time() + DB_RETRY
            return state
        _last_seen, database_problem = seen, ""
        return state


def _count_wrong(state, user):
    tries = state.tries + 1
    wait_until = time.time() + TRIES_WAIT if tries >= MAX_TRIES else 0.0
    _write(replace(state, tries=0 if wait_until else tries, wait_until=wait_until))
    record(user, "lockdown.wrong_secret", ENTITY)


def check_passphrase(user, passphrase, password=None):
    """Raise unless both secrets are right; five wrong tries stop this step for 15 minutes."""
    with _guard:
        state = current()
        if state is None or not state.passphrase or user.pk != state.admin_id:
            raise LockdownError("Only the designated Admin can do this.")
        if state.wait_until > time.time():
            minutes = int((state.wait_until - time.time()) // 60) + 1
            raise LockdownError(f"Too many wrong tries. Try again in {minutes} minute{'s' if minutes > 1 else ''}.")
        right = check_password(passphrase, state.passphrase)
        if password is not None:
            right = user.check_password(password) and right
        if not right:
            _count_wrong(state, user)
            raise LockdownError(WRONG if password is not None else "The passphrase is not correct.")
        if state.tries or state.wait_until:
            state = replace(state, tries=0, wait_until=0.0)
            _write(state)
        return state


def _new_hash(user, passphrase, again):
    if len(passphrase) < MIN_PASSPHRASE:
        raise LockdownError(f"Use at least {MIN_PASSPHRASE} characters for the passphrase.")
    if passphrase != again:
        raise LockdownError("The two passphrases are not the same.")
    if user.check_password(passphrase):
        raise LockdownError("Use a passphrase that is different from your password.")
    return make_password(passphrase)


def may_set_up(user):
    """No designated Admin yet, one waiting to set a passphrase, or one whose account an older backup removed."""
    from apps.accounts.models import User

    if unreadable():
        return False
    state = current()
    if state is None:
        return True
    if state.locked:
        return False
    if user.pk == state.admin_id:
        return not state.passphrase
    return not User.objects.filter(pk=state.admin_id).exists()


def set_up(user, password, passphrase, again):
    with _guard:
        if not may_set_up(user):
            raise LockdownError("Lockdown is already set up.")
        if not user.check_password(password):
            raise LockdownError("The password is not correct.")
        _write(State(user.pk, user.login_id, _new_hash(user, passphrase, again)))
    record(user, "lockdown.set_up", ENTITY)


def change_passphrase(user, password, passphrase, new, again):
    with _guard:
        state = check_passphrase(user, passphrase, password)
        _write(replace(state, passphrase=_new_hash(user, new, again)))
    record(user, "lockdown.passphrase_change", ENTITY)


def hand_over(user, password, passphrase, new_admin):
    with _guard:
        state = check_passphrase(user, passphrase, password)
        if state.locked:
            raise LockdownError("Unlock APMS before handing over.")
        _write(State(new_admin.pk, new_admin.login_id))
    record(user, "lockdown.hand_over", ENTITY, old={"admin": user.login_id}, new={"admin": new_admin.login_id})


def lock(user, password, passphrase):
    """Lock the portal, then the database. Returns what is still wrong with the database, or an empty string."""
    global _last_seen, _retry_at, database_problem
    with _guard:
        state = check_passphrase(user, passphrase, password)
        if state.locked:
            raise LockdownError("APMS is already locked.")
        _write(replace(state, lock_id=secrets.token_urlsafe(16), locked_at=time.time()))
        if restore.in_progress():  # checked after locking: a restore checks the lock after it starts
            _write(state)
            raise LockdownError("A backup is being restored. Lock APMS when it has finished.")
        try:
            Session.objects.all().delete()
            lockdown_db.block(end_own=True)
            _last_seen, database_problem = current().lock_id, ""
        except (DatabaseError, lockdown_db.DatabaseLockError) as exc:
            log.exception("APMS is locked but the database is not")
            _last_seen, _retry_at, database_problem = None, time.time() + DB_RETRY, str(exc)
    log.warning("APMS was locked by %s", user.login_id)
    record(user, "lockdown.lock", ENTITY, new={"database_locked": not database_problem})
    return database_problem


def try_database_again():
    global _retry_at
    _retry_at = 0.0
    sync()
    return database_problem


def unlock(user, password, passphrase):
    global _last_seen, database_problem
    with _guard:
        state = check_passphrase(user, passphrase, password)
        if not state.locked:
            raise LockdownError("APMS is not locked.")
        try:
            lockdown_db.allow()
        except (DatabaseError, lockdown_db.DatabaseLockError) as exc:
            log.exception("The database could not be unlocked")
            raise LockdownError(f"APMS is still locked, because the database could not be unlocked: {exc}") from exc
        _write(replace(state, lock_id="", locked_at=0.0))
        _last_seen, database_problem = "", ""
    log.warning("APMS was unlocked by %s", user.login_id)
    since = datetime.datetime.fromtimestamp(state.locked_at, tz=timezone.get_current_timezone())
    record(user, "lockdown.unlock", ENTITY, old={"locked_at": since.isoformat(timespec="seconds")})


def may_pass(request, state):
    """Whether a request from a signed-in or anonymous visitor may go on (the sign-in page is separate)."""
    user = request.user
    if state is None:
        return True
    designated = user.is_authenticated and user.pk == state.admin_id
    if designated and not request.is_secure():
        return False  # this account works only over https, locked or not
    if not state.locked:
        return True
    return designated and request.session.get(SESSION_KEY) == state.lock_id
