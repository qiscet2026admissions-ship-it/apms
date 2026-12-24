"""Manual full backup: database dump + protected files + manifest in one archive (BR-307, Architecture §52)."""

import datetime
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
from pathlib import Path

from django.apps import apps
from django.conf import settings


def backup_root():
    return Path(os.environ.get("APMS_BACKUP_ROOT", Path(settings.BASE_DIR) / "var" / "backups"))


def postgres_tool(name):
    """Path of pg_dump or psql: from PATH, else the newest install in Program Files (Windows leaves it off PATH)."""
    found = shutil.which(name)
    if found:
        return found
    installs = Path(os.environ.get("ProgramFiles", r"C:\Program Files")).glob(f"PostgreSQL/*/bin/{name}.exe")
    newest = max(installs, key=lambda p: [int(n) for n in re.findall(r"\d+", p.parts[-3])], default=None)
    if newest is None:
        raise RuntimeError(f"{name} was not found. Install the PostgreSQL client tools on the server.")
    return str(newest)


def postgres_login():
    """Connection arguments and environment for the PostgreSQL command-line tools."""
    db = settings.DATABASES["default"]
    args = ["-h", str(db.get("HOST") or "localhost"), "-p", str(db.get("PORT") or 5432), "-U", str(db["USER"])]
    return args, {**os.environ, "PGPASSWORD": str(db.get("PASSWORD") or "")}


def _dump_database(target_dir):
    db = settings.DATABASES["default"]
    engine = db["ENGINE"]
    if engine.endswith("postgresql"):
        out = target_dir / "database.sql"
        args, env = postgres_login()
        cmd = [postgres_tool("pg_dump"), "--no-owner", "--format=plain", *args, "-f", str(out), str(db["NAME"])]
        subprocess.run(cmd, check=True, env=env)
        return out.name
    if engine.endswith("sqlite3"):
        out = target_dir / "database.sqlite3"
        # A separate connection to the file: a consistent copy that never waits on Django's own transaction.
        source = sqlite3.connect(str(db["NAME"]))
        dest = sqlite3.connect(out)
        with dest:
            source.backup(dest)
        dest.close()
        source.close()
        return out.name
    raise RuntimeError(f"Backup does not support {engine}.")


def current_counts():
    names = [
        "accounts.User",
        "academics.Student",
        "academics.Faculty",
        "years.AcademicYear",
        "batches.Batch",
        "projects.Project",
        "evaluations.Evaluation",
        "files.FileRecord",
        "audit.AuditLog",
    ]
    return {n: apps.get_model(n).objects.count() for n in names}


def create_backup(created_by="command line"):
    """Write <backup root>/apms-backup-YYYYmmdd-HHMMSS.tar.gz and return its path."""
    root = backup_root()
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    archive = root / f"apms-backup-{stamp}.tar.gz"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        dump = _dump_database(tmp)
        files_root = Path(settings.PROTECTED_FILE_ROOT)
        manifest = {
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "created_by": created_by,
            "database": dump,
            "database_engine": settings.DATABASES["default"]["ENGINE"],
            "files_included": files_root.exists(),
            "counts": current_counts(),
        }
        (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2))
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(tmp / "manifest.json", arcname="manifest.json")
            tar.add(tmp / dump, arcname=dump)
            if files_root.exists():
                tar.add(files_root, arcname="files")
    return archive


def list_backups():
    root = backup_root()
    return sorted(root.glob("apms-backup-*.tar.gz"), reverse=True) if root.exists() else []
