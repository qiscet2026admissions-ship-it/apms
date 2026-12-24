"""Office previews: APMS's side of the exchange folder, then the converter itself with a stand-in for LibreOffice."""

import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest
from django.conf import settings as django_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.core import roles
from apps.files import conversion, previews, services

PDF = b"%PDF-1.7 converted"


@pytest.fixture
def exchange(settings, tmp_path):
    root = tmp_path / "exchange"
    for name in ("inbox", "work", "outbox"):
        (root / name).mkdir(parents=True)
    (root / "outbox" / "alive").touch()
    settings.APMS_PREVIEW_EXCHANGE = str(root)
    settings.APMS_PREVIEW_CACHE = tmp_path / "cache"
    return root


@pytest.fixture
def store(file_root, make_user):
    def _store(name="report.docx", data=b"PK word"):
        return services.store(SimpleUploadedFile(name, data), make_user(), "announcement-files")

    return _store


def _answer(exchange, ending="pdf", data=PDF):
    for source in (exchange / "inbox").iterdir():
        source.unlink()
        (exchange / "outbox" / f"{source.name}.{ending}").write_bytes(data)


def test_a_file_is_queued_once_converted_once_and_shared_by_equal_copies(exchange, store):
    record = store()
    assert previews.describe(record) == {"state": "preparing"}
    assert previews.describe(record) == {"state": "preparing"}
    assert previews.describe(store()) == {"state": "preparing"}  # the same bytes from another Batch
    (queued,) = (exchange / "inbox").iterdir()
    assert queued.read_bytes() == b"PK word" and queued.suffix == ".docx"
    _answer(exchange)
    assert previews.describe(record) == {"state": "ready", "kind": "pdf"}
    assert b"".join(previews.content_response(record).streaming_content) == PDF
    assert previews.describe(store()) == {"state": "ready", "kind": "pdf"}
    assert not list((exchange / "inbox").iterdir())
    assert previews.describe(store(data=b"PK changed")) == {"state": "preparing"}


def test_a_stored_preview_still_asks_for_permission(client, exchange, file_root, make_user):
    record = services.store(SimpleUploadedFile("report.docx", b"PK"), make_user(), "final-submissions")
    previews.describe(record)
    _answer(exchange)
    assert previews.describe(record)["state"] == "ready"
    client.force_login(make_user(roles=[roles.STUDENT]))
    assert client.get(reverse("files:preview_content", args=[record.pk])).status_code == 403


def test_a_damaged_file_is_remembered_and_a_slow_one_is_tried_again(exchange, store):
    damaged, slow = store(data=b"PK damaged"), store(data=b"PK slow")
    previews.describe(damaged)
    _answer(exchange, "error", b"failed")
    for _ in range(2):
        assert previews.describe(damaged) == {"state": "failed", "message": conversion.UNREADABLE}
    previews.describe(slow)
    _answer(exchange, "error", b"timeout")
    assert previews.describe(slow) == {"state": "failed", "message": conversion.TOO_SLOW}
    assert previews.describe(slow) == {"state": "preparing"}


def test_a_result_that_is_not_a_pdf_is_refused(exchange, store):
    record = store()
    previews.describe(record)
    _answer(exchange, data=b"<html>")
    assert previews.describe(record)["state"] == "failed"
    assert not list((exchange / "outbox").glob("*.pdf"))


def test_a_stopped_converter_offers_the_download(exchange, store, settings):
    record = store()
    previews.describe(record)
    os.utime(exchange / "outbox" / "alive", (time.time() - 60,) * 2)
    assert previews.describe(record) == {"state": "failed", "message": conversion.UNAVAILABLE}
    settings.APMS_PREVIEW_EXCHANGE = ""
    assert previews.describe(record) == {"state": "failed", "message": conversion.UNAVAILABLE}


def test_an_oversized_file_is_never_queued(exchange, store, monkeypatch):
    monkeypatch.setattr(conversion, "MAX_INPUT", 3)
    assert previews.describe(store()) == {"state": "failed", "message": conversion.TOO_LARGE}
    assert not list((exchange / "inbox").iterdir())


def test_the_least_recently_opened_preview_goes_first(exchange, store, settings, monkeypatch):
    monkeypatch.setattr(conversion, "CACHE_BYTES", 2 * len(PDF))
    records = [store(data=f"PK {n}".encode()) for n in range(3)]
    for age, record in ((300, records[0]), (200, records[1])):
        previews.describe(record)
        _answer(exchange)
        previews.describe(record)
        path = conversion.stored(record, ".docx")
        os.utime(path, (time.time() - age,) * 2)
    assert conversion.stored(records[0], ".docx")  # opened again, so the second is now the oldest
    previews.describe(records[2])
    _answer(exchange)
    assert previews.describe(records[2])["state"] == "ready"
    assert [bool(conversion.stored(record, ".docx")) for record in records] == [True, False, True]


# ------------------------------------------------------------- the converter

FAKE = """
import sys, time
from pathlib import Path
out, source = Path(sys.argv[sys.argv.index("--outdir") + 1]), Path(sys.argv[-1])
words = source.read_bytes()
if words == b"PK slow":
    time.sleep(60)
if words == b"PK good":
    (out / (source.stem + ".pdf")).write_bytes(b"%PDF-1.7 made")
"""


@pytest.fixture
def converter(exchange, tmp_path):
    path = Path(django_settings.BASE_DIR) / "deploy" / "preview" / "converter.py"
    spec = importlib.util.spec_from_file_location("apms_converter", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    script = tmp_path / "fake.py"
    script.write_text(FAKE)
    launcher = tmp_path / ("fake.cmd" if os.name == "nt" else "fake.sh")
    launcher.write_text(
        f'@"{sys.executable}" "{script}" %*\n'
        if os.name == "nt"
        else f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n'
    )
    launcher.chmod(0o755)
    return module.Converter(exchange, str(launcher), seconds=20)


def test_the_converter_answers_and_leaves_nothing_behind(exchange, converter, store):
    good, bad = store(data=b"PK good"), store(data=b"PK bad")
    previews.describe(good)
    previews.describe(bad)
    converter.start()
    assert converter.run_once() and converter.run_once() and not converter.run_once()
    assert previews.describe(good)["state"] == "ready"
    assert previews.describe(bad)["message"] == conversion.UNREADABLE
    assert not list((exchange / "work").iterdir()) and not list((exchange / "inbox").iterdir())


@pytest.mark.skipif(os.name != "nt", reason="stops the process family with Windows' taskkill")
def test_a_slow_conversion_is_stopped(exchange, converter, store):
    converter.seconds = 1
    slow = store(data=b"PK slow")
    previews.describe(slow)
    began = time.monotonic()
    converter.run_once()
    assert time.monotonic() - began < 15
    assert previews.describe(slow)["message"] == conversion.TOO_SLOW


def test_work_left_by_a_crash_is_cleared_at_start(exchange, converter):
    (exchange / "work" / "room").mkdir()
    (exchange / "work" / "half.docx").touch()
    converter.start()
    assert not list((exchange / "work").iterdir())
