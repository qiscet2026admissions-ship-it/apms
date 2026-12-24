import tarfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse

from apps.core import backup, roles
from apps.files import services as files


@pytest.fixture
def backup_dir(tmp_path, monkeypatch):
    """Backups into a temp folder; the test database is in memory, so the dump step writes a stand-in file."""
    monkeypatch.setenv("APMS_BACKUP_ROOT", str(tmp_path / "backups"))

    def fake_dump(target_dir):
        (target_dir / "database.sqlite3").write_bytes(b"SQLite format 3")
        return "database.sqlite3"

    monkeypatch.setattr(backup, "_dump_database", fake_dump)
    return tmp_path / "backups"


def test_sqlite_dump_copies_a_database_file(tmp_path, monkeypatch):
    import sqlite3

    from django.conf import settings

    source = tmp_path / "live.sqlite3"
    with sqlite3.connect(source) as c:
        c.execute("create table t (x int)")
        c.execute("insert into t values (42)")
    monkeypatch.setitem(settings.DATABASES["default"], "ENGINE", "django.db.backends.sqlite3")
    monkeypatch.setitem(settings.DATABASES["default"], "NAME", str(source))
    name = backup._dump_database(tmp_path)
    with sqlite3.connect(tmp_path / name) as c:
        assert c.execute("select x from t").fetchone() == (42,)


@pytest.mark.django_db
def test_postgresql_dump_uses_pg_dump(tmp_path):
    from django.db import connection

    if connection.vendor != "postgresql":
        pytest.skip("runs when the tests use PostgreSQL")
    name = backup._dump_database(tmp_path)
    assert name == "database.sql"
    assert "CREATE TABLE public.accounts_user" in (tmp_path / name).read_text()


def test_pg_dump_is_found_in_the_windows_install_folder(tmp_path, monkeypatch):
    """The PostgreSQL installer for Windows leaves its bin folder off PATH."""
    for version in ("9.6", "16", "17"):
        folder = tmp_path / "PostgreSQL" / version / "bin"
        folder.mkdir(parents=True)
        (folder / "pg_dump.exe").touch()
    monkeypatch.setattr(backup.shutil, "which", lambda name: None)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert backup.postgres_tool("pg_dump") == str(tmp_path / "PostgreSQL" / "17" / "bin" / "pg_dump.exe")


def test_missing_pg_dump_is_named_in_the_error(tmp_path, monkeypatch):
    monkeypatch.setattr(backup.shutil, "which", lambda name: None)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    with pytest.raises(RuntimeError, match="pg_dump"):
        backup.postgres_tool("pg_dump")


def test_backup_holds_database_files_and_manifest(backup_dir, file_root, make_user):
    user = make_user()
    files.store(SimpleUploadedFile("a.pdf", b"x"), user, "review-files")
    call_command("apms_backup")
    (archive,) = backup.list_backups()
    names = tarfile.open(archive).getnames()
    assert "manifest.json" in names and "database.sqlite3" in names
    assert any(n.startswith("files/review-files/") for n in names)


def test_only_admin_uses_backups_page(client, backup_dir, file_root, make_user):
    client.force_login(make_user(roles=[roles.HEAD]))
    assert client.get(reverse("core:backups")).status_code == 403
    client.force_login(make_user(roles=[roles.ADMIN]))
    client.post(reverse("core:backups"))
    (archive,) = backup.list_backups()
    resp = client.get(reverse("core:backups") + f"?download={archive.name}")
    assert resp.status_code == 200 and resp["Content-Disposition"].startswith("attachment")
    assert client.get(reverse("core:backups") + "?download=../../etc/passwd").status_code == 404
