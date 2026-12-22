"""Phase 2 tests: HoD appointments, cross-department branch ownership, atomic handovers, concurrency and access rules."""

import json

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.academics import services as academics
from apps.academics.models import Branch, Faculty
from apps.accounts import services as accounts
from apps.accounts.models import HodAppointment, HodBranchAssignment, User
from apps.audit.models import AuditLog
from apps.core import permissions, roles
from apps.core.permissions import ActionNotAllowed
from apps.notifications.models import Notification

INIT_PW = "Init#Hod2026"
NEW_PW = "Changed#Hod2026"


def _snapshot(*branches):
    return accounts.encode_branch_snapshot(accounts.branch_owner_map(branches or None))


def test_admin_and_head_issue_hod_accounts_force_first_password_change_and_keep_faculty_unchanged(
    client, make_user, make_faculty, master
):
    admin = make_user("ADM01", roles=[roles.ADMIN])
    head = make_faculty("EMP1021", roles=[roles.HEAD]).user
    rao = make_faculty("EMP1088", roles=[roles.MENTOR, roles.REVIEWER], full_name="Dr. S. Rao")
    nair = make_faculty("EMP1090", roles=[roles.MENTOR], full_name="Dr. P. Nair")
    faculty_count_before = Faculty.objects.count()

    # Admin appoints Rao across both CSE and ECE (cross-department) via the page.
    client.force_login(admin)
    get_page = client.get(reverse("accounts:hod_appoint")).content.decode()
    assert "HoD:" not in get_page  # no branch has an HoD yet
    snap = _snapshot(master["cse"], master["ece"])
    resp = client.post(
        reverse("accounts:hod_appoint"),
        {
            "faculty": rao.pk,
            "login_id": "HOD_RAO",
            "initial_password": INIT_PW,
            "branches": [master["cse"].pk, master["ece"].pk],
            "snapshot": snap,
        },
    )
    assert resp.status_code == 302 and resp.url == reverse("accounts:hod_list")

    hod_rao = User.objects.get(login_id="HOD_RAO")
    assert hod_rao.role_codes() == {roles.HOD}
    assert hod_rao.must_change_password is True
    assert permissions.can(hod_rao, "hod.view")
    assert list(accounts.active_hod_branches(hod_rao)) == [master["cse"], master["ece"]]

    # Teaching account and faculty headcount stay completely unchanged.
    rao.refresh_from_db()
    rao.user.__dict__.pop("_role_codes", None)
    assert Faculty.objects.count() == faculty_count_before
    assert rao.user.login_id == "EMP1088"
    assert rao.user.role_codes() == {roles.MENTOR, roles.REVIEWER}
    assert rao.user.check_password("pass-12345")

    # A new branch created afterwards starts unassigned; home department never grants access.
    aiml = Branch.objects.create(department=master["cse_dept"], code="AIML", name="AI and ML")
    assert not HodBranchAssignment.objects.filter(branch=aiml).exists()
    assert list(accounts.active_hod_branches(hod_rao)) == [master["cse"], master["ece"]]

    # Head of Projects can issue a new HoD account and initial password for Nair (assigned AIML).
    client.force_login(head)
    resp = client.post(
        reverse("accounts:hod_appoint"),
        {
            "faculty": nair.pk,
            "login_id": "HOD_NAIR",
            "initial_password": INIT_PW,
            "branches": [aiml.pk],
            "snapshot": _snapshot(),
        },
    )
    assert resp.status_code == 302
    hod_nair = User.objects.get(login_id="HOD_NAIR")
    assert hod_nair.must_change_password is True
    assert list(accounts.active_hod_branches(hod_nair)) == [aiml]

    # Head of Projects CANNOT reset an existing HoD's password; only Admin can.
    assert (
        "Reset password"
        not in client.get(reverse("accounts:hod_edit", args=[hod_rao.hod_appointment.pk])).content.decode()
    )
    assert (
        client.post(reverse("accounts:reset_password", args=[hod_rao.pk]), {"new_password": "Reset#2026x"}).status_code
        == 403
    )
    client.force_login(admin)
    assert (
        "Reset password" in client.get(reverse("accounts:hod_edit", args=[hod_rao.hod_appointment.pk])).content.decode()
    )
    assert (
        client.post(reverse("accounts:reset_password", args=[hod_rao.pk]), {"new_password": "Reset#2026x"}).status_code
        == 302
    )
    hod_rao.refresh_from_db()
    assert hod_rao.check_password("Reset#2026x") and hod_rao.must_change_password

    # First sign-in forces password change before reaching the HoD dashboard.
    client.logout()
    login_resp = client.post(reverse("accounts:login"), {"username": "HOD_NAIR", "password": INIT_PW})
    assert login_resp.status_code == 302
    assert client.get("/").url == reverse("accounts:password_change")
    change_resp = client.post(
        reverse("accounts:password_change"),
        {"old_password": INIT_PW, "new_password1": NEW_PW, "new_password2": NEW_PW},
    )
    assert change_resp.status_code == 302
    hod_nair.refresh_from_db()
    assert not hod_nair.must_change_password
    dash = client.get("/").content.decode()
    assert "AIML" in dash


def test_handover_shows_current_hod_requires_confirmation_detects_stale_changes_and_excludes_passwords_from_audit(
    client, make_user, make_faculty, master
):
    admin = make_user("ADM02", roles=[roles.ADMIN])
    head = make_faculty("EMP1021", roles=[roles.HEAD]).user
    f1 = make_faculty("EMP2001", full_name="Dr. Alpha")
    f2 = make_faculty("EMP2002", full_name="Dr. Beta")
    f3 = make_faculty("EMP2003", full_name="Dr. Gamma")

    appt1 = accounts.appoint_hod(
        admin,
        faculty=f1,
        login_id="HOD_ALPHA",
        initial_password=INIT_PW,
        branches=[master["cse"], master["ece"]],
    )
    appt2 = (
        accounts.appoint_hod(
            admin,
            faculty=f2,
            login_id="HOD_BETA",
            initial_password=INIT_PW,
            branches=[],
        )
        if False
        else None
    )  # new appointments must pick >= 1 branch

    with pytest.raises(ActionNotAllowed, match="at least one branch"):
        accounts.appoint_hod(admin, faculty=f2, login_id="HOD_BETA", initial_password=INIT_PW, branches=[])

    # Appoint page shows Dr. Alpha beside CSE and ECE before confirming any transfer.
    client.force_login(head)
    appoint_html = client.get(reverse("accounts:hod_appoint")).content.decode()
    assert "HoD: Dr. Alpha (HOD_ALPHA)" in appoint_html

    # Posting without confirm_transfer shows confirmation banner and does NOT change ownership yet.
    initial_snap = _snapshot()
    unconfirmed = client.post(
        reverse("accounts:hod_appoint"),
        {
            "faculty": f2.pk,
            "login_id": "HOD_BETA",
            "initial_password": INIT_PW,
            "branches": [master["cse"].pk],
            "snapshot": initial_snap,
        },
    )
    assert unconfirmed.status_code == 200
    body = unconfirmed.content.decode()
    assert "Confirm branch handover" in body
    assert "Dr. Alpha (HOD_ALPHA)" in body
    assert list(accounts.active_hod_branches(appt1.user)) == [master["cse"], master["ece"]]
    assert not User.objects.filter(login_id="HOD_BETA").exists()

    # Confirming the handover transfers CSE atomically while leaving ECE with Dr. Alpha.
    confirmed = client.post(
        reverse("accounts:hod_appoint"),
        {
            "faculty": f2.pk,
            "login_id": "HOD_BETA",
            "initial_password": INIT_PW,
            "branches": [master["cse"].pk],
            "snapshot": initial_snap,
            "confirm_transfer": "1",
        },
    )
    assert confirmed.status_code == 302
    appt2 = HodAppointment.objects.get(user__login_id="HOD_BETA")
    assert list(accounts.active_hod_branches(appt2.user)) == [master["cse"]]
    assert list(accounts.active_hod_branches(appt1.user)) == [master["ece"]]

    # Stale confirmation: Admin submits a stale snapshot taken before CSE moved to Dr. Beta.
    client.force_login(admin)
    stale_post = client.post(
        reverse("accounts:hod_appoint"),
        {
            "faculty": f3.pk,
            "login_id": "HOD_GAMMA",
            "initial_password": INIT_PW,
            "branches": [master["cse"].pk],
            "snapshot": initial_snap,  # stale: thought CSE belonged to appt1
            "confirm_transfer": "1",
        },
    )
    assert stale_post.status_code == 200
    stale_html = stale_post.content.decode()
    assert "Branch assignments changed while you were reviewing them" in stale_html
    assert "HoD: Dr. Beta (HOD_BETA)" in stale_html
    assert list(accounts.active_hod_branches(appt2.user)) == [master["cse"]]
    assert not User.objects.filter(login_id="HOD_GAMMA").exists()

    # Database constraint also forbids two rows for the same branch directly.
    with pytest.raises(IntegrityError), transaction.atomic():
        HodBranchAssignment.objects.create(appointment=appt1, branch=master["cse"], assigned_by=admin)

    # Audit log captures both sides of the handover and NEVER stores passwords.
    entries = list(AuditLog.objects.filter(action_code__startswith="hod."))
    assert len(entries) >= 3  # Alpha appoint, Alpha branches_change on handover, Beta appoint
    beta_entry = AuditLog.objects.get(action_code="hod.appoint", entity_id=appt2.pk)
    assert beta_entry.user_id == head.pk
    assert beta_entry.old_value == {"branches": [], "previous_owners": {"CSE": "HOD_ALPHA"}}
    assert beta_entry.new_value == {"login_id": "HOD_BETA", "faculty": "EMP2002", "branches": ["CSE"]}
    alpha_change = AuditLog.objects.get(action_code="hod.branches_change", entity_id=appt1.pk)
    assert alpha_change.old_value["branches"] == ["CSE", "ECE"]
    assert alpha_change.new_value["branches"] == ["ECE"]
    for entry in AuditLog.objects.all():
        dumped = json.dumps([entry.old_value, entry.new_value])
        assert INIT_PW not in dumped and "password" not in dumped.lower()
    assert Notification.objects.filter(user=appt1.user, notification_type="account.hod_handover").exists()


def test_credential_immutability_final_branch_removal_and_faculty_status_access_guards(
    client, make_user, make_faculty, master
):
    admin = make_user("ADM03", roles=[roles.ADMIN])
    mentor_user = make_faculty("EMP3001", roles=[roles.MENTOR]).user
    f_hod = make_faculty("EMP3002", full_name="Dr. Delta")
    f_other = make_faculty("EMP3003", full_name="Dr. Epsilon")

    # Non-managers cannot access HoD appointment pages.
    client.force_login(mentor_user)
    assert client.get(reverse("accounts:hod_list")).status_code == 403
    assert client.get(reverse("accounts:hod_appoint")).status_code == 403

    appt = accounts.appoint_hod(
        admin,
        faculty=f_hod,
        login_id="HOD_DELTA",
        initial_password=INIT_PW,
        branches=[master["cse"]],
    )
    hod_user = appt.user
    accounts.password_changed(hod_user)

    # Never transfer an HoD account to another faculty member or reuse the teaching account.
    with pytest.raises(ActionNotAllowed, match="cannot be transferred"):
        appt.faculty = f_other
        appt.save()
    appt.refresh_from_db()
    with pytest.raises(ActionNotAllowed, match="dedicated"):
        HodAppointment(user=f_other.user, faculty=f_other, created_by=admin).save()

    # Cannot retire/deactivate active faculty while they still hold HoD branches.
    with pytest.raises(ActionNotAllowed, match="Head of Department \\(CSE\\)"):
        academics.change_faculty_status(admin, f_hod, Faculty.Status.RETIRED)

    # HoD signs in with an active session and sees CSE.
    hod_client = client.__class__()
    hod_client.force_login(hod_user)
    assert "CSE" in hod_client.get("/").content.decode()
    assert permissions.can(hod_user, "hod.view")

    # Admin removes the final branch: existing session immediately loses HoD data access.
    client.force_login(admin)
    edit_resp = client.post(
        reverse("accounts:hod_edit", args=[appt.pk]),
        {"branches": [], "snapshot": _snapshot()},
    )
    assert edit_resp.status_code == 302
    assert not permissions.can(hod_user, "hod.view")
    with pytest.raises(ActionNotAllowed, match="No branches are currently assigned"):
        accounts.require_hod_access(hod_user)
    assert list(accounts.active_hod_branches(hod_user)) == []
    after_html = hod_client.get("/").content.decode()
    assert "No branches are currently assigned" in after_html

    # Even if branches are restored, inactive faculty or disabled account denies HoD access.
    accounts.update_hod_branches(admin, appt, branches=[master["ece"]], expected_owners=accounts.branch_owner_map())
    assert permissions.can(hod_user, "hod.view")

    Faculty.objects.filter(pk=f_hod.pk).update(status=Faculty.Status.INACTIVE)
    assert not permissions.can(hod_user, "hod.view")
    with pytest.raises(ActionNotAllowed, match="faculty record is not active"):
        accounts.require_hod_access(hod_user)
    assert list(accounts.active_hod_branches(hod_user)) == []

    Faculty.objects.filter(pk=f_hod.pk).update(status=Faculty.Status.ACTIVE)
    User.objects.filter(pk=hod_user.pk).update(is_active=False)
    hod_user.refresh_from_db()
    assert not permissions.can(hod_user, "hod.view")

    # Clearing branches then retiring faculty disables the dedicated HoD login automatically.
    User.objects.filter(pk=hod_user.pk).update(is_active=True)
    accounts.update_hod_branches(admin, appt, branches=[], expected_owners=accounts.branch_owner_map())
    f_hod.refresh_from_db()
    academics.change_faculty_status(admin, f_hod, Faculty.Status.RETIRED)
    hod_user.refresh_from_db()
    assert not hod_user.is_active
