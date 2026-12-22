"""Shared HoD logins for the dashboard tests: import the fixtures you use (noqa: F401)."""

import pytest

from apps.accounts import services as accounts
from apps.core import roles

PW = "Init#Hod2026"


def appoint(make_user, make_faculty, branches, login_id, employee_id, name):
    admin = make_user(f"ADM_{login_id}", roles=[roles.ADMIN])
    appt = accounts.appoint_hod(
        admin,
        faculty=make_faculty(employee_id, full_name=name),
        login_id=login_id,
        initial_password=PW,
        branches=branches,
    )
    accounts.password_changed(appt.user)
    return appt.user


@pytest.fixture
def cse_hod(master, make_user, make_faculty):
    return appoint(make_user, make_faculty, [master["cse"]], "HOD_CSE", "EMP6001", "Dr. CSE HoD")


@pytest.fixture
def ece_hod(master, make_user, make_faculty):
    return appoint(make_user, make_faculty, [master["ece"]], "HOD_ECE", "EMP6002", "Dr. ECE HoD")


def remove_branches(user):
    """A handover: the HoD keeps the login but holds no branch."""
    admin = type(user).objects.filter(userrole__role__code=roles.ADMIN).first()
    appt = user.hod_appointment
    accounts.update_hod_branches(admin, appt, branches=[], expected_owners=accounts.branch_owner_map())
