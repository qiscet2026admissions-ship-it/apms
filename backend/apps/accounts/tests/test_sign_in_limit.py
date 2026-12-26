"""Five wrong passwords in a row stop the Principal's or the Chairman's login for 15 minutes (BR-344)."""

import datetime

import pytest
from django.db.models import F
from django.test import Client
from django.utils import timezone

from apps.accounts import services, sign_in_limit
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.core import roles

PASSWORD = "pass-12345"
WRONG = "Login ID or password is incorrect."
OTHERS = [r for r in roles.ALL_ROLES if r not in roles.LEADERS]


@pytest.fixture(params=roles.LEADERS)
def leader(request, make_user):
    return make_user("LEAD1", roles=[request.param], full_name="Dr. Holder")


def later(**by):
    """Time passes: everything recorded so far becomes that much older."""
    passed = datetime.timedelta(**by)
    AuditLog.objects.update(created_at=F("created_at") - passed)
    User.objects.filter(last_login__isnull=False).update(last_login=F("last_login") - passed)


def sign_in(login_id="LEAD1", password=PASSWORD):
    """What the sign-in page says, or "" when the person got in."""
    response = Client().post("/login/", {"username": login_id, "password": password})
    return "" if response.status_code == 302 else " ".join(response.context["form"].non_field_errors())


def wrong(times, login_id="LEAD1"):
    return [sign_in(login_id, f"guess-{n}") for n in range(times)]


def stopped(minutes):
    return f"Too many wrong passwords. Try again in {minutes}, or ask Admin to reset the password."


def codes(user):
    return list(AuditLog.objects.filter(entity_id=user.pk).order_by("pk").values_list("action_code", flat=True))


def test_the_fifth_wrong_password_stops_the_login_even_for_the_right_one(leader):
    assert wrong(5) == [WRONG] * 4 + [stopped("15 minutes")]
    assert sign_in() == stopped("15 minutes")
    later(minutes=14, seconds=30)
    assert sign_in() == stopped("1 minute")
    later(seconds=31)
    assert sign_in() == ""


def test_the_count_starts_again_after_a_sign_in(leader):
    wrong(4)
    assert sign_in() == ""
    assert wrong(4) == [WRONG] * 4 and sign_in() == ""


def test_the_count_starts_again_after_a_stop(leader):
    wrong(5)
    later(minutes=16)
    assert wrong(5) == [WRONG] * 4 + [stopped("15 minutes")]


def test_tries_do_not_run_out_with_time(leader):
    wrong(4)
    later(days=3)
    assert wrong(1) == [stopped("15 minutes")]


def test_tries_during_a_stop_do_not_make_it_longer(leader):
    wrong(5)
    later(minutes=10)
    assert wrong(6) == [stopped("5 minutes")] * 6
    later(minutes=5, seconds=1)
    assert sign_in() == ""


def test_a_password_reset_by_admin_ends_the_stop(leader, make_user):
    wrong(5)
    services.reset_password(make_user("ADM1", roles=[roles.ADMIN]), leader, "New#Lead2026")
    assert wrong(1) == [WRONG]
    assert sign_in(password="New#Lead2026") == ""


def test_a_browser_that_is_signed_in_stays_signed_in(leader, client):
    client.force_login(leader)
    wrong(5)
    assert client.get("/account/profile/").status_code == 200


def test_a_login_id_in_other_capitals_is_not_a_try(leader):
    """Nothing is compared with the password, so nobody learns anything from it."""
    assert wrong(6, "lead1") == [WRONG] * 6
    assert sign_in() == ""


def test_tries_at_the_django_admin_address_count_too(leader):
    for n in range(5):
        Client().post("/django-admin/login/", {"username": "LEAD1", "password": f"guess-{n}"})
    assert sign_in() == stopped("15 minutes")


def test_the_audit_log_keeps_the_tries_but_not_what_was_typed(leader):
    wrong(7)
    tries = ["user.wrong_password"] * 5
    assert [c for c in codes(leader) if c != "user.sign_in_refused"] == [*tries, "user.sign_in_stopped"]
    assert "guess" not in str(list(AuditLog.objects.values("old_value", "new_value")))


@pytest.mark.parametrize("role", OTHERS)
def test_nobody_else_is_stopped(make_user, role):
    user = make_user("OTHER", roles=[role])
    assert wrong(7, "OTHER") == [WRONG] * 7
    assert sign_in("OTHER") == "" and "user.wrong_password" not in codes(user)


def test_unknown_and_empty_login_ids_are_answered_as_before(leader):
    assert wrong(6, "NOBODY") == [WRONG] * 6
    response = Client().post("/login/", {"username": "", "password": "x"})
    assert response.context["form"].errors == {"username": ["This field is required."]}


def test_admins_page_shows_the_stop(leader, client, make_user):
    client.force_login(make_user("ADM1", roles=[roles.ADMIN]))
    assert "wrong passwords" not in client.get("/principal-chairman/").content.decode()
    wrong(5)
    until = timezone.localtime(sign_in_limit.stopped_until(leader))
    assert f"Stopped until {until:%H:%M} · 5 wrong passwords" in client.get("/principal-chairman/").content.decode()
    later(minutes=16)
    client.force_login(make_user("ADM2", roles=[roles.ADMIN]))
    assert "wrong passwords" not in client.get("/principal-chairman/").content.decode()
