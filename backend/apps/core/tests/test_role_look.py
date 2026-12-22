"""Each role has its own accent colour and icon, so the current role is clear on every page."""

import pytest
from django.contrib.staticfiles import finders

from apps.core import roles


@pytest.mark.parametrize(
    "role, theme, icon",
    [
        (roles.ADMIN, "admin", "shield-lock"),
        (roles.HEAD, "head", "briefcase"),
        (roles.HOD, "hod", "building-arch"),
        (roles.MENTOR, "mentor", "school"),
        (roles.REVIEWER, "reviewer", "clipboard-check"),
        (roles.STUDENT, "student", "backpack"),
    ],
)
def test_every_page_carries_the_roles_look(client, make_user, role, theme, icon):
    user = make_user(roles=[role])
    client.force_login(user)
    html = client.get("/announcements/").content.decode()
    assert f'<body class="role-{theme}">' in html
    chip = html.split('class="role-chip', 1)[1].split("</span>", 2)
    assert f"ti-{icon}" in chip[0] and roles.LABELS[role] in "".join(chip)


def test_admin_lists_keep_a_light_header():
    """Admin works down long registers. The header is light ink on a pale band, not white on slate."""
    css = open(finders.find("css/app.css"), encoding="utf-8").read()
    assert "body.role-admin .card-table thead th" in css
    assert "background: #f8fafc !important" in css


def test_each_role_has_its_own_accent():
    css = open(finders.find("css/app.css")).read()
    for theme in ("admin", "head", "hod", "mentor", "reviewer", "student"):
        assert f".role-{theme} {{ --role:" in css, theme
    active = (
        ".navbar-vertical .nav-item.active > .nav-link, .navbar-vertical .nav-link.active "
        "{ background: color-mix(in oklab, var(--role"
    )
    assert active in css  # the active item carries the role colour


def test_people_with_two_roles_get_a_coloured_switcher_instead_of_a_chip(client, make_user):
    user = make_user(roles=[roles.MENTOR, roles.REVIEWER])
    client.force_login(user)
    html = client.get("/announcements/").content.decode()
    assert 'class="form-select form-select-sm role-select"' in html and 'class="role-chip' not in html


def test_one_arrow_key_safe_script_for_every_page_and_no_bare_select_submits():
    from pathlib import Path

    templates = Path(__file__).resolve().parents[3] / "templates"
    base = (templates / "base.html").read_text()
    assert "js/auto-submit.js" in base
    for path in templates.rglob("*.html"):
        text = path.read_text()
        assert not __import__("re").search(r'<select\b[^>]*onchange="this\.form\.submit\(\)"', text), path
        if path.name != "base.html":
            assert "js/auto-submit.js" not in text, path  # loaded once, by the layout


def test_people_are_listed_least_loaded_first():
    from types import SimpleNamespace as N

    from apps.core.templatetags.apms import by_department

    d = N(code="CSE")
    busy, free = N(department=d, load=3, user=N(full_name="Dr. A")), N(department=d, load=0, user=N(full_name="Dr. Z"))
    assert by_department([busy, free], "CSE") == [("CSE", [free, busy])]
