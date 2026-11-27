"""Production static files carry content hashes, so a release reaches browsers at once."""

import pytest
from django.core.management import call_command
from django.templatetags.static import static

STORAGE = "apps.core.storage.FingerprintedStaticStorage"


@pytest.fixture
def fingerprinted(settings, tmp_path):
    source = tmp_path / "source"
    (source / "css").mkdir(parents=True)
    (source / "img").mkdir()
    (source / "vendor" / "icons" / "fonts").mkdir(parents=True)
    (source / "img" / "logo.png").write_bytes(b"\x89PNG demo")
    (source / "css" / "app.css").write_text(".logo { background: url('../img/logo.png'); }\n")
    (source / "vendor" / "icons" / "fonts" / "icons.woff2").write_bytes(b"wOF2 demo")
    (source / "vendor" / "icons" / "icons.css").write_text(
        '@font-face { src: url("./fonts/icons.woff2") format("woff2"), url("./fonts/icons.ttf") format("truetype"); }\n'
        "/*# sourceMappingURL=icons.css.map */\n"
    )
    settings.STATICFILES_DIRS = [source]
    settings.STATIC_ROOT = tmp_path / "collected"
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": STORAGE},
    }
    return source, tmp_path / "collected"


def test_names_carry_a_content_hash(fingerprinted):
    _, collected = fingerprinted
    call_command("collectstatic", interactive=False, verbosity=0)
    url = static("css/app.css")
    assert url.startswith("/static/css/app.") and url.endswith(".css") and url != "/static/css/app.css"
    hashed = collected / url.removeprefix("/static/")
    assert "logo." in hashed.read_text() and "logo.png" not in hashed.read_text()  # images inside CSS too


def test_a_change_gives_a_new_name(fingerprinted):
    source, _ = fingerprinted
    call_command("collectstatic", interactive=False, verbosity=0)
    before = static("css/app.css")
    (source / "css" / "app.css").write_text(".logo { color: red; }\n")
    call_command("collectstatic", interactive=False, verbosity=0, clear=True)
    from django.contrib.staticfiles.storage import staticfiles_storage
    from django.utils.functional import empty

    staticfiles_storage._wrapped = empty  # a restarted server reads the new manifest
    assert static("css/app.css") != before


def test_vendor_fallbacks_and_source_maps_that_are_not_shipped_are_left_alone(fingerprinted):
    _, collected = fingerprinted
    call_command("collectstatic", interactive=False, verbosity=0)
    css = (collected / static("vendor/icons/icons.css").removeprefix("/static/")).read_text()
    assert "icons.woff2" not in css and "fonts/icons." in css  # shipped font hashed
    assert 'url("./fonts/icons.ttf")' in css  # missing vendor fallback kept as written
    assert "sourceMappingURL=icons.css.map" in css


def test_a_missing_file_in_our_own_css_still_fails(fingerprinted):
    source, _ = fingerprinted
    (source / "css" / "app.css").write_text(".x { background: url('../img/missing.png'); }\n")
    with pytest.raises(Exception, match="missing.png"):
        call_command("collectstatic", interactive=False, verbosity=0)
