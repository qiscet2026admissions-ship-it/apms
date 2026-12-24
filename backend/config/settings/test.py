"""Test settings — used by pytest (see pytest.ini)."""

import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from .base import *  # noqa: E402,F403

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # fast tests only
PROTECTED_FILE_ROOT = BASE_DIR / "var" / "test-files"  # noqa: F405
APMS_PREVIEW_EXCHANGE = ""
APMS_PREVIEW_CACHE = BASE_DIR / "var" / "test-previews"  # noqa: F405

# Test-only models (e.g. a concrete FileVersion) live in tests/support.
INSTALLED_APPS = [*INSTALLED_APPS, "tests.support"]  # noqa: F405

APMS_LLM_API_KEY = "test-key"  # the model is always replaced in tests; see conftest

# The similarity check never reaches OpenRouter in tests: no key, no background thread, and a fake client in each test.
APMS_SIMILARITY_ENABLED = False
APMS_SIMILARITY_API_KEY = ""
APMS_SIMILARITY_WORKER = False
APMS_SIMILARITY_PACE = 0.0
