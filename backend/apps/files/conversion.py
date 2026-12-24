"""Office files as PDFs, made by the separate converter service (deploy/preview).

APMS and the converter share only the exchange folder: APMS puts a copy in `inbox`, the converter works on it in `work`
and leaves `<name>.pdf` or `<name>.error` in `outbox`, where it also touches `alive` every few seconds. What it leaves
there is not trusted: it has been reading students' files.
"""

import contextlib
import logging
import os
import shutil
import stat
import threading
import time
import uuid
from pathlib import Path

from django.conf import settings

log = logging.getLogger("apms.previews")

READY, PREPARING, FAILED = "ready", "preparing", "failed"

MAX_INPUT = 50 * 1024 * 1024
MAX_OUTPUT = 100 * 1024 * 1024
CACHE_BYTES = 2 * 1024 * 1024 * 1024
ALIVE_SECONDS = 20

UNREADABLE = "This file can't be previewed. It may be damaged or password-protected."
TOO_LARGE = "This file is too large to preview."
TOO_SLOW = "This file took too long to prepare."
UNAVAILABLE = "Previews of Office files aren't available right now."

_lock = threading.Lock()  # one page asks every second for each open viewer; the web server is one process


def _name(record, extension):
    """The contents decide the name, so a changed file never meets an old preview."""
    return f"{record.sha256}{extension}"


def _cache():
    return Path(settings.APMS_PREVIEW_CACHE)


def stored(record, extension):
    """The stored preview, marked as just used, or None."""
    path = _cache() / f"{_name(record, extension)}.pdf"
    try:
        os.utime(path)
    except FileNotFoundError:
        return None
    return path


def request(record, source, extension):
    """(state, message): the preview is ready, on its way, or cannot be made. Queues the file when nobody has yet."""
    with _lock:
        if stored(record, extension):
            return READY, ""
        name = _name(record, extension)
        if (_cache() / f"{name}.failed").exists():
            return FAILED, UNREADABLE
        if source.stat().st_size > MAX_INPUT:
            return FAILED, TOO_LARGE
        if not settings.APMS_PREVIEW_EXCHANGE:
            return FAILED, UNAVAILABLE
        exchange = Path(settings.APMS_PREVIEW_EXCHANGE)
        # Looked for before the outbox: a file that finishes in between is then found there, not queued again.
        waiting = (exchange / "inbox" / name).exists() or (exchange / "work" / name).exists()
        finished = _collect(exchange / "outbox", name)
        if finished:
            return finished
        if not _alive(exchange):
            return FAILED, UNAVAILABLE
        if not waiting:
            _place(source, exchange / "inbox" / name)
        return PREPARING, ""


def _alive(exchange):
    try:
        return time.time() - (exchange / "outbox" / "alive").stat().st_mtime < ALIVE_SECONDS
    except FileNotFoundError:
        return False


def _place(source, target):
    """Copy under a passing name, so nobody ever reads half a file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(f"{uuid.uuid4().hex}.part")
    try:
        shutil.copyfile(source, part)
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)


def _collect(outbox, name):
    """Take the converter's answer for this file, if it has left one."""
    error, made = outbox / f"{name}.error", outbox / f"{name}.pdf"
    if _is_plain_file(error):
        slow = error.stat().st_size < 100 and error.read_text(encoding="ascii", errors="replace").strip() == "timeout"
        error.unlink()
        if slow:  # the server may only have been busy: the next opening tries again
            return FAILED, TOO_SLOW
        return _give_up(name)
    if not made.exists():
        return None
    if not _is_plain_file(made) or made.stat().st_size > MAX_OUTPUT or not _is_pdf(made):
        log.warning("The converter's result for %s was refused.", name)
        made.unlink()
        return _give_up(name)
    _place(made, _cache() / f"{name}.pdf")
    made.unlink()
    _trim(keep=f"{name}.pdf")
    return READY, ""


def _is_plain_file(path):
    """False for links, which could lead APMS to a file the converter itself may not read."""
    try:
        found = path.lstat()
    except FileNotFoundError:
        return False
    link = getattr(found, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return stat.S_ISREG(found.st_mode) and not link


def _is_pdf(path):
    with open(path, "rb") as f:
        return f.read(5) == b"%PDF-"


def _give_up(name):
    _cache().mkdir(parents=True, exist_ok=True)
    (_cache() / f"{name}.failed").touch()
    return FAILED, UNREADABLE


def _trim(keep):
    """Keep the stored previews under their limit, dropping the least recently opened."""
    held = sorted(((path.stat(), path) for path in _cache().glob("*.pdf")), key=lambda pair: pair[0].st_mtime)
    total = sum(found.st_size for found, _ in held)
    for found, path in held:
        if total <= CACHE_BYTES:
            return
        if path.name == keep:
            continue
        with contextlib.suppress(PermissionError):  # Windows keeps a file someone is reading; the next trim gets it
            path.unlink()
            total -= found.st_size
