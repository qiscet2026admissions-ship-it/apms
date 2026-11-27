from apps.accounts.models import Role, User
from apps.core import roles


def test_roles_are_seeded(db):
    assert set(Role.objects.values_list("code", flat=True)) == set(roles.ALL_ROLES)


def test_user_signs_in_with_login_id_and_must_change_password(db):
    user = User.objects.create_user("22CS041", "Priya N", "pass-12345")
    assert User.USERNAME_FIELD == "login_id"
    assert user.check_password("pass-12345")
    assert user.must_change_password is True  # BR-28
    assert str(user) == "Priya N (22CS041)"


def test_faculty_can_hold_mentor_and_reviewer(make_user):
    user = make_user(roles=[roles.MENTOR, roles.REVIEWER])
    assert user.role_codes() == {roles.MENTOR, roles.REVIEWER}
    user.grant_role(roles.MENTOR)  # granting twice is harmless
    assert user.roles.count() == 2


def test_superuser_is_admin(db):
    admin = User.objects.create_superuser("EMP0001", "Admin Office", "pass-12345")
    assert admin.has_role(roles.ADMIN) and admin.is_staff and not admin.must_change_password
