"""The Principal's and the Chairman's logins: one holder each, given only by Admin (BR-343)."""

import pytest
from django.db import transaction
from django.test import Client

from apps.accounts import leaders
from apps.accounts.models import Role, User, UserRole
from apps.audit.models import AuditLog
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can
from apps.saved.models import Shortlist, ShortlistPerson

PW = "Init#Lead2026"
LEADERS = [roles.PRINCIPAL, roles.CHAIRMAN]


@pytest.fixture
def admin(make_user):
    return make_user("ADM1", roles=[roles.ADMIN])


def give(admin, role, login_id="LEAD1", **extra):
    data = {"full_name": "Dr. First Holder", "phone": "9000000001", "password": PW, **extra}
    return leaders.give(admin, role, login_id=login_id, **data)


def fresh(user):
    return User.objects.get(pk=user.pk)


def test_both_roles_are_seeded_and_nobody_holds_them(db):
    assert roles.LEADERS == (roles.PRINCIPAL, roles.CHAIRMAN)
    names = dict(Role.objects.filter(code__in=LEADERS).values_list("code", "name"))
    assert names == {roles.PRINCIPAL: "Principal", roles.CHAIRMAN: "Chairman"}
    assert [leaders.holder(role) for role in LEADERS] == [None, None]


@pytest.mark.parametrize("role", LEADERS)
@pytest.mark.parametrize("other", roles.ALL_ROLES)
def test_neither_shares_a_login_with_any_other_role(make_user, role, other):
    if other == role:
        return
    one, two = make_user(roles=[role]), make_user(roles=[other])
    rows = {code: Role.objects.get(code=code) for code in (role, other)}
    for attempt in (
        lambda: one.grant_role(other),
        lambda: two.grant_role(role),
        lambda: UserRole.objects.create(user=one, role=rows[other]),
        lambda: UserRole.objects.create(user=two, role=rows[role]),
        lambda: one.roles.add(rows[other]),
        lambda: rows[role].users.add(two),
    ):
        with pytest.raises(ActionNotAllowed), transaction.atomic():
            attempt()
    assert (fresh(one).role_codes(), fresh(two).role_codes()) == ({role}, {other})


def test_the_refusal_names_the_login(make_user):
    said = {}
    for role in (roles.HOD, *LEADERS):
        with pytest.raises(ActionNotAllowed) as refusal:
            make_user(roles=[role]).grant_role(roles.MENTOR)
        said[role] = refusal.value.reason
    assert said == {
        roles.HOD: "A Head of Department login cannot hold any other role. Use a separate login for other duties.",
        roles.PRINCIPAL: "The Principal's login cannot hold any other role. Use a separate login for other duties.",
        roles.CHAIRMAN: "The Chairman's login cannot hold any other role. Use a separate login for other duties.",
    }


@pytest.mark.parametrize("role", LEADERS)
def test_admin_gives_the_role_a_login_of_its_own(admin, role):
    user = give(admin, role, " LEAD1 ")
    assert (user.login_id, user.full_name, user.phone) == ("LEAD1", "Dr. First Holder", "9000000001")
    assert user.role_codes() == {role} and leaders.holder(role) == user
    assert user.must_change_password and user.check_password(PW) and not hasattr(user, "faculty")
    entry = AuditLog.objects.get(action_code="leader.give")
    assert (entry.user, entry.entity_id) == (admin, user.pk)
    assert (entry.old_value, entry.new_value) == ({"holder": None}, {"role": role, "holder": "LEAD1"})


@pytest.mark.parametrize("role", LEADERS)
def test_the_next_person_replaces_the_last_one_at_once(admin, role):
    first = give(admin, role)
    browser = Client()
    browser.force_login(first)
    second = give(admin, role, "LEAD2", full_name="Dr. Second Holder", phone="")
    assert leaders.holder(role) == second
    gone = fresh(first)
    assert not gone.is_active and gone.role_codes() == set()
    assert browser.get("/account/profile/").url.startswith("/login/")
    entry = AuditLog.objects.filter(action_code="leader.give").first()
    assert (entry.old_value, entry.new_value) == ({"holder": "LEAD1"}, {"role": role, "holder": "LEAD2"})


def test_one_role_does_not_touch_the_other(admin):
    principal, chairman = give(admin, roles.PRINCIPAL), give(admin, roles.CHAIRMAN, "LEAD2")
    give(admin, roles.CHAIRMAN, "LEAD3")
    assert leaders.holder(roles.PRINCIPAL) == principal and fresh(principal).is_active
    assert not fresh(chairman).is_active


@pytest.mark.parametrize("role", LEADERS)
def test_admin_ends_a_login_before_the_next_person_is_known(admin, role):
    user = give(admin, role)
    assert leaders.end(admin, role) == user
    assert leaders.holder(role) is None and not fresh(user).is_active and fresh(user).role_codes() == set()
    entry = AuditLog.objects.get(action_code="leader.end")
    assert (entry.entity_id, entry.old_value) == (user.pk, {"role": role, "holder": "LEAD1"})
    assert leaders.end(admin, role) is None  # nobody left: nothing to do, and no second entry
    assert AuditLog.objects.filter(action_code="leader.end").count() == 1


@pytest.mark.parametrize("actor", [r for r in roles.ALL_ROLES if r != roles.ADMIN])
def test_only_admin_gives_or_ends_them(admin, make_user, actor):
    user = make_user("OTHER", roles=[actor])
    holder = leaders.holder(roles.PRINCIPAL)
    assert not can(user, "leader.manage")
    with pytest.raises(ActionNotAllowed):
        give(user, roles.PRINCIPAL)
    with pytest.raises(ActionNotAllowed):
        leaders.end(user, roles.PRINCIPAL)
    assert leaders.holder(roles.PRINCIPAL) == holder and not User.objects.filter(login_id="LEAD1").exists()


def test_only_the_two_roles_are_given_this_way(admin):
    for role in (roles.ADMIN, roles.HOD, "NOPE"):
        with pytest.raises(ValueError):
            give(admin, role)
        with pytest.raises(ValueError):
            leaders.end(admin, role)


def test_shortlists_shared_with_the_chairman_go_to_the_next_one(admin, head):
    first = give(admin, roles.CHAIRMAN)
    shown = Shortlist.objects.create(owner=head, name="Visitors", sharing=Shortlist.Sharing.PEOPLE)
    ShortlistPerson.objects.create(shortlist=shown, user=first)
    second = give(admin, roles.CHAIRMAN, "LEAD2")
    assert [row.user for row in shown.people.all()] == [second]


def test_shortlists_wait_for_the_next_chairman_when_there_is_a_gap(admin, head):
    first = give(admin, roles.CHAIRMAN)
    shown = Shortlist.objects.create(owner=head, name="Visitors", sharing=Shortlist.Sharing.PEOPLE)
    ShortlistPerson.objects.create(shortlist=shown, user=first)
    leaders.end(admin, roles.CHAIRMAN)
    second = give(admin, roles.CHAIRMAN, "LEAD2")
    assert [row.user for row in shown.people.all()] == [second]


def test_a_shortlist_shared_with_a_principal_does_not_move(admin, head):
    first = give(admin, roles.PRINCIPAL)
    shared = Shortlist.objects.create(owner=head, name="For review", sharing=Shortlist.Sharing.PEOPLE)
    ShortlistPerson.objects.create(shortlist=shared, user=first)
    give(admin, roles.PRINCIPAL, "LEAD2")
    assert [row.user for row in shared.people.all()] == [first]
