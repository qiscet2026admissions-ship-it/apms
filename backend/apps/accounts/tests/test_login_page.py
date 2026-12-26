"""The sign-in page carries only what signing in needs."""

from django.contrib.auth import get_user
from django.test import Client
from django.urls import reverse

from apps.core import roles

PASSWORD = "pass-12345"


def test_sign_in_page_is_two_fields_and_one_button(client, db):
    html = client.get(reverse("accounts:login")).content.decode()
    assert "Sign in to your account" not in html  # the button already says it
    assert 'class="form-label required"' not in html  # both fields are plainly needed
    assert '<button type="submit" class="btn btn-primary w-100">Sign in</button>' in html
    assert 'placeholder="Roll Number or Employee ID"' in html
    assert "Forgot password? Ask Admin." in html


def test_other_forms_still_mark_required_fields(client, db, head):
    client.force_login(head)
    html = client.get(reverse("accounts:password_change")).content.decode()
    assert 'class="form-label required"' in html


def _autofocus(html):
    return [
        name
        for name in ("username", "password")
        if f'name="{name}"' in html and "autofocus" in html.split(f'name="{name}"')[1].split(">")[0]
    ]


def test_after_a_wrong_password_the_cursor_is_in_password(client, db):
    html = client.post(reverse("accounts:login"), {"username": "EMP2006", "password": "wrong"}).content.decode()
    assert _autofocus(html) == ["password"]
    assert 'value="EMP2006"' in html  # the Login ID stays filled in


def test_with_no_login_id_the_cursor_stays_in_login_id(client, db):
    assert _autofocus(client.get(reverse("accounts:login")).content.decode()) == ["username"]
    html = client.post(reverse("accounts:login"), {"username": "", "password": "x"}).content.decode()
    assert _autofocus(html) == ["username"]


def test_an_older_page_is_accepted_with_the_key_the_browser_holds_now(make_user):
    """Each sign-in changes the browser's form key, so a page opened before it is refused. js/form-key.js puts the
    present key, read from the cookie, into the form."""
    make_user("22CS041", roles=[roles.STUDENT], must_change_password=False)
    browser, url = Client(enforce_csrf_checks=True), reverse("accounts:login")
    opened_with = browser.get(url).content.decode().split('name="csrfmiddlewaretoken" value="')[1].split('"')[0]
    typed = {"username": "22CS041", "password": PASSWORD}
    assert browser.post(url, {**typed, "csrfmiddlewaretoken": opened_with}).status_code == 302
    assert browser.post(url, {**typed, "csrfmiddlewaretoken": opened_with}).status_code == 403
    now = browser.cookies["csrftoken"]
    assert not now["httponly"]
    assert browser.post(url, {**typed, "csrfmiddlewaretoken": now.value}).status_code == 302


def test_sign_in_sign_out_and_password_forms_send_the_present_key(client, make_user):
    def marked(name):
        html = client.get(reverse(name)).content.decode()
        return html.count("data-present-key"), "js/form-key.js" in html

    assert marked("accounts:login") == (1, True)
    for first_time in (True, False):  # each page has the password form and "Sign out"
        client.force_login(make_user(roles=[roles.STUDENT], must_change_password=first_time))
        assert marked("accounts:password_change") == (2, True)


def test_a_sign_in_page_left_open_signs_in_the_person_typed_there(client, make_user):
    first, second = (make_user(n, roles=[roles.STUDENT], must_change_password=False) for n in ("22CS041", "22CS042"))
    client.force_login(first)
    assert client.get(reverse("accounts:login")).url == "/"
    client.post(reverse("accounts:login"), {"username": "22CS042", "password": "wrong"})
    assert get_user(client) == first
    client.post(reverse("accounts:login"), {"username": "22CS042", "password": PASSWORD})
    assert get_user(client) == second
