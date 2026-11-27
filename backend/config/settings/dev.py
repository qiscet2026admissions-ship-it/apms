"""Local development settings."""

import os
from pathlib import Path
from urllib.parse import quote

os.environ.setdefault("DJANGO_DEBUG", "true")
# The project-local PostgreSQL (scripts/devdb.sh) once it exists; SQLite otherwise.
_PG = Path(__file__).resolve().parents[2] / "var" / "pg"
if (_PG / "data" / "PG_VERSION").exists():
    os.environ.setdefault("DATABASE_URL", f"postgres://apms@{quote(str(_PG), safe='')}:5433/apms")
else:
    os.environ.setdefault("DATABASE_URL", "sqlite:///var/dev.sqlite3")

# The assistant's key, kept outside the code (apm/key.txt) during development.
_KEY = Path(__file__).resolve().parents[3] / "key.txt"
if _KEY.exists():
    os.environ.setdefault("APMS_LLM_API_KEY_FILE", str(_KEY))

from .base import *  # noqa: E402,F403

# runserver starts a thread per request; kept-open connections would pile up past the
# small local PostgreSQL limit (scripts/devdb.sh), so close each one after its request.
DATABASES["default"]["CONN_MAX_AGE"] = 0  # noqa: F405
