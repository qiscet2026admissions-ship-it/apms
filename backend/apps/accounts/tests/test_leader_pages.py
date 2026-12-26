"""Admin's page for the Principal's and the Chairman's logins (People › Principal and Chairman)."""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import leaders
from apps.accounts.models import User
from apps.core import roles

PAGE = "/principal-chairman/"
PW = "Init#Lead2026"
DATA = {"full_name": "Dr. First Holder", "phone": "98490 12345", "login_id": "LEAD1", "initial_password": PW}


@pytest.fixture
def admin(client, make_user):
    user = make_user("ADM1", roles=[roles.ADMIN], full_name="Office Admin")
    client.force_login(user)
    return user


def new(role):
    return reverse("accounts:leader_give", args=[role])


def page(client, url=PAGE):
    response = client.get(url)
    assert response.status_code == 200
    return response.content.decode()


def test_the_page_offers_both_roles_while_nobody_holds_them(client, admin):
    html = page(client)
    assert html.count("No login<") == 2 and "Reset password" not in html
    assert f'href="{new("principal")}"' in html and f'href="{new("chairman")}"' in html


@pytest.mark.parametrize("role", roles.LEADERS)
def test_admin_creates_a_login_and_sees_its_state(client, admin, role):
    assert client.post(new(role.lower()), DATA).url == PAGE
    user = leaders.holder(role)
    assert (user.full_name, user.login_id, user.phone) == ("Dr. First Holder", "LEAD1", "9849012345")
    assert user.must_change_password and user.check_password(PW)
    html = page(client)
    assert f"{roles.LABELS[role]} login created: LEAD1" in html  # the message, once
    for text in ("Dr. First Holder", "LEAD1", "9849012345", "Never signed in", "Initial password not changed"):
        assert text in html
    assert f"{reverse('accounts:reset_password', args=[user.pk])}?next={PAGE}" in html
    seen = datetime.datetime(2026, 12, 24, 14, 5, tzinfo=timezone.get_current_timezone())
    User.objects.filter(pk=user.pk).update(must_change_password=False, last_login=seen)
    html = page(client)
    assert "Last sign-in 24 Dec 2026 14:05" in html and "Initial password" not in html


def test_the_form_names_the_login_it_switches_off(client, admin):
    first = leaders.give(admin, roles.CHAIRMAN, full_name="Sri <First>", login_id="LEAD1", phone="", password=PW)
    html = page(client, new("chairman"))
    assert "Current Chairman: Sri &lt;First&gt; (LEAD1). This login ends on Save." in html
    assert "This login ends" not in page(client, new("principal"))
    client.post(new("chairman"), {**DATA, "login_id": "LEAD2"})
    assert leaders.holder(roles.CHAIRMAN).login_id == "LEAD2" and not User.objects.get(pk=first.pk).is_active


def test_a_double_click_on_save_gets_an_answer_not_an_error_page(client, admin, monkeypatch):
    """The second request waits for the first; only then may it look at which Login IDs are taken."""
    real = leaders.lock

    def wait_for_the_first_request(role):
        monkeypatch.setattr(leaders, "lock", real)
        leaders.give(admin, role, full_name="Dr. First Holder", login_id="LEAD1", phone="", password=PW)
        return real(role)

    monkeypatch.setattr(leaders, "lock", wait_for_the_first_request)
    html = client.post(new("chairman"), DATA).content.decode()
    assert "Login ID LEAD1 is already in use." in html and "Current Chairman: Dr. First Holder (LEAD1)" in html
    assert leaders.holder(roles.CHAIRMAN).login_id == "LEAD1"


def test_admin_ends_a_login(client, admin):
    client.post(new("principal"), DATA)
    end = reverse("accounts:leader_end", args=["principal"])
    assert client.get(end).status_code == 405 and leaders.holder(roles.PRINCIPAL)
    response = client.post(end, follow=True)
    assert "Login ended: LEAD1" in response.content.decode()
    assert leaders.holder(roles.PRINCIPAL) is None and not User.objects.get(login_id="LEAD1").is_active
    assert client.post(end).url == PAGE  # pressed twice


@pytest.mark.parametrize(
    "change, field, said",
    [
        ({"login_id": " "}, "login_id", "This field is required."),
        ({"login_id": "x" * 101}, "login_id", "at most 100 characters"),
        ({"login_id": "adm1"}, "login_id", "Login ID adm1 is already in use."),
        ({"full_name": " "}, "full_name", "This field is required."),
        ({"initial_password": "12345"}, "initial_password", "too short"),
        ({"phone": "12"}, "phone", "Enter a 10-digit mobile number."),
    ],
)
def test_a_mistake_on_the_form_changes_nobodys_login(client, admin, change, field, said):
    client.post(new("chairman"), DATA)
    response = client.post(new("chairman"), {**DATA, "login_id": "LEAD2", **change})
    form = response.context["form"]
    assert list(form.errors) == [field] and said in " ".join(form.errors[field])
    assert said in response.content.decode()
    assert leaders.holder(roles.CHAIRMAN).login_id == "LEAD1" and User.objects.count() == 2


@pytest.mark.parametrize("role", [r for r in roles.ALL_ROLES if r != roles.ADMIN])
def test_only_admin_opens_the_page(client, admin, make_user, role):
    holder = leaders.give(admin, roles.PRINCIPAL, full_name="A", login_id="LEAD1", phone="", password=PW)
    client.force_login(holder if role == roles.PRINCIPAL else make_user("OTHER", roles=[role]))
    User.objects.update(must_change_password=False)
    end = reverse("accounts:leader_end", args=["principal"])
    assert client.get(PAGE).status_code == client.get(new("principal")).status_code == 403
    assert client.post(new("principal"), {**DATA, "login_id": "LEAD2"}).status_code == 403
    assert client.post(end).status_code == 403
    assert leaders.holder(roles.PRINCIPAL) == holder


def test_no_other_role_has_a_page_here(client, admin):
    for role in ("admin", "PRINCIPAL", "hod", "x"):
        assert client.get(f"{PAGE}{role}/").status_code == 404
        assert client.post(f"{PAGE}{role}/end/").status_code == 404
