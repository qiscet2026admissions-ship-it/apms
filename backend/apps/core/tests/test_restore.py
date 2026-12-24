import io
import json
import sqlite3
import tarfile

import pytest
from django.conf import settings
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.core import backup, restore, roles

NAME = "apms-backup-20260101-090000.tar.gz"


def write_archive(path, dump, files):
    engine = settings.DATABASES["default"]["ENGINE"]
    manifest = {"created_at": "2026-01-01T09:00:00", "database": "database.sqlite3", "database_engine": engine}
    entries = {"manifest.json": json.dumps({**manifest, "counts": {}}).encode(), "database.sqlite3": dump}
    with tarfile.open(path, "w:gz") as tar:
        for name, data in {**entries, **{f"files/{n}": d for n, d in files.items()}}.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def dump_bytes(folder, migration=("core", "0001_initial")):
    path = folder / "made.sqlite3"
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.execute("create table django_migrations (id integer, app text, name text)")
    db.execute("insert into django_migrations values (1, ?, ?)", migration)
    db.commit()
    db.close()
    return path.read_bytes()


@pytest.fixture
def site(tmp_path, monkeypatch, file_root):
    """A backup holding old.txt over live files holding live.txt; loading the database is only recorded."""
    root = tmp_path / "backups"
    root.mkdir()
    monkeypatch.setenv("APMS_BACKUP_ROOT", str(root))
    from apps.accounts.models import User

    migration = ("accounts", "0001_initial")
    assert User._meta.app_label == migration[0]
    write_archive(root / NAME, dump_bytes(tmp_path, migration), {"old.txt": b"old"})
    file_root.mkdir()
    (file_root / "live.txt").write_text("live")

    def dump_live(target):
        (target / "database.sqlite3").write_bytes(b"live database")
        return "database.sqlite3"

    loaded = []
    monkeypatch.setattr(backup, "_dump_database", dump_live)
    monkeypatch.setattr(restore, "_load_database", lambda dump: loaded.append(dump.read_bytes()))
    return loaded


def names(folder):
    return sorted(p.name for p in folder.iterdir())


def post(client, name=NAME, password="pass-12345", typed=NAME):
    return client.post(reverse("core:restore", args=[name]), {"name": typed, "password": password})


def test_restore_swaps_the_files_backs_up_first_signs_out_and_is_logged(client, site, file_root, make_user):
    admin = make_user(roles=[roles.ADMIN])
    client.force_login(admin)
    response = post(client)
    assert response.status_code == 200 and "Backup restored" in response.content.decode()
    assert names(file_root) == ["old.txt"] and len(site) == 1
    (safety,) = [p for p in backup.list_backups() if p.name != NAME]
    assert "files/live.txt" in tarfile.open(safety).getnames()
    entry = AuditLog.objects.get(action_code="backup.restore")
    assert entry.user == admin and entry.new_value["file"] == NAME
    assert client.get(reverse("core:backups")).status_code == 302
    assert names(file_root.parent) == ["backups", "files", "made.sqlite3"] and not restore.in_progress()


@pytest.mark.parametrize("wrong", [{"password": "no"}, {"typed": "apms-backup"}])
def test_wrong_password_or_name_changes_nothing(client, site, file_root, make_user, wrong):
    client.force_login(make_user(roles=[roles.ADMIN]))
    assert post(client, **wrong).status_code == 200
    assert names(file_root) == ["live.txt"] and not site and len(backup.list_backups()) == 1


def test_only_admin_may_restore(client, site, make_user):
    client.force_login(make_user(roles=[roles.HEAD]))
    assert post(client).status_code == 403 and not site
    client.force_login(make_user(roles=[roles.ADMIN]))
    assert client.get(reverse("core:restore", args=["apms-backup-20250101-000000.tar.gz"])).status_code == 404


def test_a_failed_first_backup_stops_the_restore(site, file_root, monkeypatch, db):
    def broken(target):
        raise OSError("disk full")

    monkeypatch.setattr(backup, "_dump_database", broken)
    with pytest.raises(restore.RestoreError, match="disk full"):
        restore.restore_backup(NAME, "A")
    assert names(file_root) == ["live.txt"] and not site and not restore.in_progress()


def test_a_failed_database_load_puts_the_files_back(site, file_root, monkeypatch, db):
    def broken(dump):
        raise restore.RestoreError("refused.")

    monkeypatch.setattr(restore, "_load_database", broken)
    with pytest.raises(restore.RestoreError, match="current data was kept"):
        restore.restore_backup(NAME, "A")
    assert names(file_root) == ["live.txt"]


def test_a_failure_after_the_load_puts_the_database_back_too(site, file_root, monkeypatch, db):
    def broken(*args, **kwargs):
        raise RuntimeError("bad migration.")

    monkeypatch.setattr(restore, "call_command", broken)
    with pytest.raises(restore.RestoreError, match="current data was kept"):
        restore.restore_backup(NAME, "A")
    assert names(file_root) == ["live.txt"] and site[-1] == b"live database"


@pytest.mark.parametrize(
    ("damage", "message"),
    [("newer", "newer version"), ("not a database", "damaged"), ("cut short", "damaged|unpacked")],
)
def test_a_bad_backup_is_refused_before_anything_changes(site, file_root, tmp_path, db, damage, message):
    path = backup.backup_root() / NAME
    if damage == "newer":
        write_archive(path, dump_bytes(tmp_path, ("core", "9999_future")), {})
    elif damage == "not a database":
        write_archive(path, b"nonsense" * 200, {})
    else:
        path.write_bytes(path.read_bytes()[:-60])
    with pytest.raises(restore.RestoreError, match=message):
        restore.restore_backup(NAME, "A")
    assert names(file_root) == ["live.txt"] and not site and len(backup.list_backups()) == 1


def test_everyone_waits_while_a_restore_runs(client, site, db):
    restore._marker().touch()
    response = client.get("/login/")
    assert response.status_code == 503 and "Back shortly" in response.content.decode()
    assert client.get("/healthz/").status_code == 200
    with pytest.raises(restore.RestoreError, match="already running"):
        restore.restore_backup(NAME, "A")
    assert restore.in_progress()


def test_a_marker_left_by_a_stopped_server_expires(client, site, db):
    import os

    restore._marker().touch()
    os.utime(restore._marker(), (0, 0))
    assert client.get("/login/").status_code == 200


def test_postgresql_dump_must_be_complete(tmp_path):
    dump = tmp_path / "database.sql"
    text = "COPY public.django_migrations (id, app, name, applied) FROM stdin;\n1\tcore\t0001_initial\t2026\n\\.\n"
    dump.write_text(text)
    with pytest.raises(restore.RestoreError, match="incomplete"):
        restore._applied_migrations(dump)
    dump.write_text(text + "-- PostgreSQL database dump complete\n")
    assert restore._applied_migrations(dump) == {("core", "0001_initial")}
