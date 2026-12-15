"""The sign-in page carries only what signing in needs."""

from django.urls import reverse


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
