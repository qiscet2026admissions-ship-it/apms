"""Restore a full backup over the live data (BR-309): files are swapped, the database is replaced in one transaction."""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import tarfile
import time
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.db import connection, connections
from django.db.migrations.loader import MigrationLoader

from apps.accounts.models import User
from apps.audit.services import record

from . import backup, lockdown

# A server stopped halfway leaves the marker behind; after this long it no longer keeps people out.
STALE_AFTER = 30 * 60

# Runs in the same transaction as the dump, so a failure in either leaves the old tables in place.
_DROP_TABLES = """SET client_min_messages = warning;
SET lock_timeout = '20s';
DO $$ DECLARE t record; BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('DROP TABLE IF EXISTS public.%I CASCADE', t.tablename);
  END LOOP;
END $$;
"""


LOCKED = "Backups cannot be restored while APMS is locked."


class RestoreError(Exception):
    """The restore did not happen; the message is shown to the Admin."""


def _marker():
    return backup.backup_root() / "restore-in-progress"


def in_progress():
    try:
        return time.time() - _marker().stat().st_mtime < STALE_AFTER
    except FileNotFoundError:
        return False


@contextmanager
def _portal_closed():
    marker = _marker()
    if marker.exists() and not in_progress():
        marker.unlink(missing_ok=True)
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        raise RestoreError("Another restore is already running.") from None
    try:
        yield
    finally:
        marker.unlink(missing_ok=True)


def read_manifest(archive):
    try:
        with tarfile.open(archive) as tar:
            return json.load(tar.extractfile("manifest.json"))
    except (OSError, EOFError, KeyError, ValueError, tarfile.TarError) as exc:
        raise RestoreError(f"{archive.name} is damaged or is not a portal backup.") from exc


def _applied_migrations(dump):
    """(app, name) pairs recorded in a database dump."""
    if dump.suffix == ".sqlite3":
        db = sqlite3.connect(dump)
        try:
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise RestoreError("The database in this backup is damaged.")
            return set(db.execute("SELECT app, name FROM django_migrations"))
        except sqlite3.DatabaseError as exc:
            raise RestoreError("The database in this backup is damaged.") from exc
        finally:
            db.close()
    applied, reading, complete = set(), False, False
    with dump.open(encoding="utf-8") as lines:
        for line in lines:
            if line.startswith("COPY public.django_migrations "):
                reading = True
            elif reading and line.startswith("\\."):
                reading = False
            elif reading:
                applied.add(tuple(line.split("\t")[1:3]))
            elif line.startswith("-- PostgreSQL database dump complete"):
                complete = True
    if not complete or not applied:
        raise RestoreError("The database in this backup is incomplete.")
    return applied


def _unpack(archive, folder):
    """Extract and check a whole backup; return the path of its database dump."""
    manifest = read_manifest(archive)
    if manifest["database_engine"] != settings.DATABASES["default"]["ENGINE"]:
        raise RestoreError("This backup is from a different kind of database.")
    try:
        with tarfile.open(archive) as tar:
            tar.extractall(folder, filter="data")
    except (OSError, EOFError, tarfile.TarError) as exc:
        raise RestoreError(f"{archive.name} could not be unpacked: {exc}") from exc
    dump = folder / manifest["database"]
    if not dump.is_file():
        raise RestoreError("This backup has no database in it.")
    loader = MigrationLoader(connection)
    if _applied_migrations(dump) - set(loader.disk_migrations) - set(loader.applied_migrations):
        raise RestoreError("This backup is from a newer version of the portal. Update the portal first.")
    (folder / "files").mkdir(exist_ok=True)  # a backup made before the first upload has none
    return dump


def _load_database(dump):
    """Replace every table with the dump's, or raise and change nothing."""
    connections.close_all()
    db = settings.DATABASES["default"]
    if dump.suffix == ".sqlite3":
        source, live = sqlite3.connect(dump), sqlite3.connect(str(db["NAME"]))
        try:
            source.backup(live)
        finally:
            live.close()
            source.close()
        return
    drop = dump.with_name("drop-tables.sql")
    drop.write_text(_DROP_TABLES)
    args, env = backup.postgres_login()
    cmd = [backup.postgres_tool("psql"), "-X", "-q", "-w", "-v", "ON_ERROR_STOP=1", "--single-transaction"]
    cmd += [*args, "-d", str(db["NAME"]), "-f", str(drop), "-f", str(dump)]
    done = subprocess.run(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
    if done.returncode:
        raise RestoreError(f"The database was not replaced: {done.stderr.strip()[-500:]}")


def _finish(name, login_id, safety):
    """Bring an older backup up to this version, sign everyone out and log the restore."""
    call_command("migrate", interactive=False, verbosity=0)
    ContentType.objects.clear_cache()
    Session.objects.all().delete()
    user = User.objects.filter(login_id=login_id).first()  # the backup may be older than this account
    new = {"file": name, "by": login_id, "backup_before": safety.name}
    record(user, "backup.restore", ("backup", None), new=new)


def restore_backup(name, login_id):
    """Put the database and uploaded files back to backup `name`. Returns the backup made just before."""
    archive = backup.backup_root() / name
    files = Path(settings.PROTECTED_FILE_ROOT)
    with _portal_closed():
        if lockdown.is_locked():  # checked once the restore has started: a lock checks for a restore after it is set
            raise RestoreError(LOCKED)
        # Beside the live files, so that swapping the folders is a rename and not a copy.
        work = files.parent / f"restore-{os.getpid()}-{time.time_ns()}"
        new, old = work / "new", work / "old"
        new.mkdir(parents=True)
        keep_work = False
        try:
            dump = _unpack(archive, new)
            try:
                safety = backup.create_backup(created_by=f"{login_id}, before a restore")
            except Exception as exc:
                raise RestoreError(f"The current data could not be backed up first: {exc}") from exc
            old.mkdir()
            safety_dump = old / read_manifest(safety)["database"]
            with tarfile.open(safety) as tar:
                tar.extract(safety_dump.name, old, filter="data")
            database_replaced = False
            try:
                if files.exists():
                    files.rename(old / "files")
                (new / "files").rename(files)
                _load_database(dump)
                database_replaced = True
                _finish(name, login_id, safety)
            except Exception as exc:
                try:
                    if (old / "files").exists():
                        if files.exists():
                            files.rename(work / "rejected")
                        (old / "files").rename(files)
                    if database_replaced:
                        _load_database(safety_dump)
                except Exception as undo:
                    keep_work = True
                    raise RestoreError(
                        f"The restore failed ({exc}) and could not be undone ({undo}). "
                        f"The data from before it is in {safety.name} and {work}."
                    ) from exc
                raise RestoreError(f"{exc} The current data was kept.") from exc
        finally:
            if not keep_work:
                shutil.rmtree(work, ignore_errors=True)
    return safety


def valid_name(name):
    return re.fullmatch(r"apms-backup-\d{8}-\d{6}\.tar\.gz", name) and (backup.backup_root() / name).is_file()
