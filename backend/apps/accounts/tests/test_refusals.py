"""People whose sign-in was refused: what is recorded, and the list Admin helps them from."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import refusals
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.core import roles

PASSWORD = "pass-12345"
LOGIN = "/login/"


def sign_in(client, login_id, password=PASSWORD):
    client.logout()
    return client.post(LOGIN, {"username": login_id, "password": password})


def entries():
    return AuditLog.objects.filter(action_code=refusals.CODE)


@pytest.fixture
def student(make_user):
    return make_user("22CS041", roles=[roles.STUDENT], must_change_password=False)


def refused(user, days=0, hours=0):
    """A refusal of `user` some time ago."""
    return AuditLog.objects.create(
        action_code=refusals.CODE,
        entity_type="accounts.user",
        entity_id=user.pk,
        new_value={"reason": "wrong password"},
        created_at=timezone.now() - datetime.timedelta(days=days, hours=hours),
    )


def test_a_wrong_password_is_recorded_without_what_was_typed(client, student):
    sign_in(client, "22CS041", "my-secret-guess")
    entry = entries().get()
    assert (entry.user, entry.entity_type, entry.entity_id) == (None, "accounts.user", student.pk)
    assert entry.new_value == {"reason": "wrong password"} and entry.old_value is None


def test_one_entry_a_day_until_the_person_gets_in(client, student):
    for _ in range(3):
        sign_in(client, "22CS041", "nope")
    assert entries().count() == 1
    sign_in(client, "22CS041")
    sign_in(client, "22CS041", "nope")  # locked out again the same day
    assert entries().count() == 2


def test_an_entry_of_an_earlier_day_does_not_hide_todays(client, student):
    refused(student, days=1)
    sign_in(client, "22CS041", "nope")
    assert entries().count() == 2


def test_an_unknown_id_or_a_switched_off_account_is_not_recorded(client, make_user):
    make_user("EMP0954", is_active=False)
    for login_id in ("22CS999", "EMP0954", ""):
        sign_in(client, login_id, "nope")
    assert not entries().exists()


def test_a_login_id_in_small_letters_is_found_and_named_as_the_reason(client, student):
    assert sign_in(client, "22cs041").status_code == 200  # refused, although the password is right
    entry = entries().get()
    assert entry.entity_id == student.pk
    assert entry.new_value == {"reason": "capitals in the Login ID do not match"}


def test_who_could_not_sign_in(make_user):
    never_in, back_in, still_out, long_ago, switched_off = (
        make_user(login_id, roles=[roles.STUDENT]) for login_id in ("A1", "A2", "A3", "A4", "A5")
    )
    refused(never_in, hours=2)
    refused(back_in, days=2)
    User.objects.filter(pk=back_in.pk).update(last_login=timezone.now() - datetime.timedelta(days=1))
    refused(still_out, days=5)
    refused(still_out, hours=1)
    User.objects.filter(pk=still_out.pk).update(last_login=timezone.now() - datetime.timedelta(days=3))
    refused(long_ago, days=8)
    refused(switched_off)
    User.objects.filter(pk=switched_off.pk).update(is_active=False)
    found = {user.login_id: user for user in refusals.locked_out()}
    assert found.keys() == {"A1", "A3"}
    assert timezone.now() - found["A3"].refused_at < datetime.timedelta(hours=2)  # the latest one


def test_all_users_lists_them_with_the_time_the_reason_and_the_phone(client, make_user):
    client.force_login(make_user("ADM", roles=[roles.ADMIN], must_change_password=False))
    older, newer = make_user("22CS041", roles=[roles.STUDENT]), make_user("EMP9", roles=[roles.MENTOR])
    make_user("22CS042", roles=[roles.STUDENT])  # no trouble
    User.objects.filter(pk=newer.pk).update(phone="9000000001")
    refused(older, days=2)
    refused(newer, hours=1)
    response = client.get(reverse("accounts:user_list"), {"password": "refused"})
    assert [u.login_id for u in response.context["page"]] == ["EMP9", "22CS041"]  # students too, latest first
    html = response.content.decode()
    assert html.count("wrong password") == 2 and "9000000001" in html
    assert '<option value="refused" selected>Could not sign in</option>' in html
    only_students = client.get(reverse("accounts:user_list"), {"password": "refused", "role": roles.STUDENT})
    assert [u.login_id for u in only_students.context["page"]] == ["22CS041"]
