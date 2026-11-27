"""Test settings — used by pytest (see pytest.ini)."""

import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from .base import *  # noqa: E402,F403

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # fast tests only
PROTECTED_FILE_ROOT = BASE_DIR / "var" / "test-files"  # noqa: F405

# Test-only models (e.g. a concrete FileVersion) live in tests/support.
INSTALLED_APPS = [*INSTALLED_APPS, "tests.support"]  # noqa: F405

APMS_LLM_API_KEY = "test-key"  # the model is always replaced in tests; see conftest
