"""The live server turns the similarity check on by having an OpenRouter key; development and tests never do."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[3]


def enabled(module, tmp_path, *, key=True, flag=None):
    key_file = tmp_path / "openrouter.key"
    if key:
        key_file.write_text("test-key-not-real", encoding="ascii")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("APMS_SIMILARITY", "DJANGO_", "DATABASE_URL", "APMS_STATIC"))
    }
    env.update(
        DJANGO_SECRET_KEY="settings-test-only",
        DATABASE_URL="sqlite:///:memory:",
        APMS_SIMILARITY_API_KEY_FILE=str(key_file),
    )
    if flag is not None:
        env["APMS_SIMILARITY_ENABLED"] = flag
    code = f"import {module} as s; print(s.APMS_SIMILARITY_ENABLED)"
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-2000:]
    return out.stdout.strip() == "True"


def test_the_live_server_checks_once_it_has_a_key(tmp_path):
    assert enabled("config.settings.prod", tmp_path) is True
    assert enabled("config.settings.prod", tmp_path, flag="false") is False


def test_without_a_key_the_live_server_does_not_check(tmp_path):
    assert enabled("config.settings.prod", tmp_path, key=False) is False


@pytest.mark.parametrize("module", ["config.settings.dev", "config.settings.test"])
def test_development_and_tests_stay_off_even_with_a_key(tmp_path, module):
    assert enabled(module, tmp_path) is False


def test_reading_goes_on_after_the_free_day_with_a_paid_chat_model_and_a_paid_embedder():
    from django.conf import settings

    from apps.projects import similarity_client as client

    chain = client.parse_chain(settings.APMS_SIMILARITY_MODELS)
    assert client.is_free(chain[0].model)  # free models first: they cost nothing
    assert not client.is_free(chain[-1].model)  # then a paid model once the day's free requests are used up
    assert not client.is_free(settings.APMS_SIMILARITY_EMBEDDER)  # vectors have no fallback, so never a free one
