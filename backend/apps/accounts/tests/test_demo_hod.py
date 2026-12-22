"""HoD Sections plan, task 7: the demo has a Head of Department login for CSE and ECE."""

import io

import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.accounts.models import User
from apps.batches.hod_scope import resolve_hod_scope
from apps.core import roles


@pytest.fixture
def demo_users(db, settings):
    settings.DEBUG = True
    call_command("create_demo_users", stdout=io.StringIO())


def test_demo_hod_signs_in_with_the_demo_password_for_cse_and_ece(client, demo_users):
    hod = User.objects.get(login_id="HOD_CSE_ECE")
    assert hod.role_codes() == {roles.HOD} and not hod.must_change_password
    # A dedicated login, appointed through the appointment service for a demo faculty member.
    assert hod.hod_appointment.faculty.employee_id == "EMP1005"
    assert hod.full_name == hod.hod_appointment.faculty.user.full_name == "Dr. M. Iyer"
    response = client.post(reverse("accounts:login"), {"username": "HOD_CSE_ECE", "password": "Demo@2026"})
    assert response.status_code == 302 and response["Location"] == "/"
    assert sorted(b.code for b in resolve_hod_scope(hod, {}).selected_branches) == ["CSE", "ECE"]


def test_demo_faculty_have_an_email_and_mobile_for_the_hod(demo_users):
    kumar = User.objects.get(login_id="EMP1088")
    assert (kumar.email, kumar.phone) == ("a.kumar@college.example", "9000001088")
    # The Head of Projects and her faculty login are one person, with one email and mobile.
    assert {(u.email, u.phone) for u in User.objects.filter(login_id__in=["EMP1021", "EMP1021F"])} == {
        ("s.rao@college.example", "9000001021")
    }
    hod = User.objects.get(login_id="HOD_CSE_ECE")  # copied from Iyer's faculty record when appointed
    assert (hod.email, hod.phone) == ("m.iyer@college.example", "9000001005")
    assert not User.objects.get(login_id="22CS041").email  # students are left as they were


def test_demo_users_run_twice_keeps_one_hod(demo_users):
    call_command("create_demo_users", stdout=io.StringIO())
    assert User.objects.filter(login_id="HOD_CSE_ECE").count() == 1
