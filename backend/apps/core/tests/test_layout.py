import pytest
from django.urls import reverse

from apps.core import roles
from apps.core.navigation import menu_for
from apps.core.status import badge_colour


def test_healthz_reports_database_ok(client, db):
    response = client.get(reverse("healthz"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.parametrize(
    ("label", "colour"),
    [("Approved", "green"), ("pending", "yellow"), ("Unresolved", "red"), ("AB", "purple"), ("Unknown", "secondary")],
)
def test_status_badge_colours(label, colour):
    assert badge_colour(label) == colour


def test_status_badge_tag_renders_coloured_label():
    from django.template import Context, Template

    html = Template('{% load apms %}{% status_badge "Approved" %}').render(Context())
    assert html == '<span class="badge bg-green-lt">Approved</span>'


def test_menu_marks_unbuilt_pages_unavailable(monkeypatch):
    from apps.core import navigation

    monkeypatch.setitem(
        navigation.NAV,
        roles.HEAD,
        [navigation._i("Dashboard", "x", "dashboard:home"), navigation._i("Later", "x", "nothing:here")],
    )
    dashboard, later = menu_for(roles.HEAD, "/")
    assert dashboard["href"] == "/" and dashboard["active"]
    assert not later["available"] and later["href"] == "/not-built/?page=Later"


def test_unavailable_page_shows_plain_message(client, make_user):
    client.force_login(make_user(roles=[roles.HEAD], must_change_password=False))
    response = client.get("/not-built/?page=Rankings")
    assert response.status_code == 200
    html = response.content.decode()
    assert "This page is not available yet" in html
    assert "Step" not in html and "prototype" not in html.lower()


def test_every_role_has_a_dashboard_entry():
    for role in roles.ALL_ROLES:
        assert menu_for(role, "/")[0]["href"] == "/"


def test_django_admin_is_read_only(client, make_user):
    """Changes go through the APMS pages and their audit log; the Django admin only shows records."""
    admin = make_user("EMP0001", roles=[roles.ADMIN], is_staff=True, is_superuser=True)
    student = make_user("22CS041", roles=[roles.STUDENT])
    client.force_login(admin)
    url = f"/django-admin/accounts/user/{student.pk}/change/"
    page = client.get(url)
    assert page.status_code == 200 and 'name="_save"' not in page.content.decode()
    assert client.post(url, {"login_id": "HACKED", "full_name": "x"}).status_code == 403
    assert client.get("/django-admin/accounts/user/add/").status_code == 403
    assert client.post(f"/django-admin/accounts/user/{student.pk}/delete/", {"post": "yes"}).status_code == 403
    student.refresh_from_db()
    assert student.login_id == "22CS041"


def test_role_switch_is_in_the_user_menu_on_phones(client, make_user):
    client.force_login(make_user(roles=[roles.MENTOR, roles.REVIEWER]))
    html = client.get("/").content.decode()
    assert 'class="d-md-none"' in html and 'name="role" value="REVIEWER"' in html


def test_menu_keeps_the_section_current_on_its_inner_pages():
    """An evaluation form keeps Evaluations current; the Dashboard (/) only matches itself."""
    menu = menu_for(roles.REVIEWER, "/evaluations/1/43/reviewer/")
    assert [(m["label"], m["current"]) for m in menu if m["active"]] == [("Evaluations", "true")]
    assert not any(m["active"] for m in menu_for(roles.REVIEWER, "/not-a-menu-page/"))
    assert [(m["label"], m["current"]) for m in menu_for(roles.REVIEWER, "/") if m["active"]] == [("Dashboard", "page")]


def test_sidebar_is_a_named_navigation_landmark_with_the_current_page(client, make_user):
    client.force_login(make_user(roles=[roles.REVIEWER], must_change_password=False))
    html = client.get("/evaluations/").content.decode()
    # one landmark, the brand included
    assert '<nav class="navbar navbar-vertical navbar-expand-lg" aria-label="Main"' in html
    assert "<aside" not in html and html.count("<nav") == 1
    assert html.count('aria-current="page"') == 1
    assert 'href="/evaluations/" aria-current="page"' in html


def test_sidebar_logo_uses_the_small_variant(client, make_user):
    """The 40px sidebar logo loads an 80px WebP (PNG fallback), not the 225px original."""
    client.force_login(make_user(roles=[roles.REVIEWER], must_change_password=False))
    html = client.get("/evaluations/").content.decode()
    assert '<source type="image/webp" srcset="/static/img/qis-logo-80.webp">' in html
    assert 'src="/static/img/qis-logo-80.png"' in html and 'width="40" height="40" class="brand-logo"' in html
    assert "img/qis-logo.png" not in html
