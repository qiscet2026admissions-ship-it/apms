import pytest
from django.conf import settings
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.core import roles
from apps.notifications.models import Notification

PASSWORD = "pass-12345"


def test_sign_in_with_login_id(client, make_user):
    make_user("22CS041", roles=[roles.STUDENT], must_change_password=False)
    response = client.post(reverse("accounts:login"), {"username": "22CS041", "password": PASSWORD})
    assert response.status_code == 302 and response.url == "/"


def test_wrong_password_and_inactive_get_a_plain_message(client, make_user):
    make_user("EMP0954", is_active=False)
    for login_id, password in [("22CS041", "nope"), ("EMP0954", PASSWORD)]:
        response = client.post(reverse("accounts:login"), {"username": login_id, "password": password})
        assert "Login ID or password is incorrect." in response.content.decode()


def test_signed_out_visitors_go_to_sign_in(client, db):
    response = client.get("/")
    assert response.status_code == 302 and response.url.startswith("/login/")


def test_inactivity_timeout_is_15_minutes():
    assert settings.SESSION_COOKIE_AGE == 15 * 60 and settings.SESSION_SAVE_EVERY_REQUEST  # BR-31


def test_default_password_must_be_changed_first(client, make_user):
    user = make_user(roles=[roles.STUDENT], must_change_password=True)
    client.force_login(user)
    assert client.get("/").url == reverse("accounts:password_change")
    assert client.get(reverse("accounts:profile")).url == reverse("accounts:password_change")
    response = client.post(
        reverse("accounts:password_change"),
        {"old_password": PASSWORD, "new_password1": "Better#Pass2026", "new_password2": "Better#Pass2026"},
    )
    assert response.status_code == 302
    user.refresh_from_db()
    assert not user.must_change_password and user.check_password("Better#Pass2026")
    assert client.get("/").status_code == 200  # still signed in


def test_sign_out_is_post_only(client, make_user):
    client.force_login(make_user(must_change_password=False))
    assert client.get(reverse("accounts:logout")).status_code == 405
    assert client.post(reverse("accounts:logout")).url == reverse("accounts:login")
    assert client.get("/").status_code == 302


def test_profile_cannot_change_login_id(client, make_user):
    user = make_user("22CS041", must_change_password=False)
    client.force_login(user)
    client.post(reverse("accounts:profile"), {"full_name": "Priya Nair", "email": "", "phone": "", "login_id": "X"})
    user.refresh_from_db()
    assert (user.full_name, user.login_id) == ("Priya Nair", "22CS041")


def test_faculty_switches_between_mentor_and_reviewer(client, make_user):
    client.force_login(make_user(roles=[roles.MENTOR, roles.REVIEWER], must_change_password=False))
    assert client.get("/").context["current_role"] == roles.MENTOR
    client.post(reverse("accounts:switch_role"), {"role": roles.REVIEWER})
    response = client.get("/")
    assert response.context["current_role"] == roles.REVIEWER
    assert "<span>Assigned Reviews</span>" in response.content.decode()  # the Reviewer's menu
    client.post(reverse("accounts:switch_role"), {"role": roles.ADMIN})  # not held: ignored
    assert client.get("/").context["current_role"] == roles.REVIEWER


@pytest.mark.parametrize(("role", "status"), [(roles.ADMIN, 200), (roles.HEAD, 200), (roles.STUDENT, 403)])
def test_user_list_access(client, make_user, role, status):
    client.force_login(make_user(roles=[role], must_change_password=False))
    assert client.get(reverse("accounts:user_list")).status_code == status


def test_user_list_filters_by_default_password_role_and_status(client, make_user):
    client.force_login(make_user("ADM", roles=[roles.ADMIN], must_change_password=False))
    make_user("NEW1", roles=[roles.STUDENT], must_change_password=True)
    make_user("OLD1", roles=[roles.STUDENT], must_change_password=False)
    make_user("GONE", roles=[roles.MENTOR], must_change_password=True, is_active=False)

    def ids(**params):
        return sorted(u.login_id for u in client.get(reverse("accounts:user_list"), params).context["page"])

    assert ids(password="default") == ["NEW1"]  # what the Admin dashboard's "default password" item opens
    assert ids(role=roles.STUDENT) == ["NEW1", "OLD1"]
    assert ids(status="inactive") == ["GONE"]


def test_admin_resets_password(client, make_user):
    admin = make_user(roles=[roles.ADMIN], must_change_password=False)
    student = make_user("22CS041", roles=[roles.STUDENT], must_change_password=False)
    client.force_login(admin)
    response = client.post(reverse("accounts:reset_password", args=[student.pk]), {"new_password": "Reset#2026x"})
    assert response.status_code == 302
    student.refresh_from_db()
    assert student.must_change_password and student.check_password("Reset#2026x")
    assert AuditLog.objects.filter(action_code="user.password_reset", entity_id=student.pk).exists()


def test_head_cannot_reset_passwords(client, make_user):
    client.force_login(make_user(roles=[roles.HEAD], must_change_password=False))
    target = make_user()
    response = client.post(reverse("accounts:reset_password", args=[target.pk]), {"new_password": "Reset#2026x"})
    assert response.status_code == 403


def test_weak_reset_password_is_rejected(client, make_user):
    client.force_login(make_user(roles=[roles.ADMIN], must_change_password=False))
    target = make_user()
    response = client.post(reverse("accounts:reset_password", args=[target.pk]), {"new_password": "12345678"})
    assert response.status_code == 200 and "is-invalid" in response.content.decode()


def test_only_one_head_of_projects(client, make_user, make_faculty):
    admin = make_user(roles=[roles.ADMIN])
    old_head = make_faculty("EMP1", roles=[roles.HEAD]).user
    new_head = make_faculty("EMP2", roles=[]).user
    client.force_login(admin)
    client.post(reverse("accounts:assign_head", args=[new_head.pk]))
    old_head.__dict__.pop("_role_codes", None)
    new_head.__dict__.pop("_role_codes", None)
    assert new_head.has_role(roles.HEAD) and not old_head.has_role(roles.HEAD)
    entry = AuditLog.objects.get(action_code="user.head_assign")
    assert entry.old_value == {"head": [old_head.login_id]} and entry.new_value == {"head": new_head.login_id}
    assert Notification.objects.filter(user=old_head).exists() and Notification.objects.filter(user=new_head).exists()


def test_head_must_be_active_faculty(client, make_user, make_faculty, make_student):
    client.force_login(make_user(roles=[roles.ADMIN]))
    cases = [
        (make_student("22CS001").user, "Only a faculty member can be made Head of Projects."),
        (make_user("OFFICE1"), "Only a faculty member can be made Head of Projects."),
        (make_faculty("EMP9", status="RETIRED").user, "Only an active faculty member can be made Head of Projects."),
    ]
    for target, message in cases:
        response = client.post(reverse("accounts:assign_head", args=[target.pk]), follow=True)
        assert message in response.content.decode()
        assert not target.has_role(roles.HEAD)


def test_demo_users_refuse_without_debug(db, settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("create_demo_users")


def test_head_login_is_never_a_mentor_or_reviewer(client, make_user, make_faculty):
    from apps.academics import services as academics
    from apps.core.permissions import ActionNotAllowed

    admin = make_user(roles=[roles.ADMIN])
    head = make_faculty("EMP1021", roles=[roles.HEAD])
    for code in (roles.MENTOR, roles.REVIEWER):
        with pytest.raises(ActionNotAllowed, match="separate faculty login"):
            head.user.grant_role(code)

    # A Mentor or Reviewer cannot be made Head; a separate login can.
    mentor = make_faculty("EMP1088", roles=[roles.MENTOR]).user
    client.force_login(admin)
    page = client.post(reverse("accounts:assign_head", args=[mentor.pk]), follow=True).content.decode()
    assert "is a Mentor or Reviewer. Make a separate login the Head of Projects" in page
    mentor.__dict__.pop("_role_codes", None)
    assert not mentor.has_role(roles.HEAD)

    # Ticking Mentor on the Head's faculty record is refused with a message.
    data = {"full_name": "Dr. S. Rao", "email": "", "phone": "", "department": head.department.pk, "mentor": "on"}
    page = client.post(reverse("academics:faculty_edit", args=[head.pk]), data).content.decode()
    assert "The Head of Projects login cannot be a Mentor or Reviewer." in page
    head.user.__dict__.pop("_role_codes", None)
    assert head.user.role_codes() == {roles.HEAD}

    # The same person's separate faculty login mentors and reviews.
    faculty_login = academics.create_faculty(
        admin, employee_id="EMP1021F", full_name="Dr. S. Rao", department=head.department, password="Strong-pass-26"
    )
    assert faculty_login.user.role_codes() == {roles.MENTOR, roles.REVIEWER}


def test_switch_role_returns_only_to_a_local_page(client, make_user):
    client.force_login(make_user(roles=[roles.MENTOR, roles.REVIEWER], must_change_password=False))
    url = reverse("accounts:switch_role")
    assert client.post(url, {"role": roles.REVIEWER, "next": "/evaluations/"}).url == "/evaluations/"
    assert client.post(url, {"role": roles.MENTOR, "next": "https://evil.example/"}).url == reverse("dashboard:home")
