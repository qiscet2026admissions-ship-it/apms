import io

import pytest
from django.conf import settings as django_settings
from django.core.management import call_command
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.academics import services as academics
from apps.audit.models import AuditLog
from apps.core import lockdown, lockdown_db, restore, roles
from apps.core.permissions import ActionNotAllowed

PASSWORD, PHRASE = "pass-12345", "seven quiet green rivers"
SECRETS = {"password": PASSWORD, "passphrase": PHRASE}
PAGE, LOGIN, STEP2 = "/lockdown/", "/login/", "/login/passphrase/"


@pytest.fixture
def folder(tmp_path, settings, monkeypatch):
    settings.APMS_LOCKDOWN_ROOT = str(tmp_path)
    monkeypatch.setenv("APMS_BACKUP_ROOT", str(tmp_path / "backups"))
    for name, value in {"_last_seen": None, "_retry_at": 0.0, "database_problem": ""}.items():
        monkeypatch.setattr(lockdown, name, value)
    return tmp_path


@pytest.fixture
def db_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(lockdown_db, "block", lambda end_own=False: calls.append("block"))
    monkeypatch.setattr(lockdown_db, "allow", lambda: calls.append("allow"))
    return calls


@pytest.fixture
def admin(folder, make_user):
    user = make_user("ADMIN1", roles=[roles.ADMIN])
    lockdown.set_up(user, PASSWORD, PHRASE, PHRASE)
    return user


@pytest.fixture
def client_factory():
    return Client


def sign_in(client, login_id, *, secure=True, password=PASSWORD):
    return client.post(LOGIN, {"username": login_id, "password": password}, secure=secure)


def act(client, action, **data):
    return client.post(PAGE, {"action": action, **SECRETS, **data}, secure=True)


def inside(client, *, secure=True):
    """Whether the client is signed in, going by a page every signed-in person can open."""
    return client.get("/account/profile/", secure=secure).status_code == 200


def codes():
    return list(
        AuditLog.objects.filter(action_code__startswith="lockdown.")
        .order_by("pk")
        .values_list("action_code", flat=True)
    )


def lock_out(client, admin):
    assert sign_in(client, admin.login_id).status_code == 302
    response = act(client, "lock")
    assert "APMS is locked" in response.content.decode()


def test_off_until_the_server_is_set_up(client, make_user):
    assert not django_settings.APMS_LOCKDOWN_ROOT
    client.force_login(make_user(roles=[roles.ADMIN]))
    assert client.get(PAGE).status_code == 404
    assert PAGE not in client.get(reverse("core:backups")).content.decode()


def test_set_up_lock_sign_in_and_unlock(client, folder, make_user, db_calls):
    make_user("ADMIN1", roles=[roles.ADMIN])
    sign_in(client, "ADMIN1")
    assert "Set passphrase" in client.get(PAGE, secure=True).content.decode()
    assert act(client, "set_up", again=PHRASE).status_code == 302
    saved = (folder / "state.json").read_text()
    assert PHRASE not in saved and PASSWORD not in saved

    assert "APMS is locked" in act(client, "lock").content.decode()
    assert db_calls[-1] == "block" and lockdown.is_locked() and not inside(client)

    assert sign_in(client, "ADMIN1").url == STEP2
    assert not inside(client)
    sign_in(client, "ADMIN1")
    assert "not correct" in client.post(STEP2, {"passphrase": "wrong"}, secure=True).content.decode()
    assert client.post(STEP2, {"passphrase": PHRASE}, secure=True).url == PAGE
    assert inside(client)
    assert "Unlock APMS" in client.get(PAGE, secure=True).content.decode()

    assert act(client, "unlock").status_code == 302
    assert db_calls[-1] == "allow" and not lockdown.is_locked() and inside(client)
    assert codes() == [f"lockdown.{c}" for c in ("set_up", "lock", "wrong_secret", "sign_in", "unlock")]


@pytest.mark.parametrize("role", roles.ALL_ROLES)
def test_every_other_account_is_signed_out_and_refused(client, client_factory, admin, make_user, role):
    other = make_user("OTHER", roles=[role])
    theirs = client_factory()
    theirs.force_login(other)
    assert inside(theirs, secure=False)
    lock_out(client, admin)
    assert not inside(theirs, secure=False)
    for secure in (True, False):
        right, wrong = sign_in(theirs, "OTHER", secure=secure), sign_in(theirs, "OTHER", secure=secure, password="no")
        assert right.status_code == wrong.status_code == 200
        text = "Login ID or password is incorrect."
        assert text in right.content.decode() and text in wrong.content.decode()
        assert "lock" not in right.content.decode().lower().replace("block", "").replace("clock", "")
        assert not inside(theirs, secure=secure)


def every_route(patterns=None, prefix=""):
    for p in patterns or get_resolver().url_patterns:
        route = prefix + str(p.pattern)
        if isinstance(p, URLResolver):
            yield from every_route(p.url_patterns, route)
        elif isinstance(p, URLPattern):
            yield route


def fill(route):
    """A path that matches the route, with 1 or "x" for its values."""
    import re

    route = re.sub(r"<(?:(\w+):)?\w+>", lambda m: "1" if m[1] == "int" else "x", route)
    return "/" + re.sub(r"\(\?P<\w+>[^)]*\)|[\^$\\]", "", route)


def test_no_address_answers_a_stale_session_while_locked(client, client_factory, admin, make_user, db_calls):
    """Sessions are recreated after the lock here, as if one had survived it."""
    lock_out(client, admin)
    paths = {fill(r) for r in every_route()} - {"/healthz/", LOGIN, STEP2}
    assert len(paths) > 150
    theirs = client_factory()
    for user in (make_user("OTHER", roles=[roles.ADMIN], is_staff=True, is_superuser=True), admin):
        for number, path in enumerate(sorted(paths)):
            if number % 40 == 0:
                theirs.force_login(user)
            for response in (theirs.get(path), theirs.post(path)):
                assert response.status_code == 302 and response.url.startswith(LOGIN), path


def test_the_designated_admin_uses_only_the_secure_address(client, admin):
    assert "incorrect" in sign_in(client, "ADMIN1", secure=False).content.decode()
    client.force_login(admin)
    assert not inside(client, secure=False)
    client.post("/django-admin/login/", {"username": "ADMIN1", "password": PASSWORD})
    assert not inside(client, secure=False)
    assert sign_in(client, "ADMIN1").status_code == 302 and inside(client)


def test_the_two_addresses_never_share_a_session(client, make_user):
    make_user("OTHER", roles=[roles.HEAD])
    response = sign_in(client, "OTHER")
    cookie = response.cookies["__Host-sessionid"]
    assert cookie["secure"] and cookie["httponly"] and cookie["path"] == "/" and "sessionid" not in response.cookies
    assert inside(client) and not inside(client, secure=False)
    sign_in(client, "OTHER", secure=False)
    del client.cookies["__Host-sessionid"]
    assert inside(client, secure=False) and not inside(client)


def test_five_wrong_passphrases_stop_the_step_even_for_the_right_one(client, admin, monkeypatch):
    lock_out(client, admin)
    sign_in(client, "ADMIN1")
    for _ in range(5):
        client.post(STEP2, {"passphrase": "wrong"}, secure=True)
    assert "Try again in" in client.post(STEP2, {"passphrase": PHRASE}, secure=True).content.decode()
    now = lockdown.time.time()
    monkeypatch.setattr(lockdown.time, "time", lambda: now + lockdown.TRIES_WAIT + 1)
    assert lockdown.check_passphrase(admin, PHRASE).tries == 0


def test_the_passphrase_step_needs_the_password_first_and_expires(client, admin, monkeypatch):
    lock_out(client, admin)
    assert client.post(STEP2, {"passphrase": PHRASE}, secure=True).url == LOGIN
    sign_in(client, "ADMIN1")
    assert client.post(STEP2, {"passphrase": PHRASE}).url == LOGIN  # the plain address
    from apps.accounts import views

    now = views.time.time()
    monkeypatch.setattr(views.time, "time", lambda: now + views.PENDING_TIME + 1)
    assert client.post(STEP2, {"passphrase": PHRASE}, secure=True).url == LOGIN


@pytest.mark.parametrize("wrong", [{"password": "no"}, {"passphrase": "no"}])
def test_wrong_secrets_neither_lock_nor_unlock(client, admin, wrong):
    sign_in(client, "ADMIN1")
    assert lockdown.WRONG in act(client, "lock", **wrong).content.decode() and not lockdown.is_locked()
    act(client, "lock")
    with pytest.raises(lockdown.LockdownError, match="not correct"):
        lockdown.unlock(admin, **{**SECRETS, **wrong})
    assert lockdown.is_locked()


@pytest.mark.parametrize(
    ("phrase", "again", "message"),
    [
        ("too short", "too short", "at least 15"),
        (PHRASE, PHRASE + "x", "not the same"),
        ("p" * 15, "p" * 15, "different"),
    ],
)
def test_a_weak_or_mistyped_passphrase_is_refused(folder, make_user, phrase, again, message):
    user = make_user(roles=[roles.ADMIN])
    user.set_password("p" * 15)
    with pytest.raises(lockdown.LockdownError, match=message):
        lockdown.set_up(user, "p" * 15, phrase, again)
    assert lockdown.current() is None


def test_another_admin_can_neither_take_over_nor_use_it(client, admin, make_user):
    make_user("ADMIN2", roles=[roles.ADMIN])
    sign_in(client, "ADMIN2")
    assert "designated Admin" in client.get(PAGE, secure=True).content.decode()
    for action in ("set_up", "lock", "change", "hand_over"):
        act(client, action, again=PHRASE, new=PHRASE, admin="1")
    assert lockdown.current().admin_id == admin.pk and not lockdown.is_locked()


def test_only_admin_opens_the_page(client, folder, make_user):
    client.force_login(make_user(roles=[roles.HEAD]))
    assert client.get(PAGE).status_code == 403


def test_the_page_does_nothing_over_http(client, folder, make_user):
    client.force_login(make_user(roles=[roles.ADMIN]))
    assert "https://testserver/lockdown/" in client.get(PAGE).content.decode()
    client.post(PAGE, {"action": "set_up", **SECRETS, "again": PHRASE})
    assert lockdown.current() is None


def test_change_passphrase_and_hand_over(client, admin, make_user):
    second = make_user("ADMIN2", roles=[roles.ADMIN])
    sign_in(client, "ADMIN1")
    new = "eight loud yellow hills"
    assert act(client, "change", new=new, again=new).status_code == 302
    with pytest.raises(lockdown.LockdownError):
        lockdown.check_passphrase(admin, PHRASE)
    assert act(client, "hand_over", passphrase=new, admin=str(second.pk)).status_code == 302
    assert not lockdown.may_set_up(admin) and lockdown.may_set_up(second)
    lockdown.set_up(second, PASSWORD, PHRASE, PHRASE)
    lockdown.lock(second, PASSWORD, PHRASE)
    assert lockdown.is_locked()


def test_a_damaged_file_opens_apms_and_locks_it_again_when_repaired(client, client_factory, admin, make_user, db_calls):
    make_user("OTHER", roles=[roles.HEAD])
    lock_out(client, admin)
    path = lockdown._path()
    good = path.read_text()
    path.write_text(good[:20])
    other = client_factory()
    assert sign_in(other, "OTHER", secure=False).status_code == 302 and inside(other, secure=False)
    assert db_calls[-1] == "allow"
    path.write_text(good)
    assert not inside(other, secure=False) and db_calls[-1] == "block"
    assert codes()[-2:] == ["lockdown.reopened", "lockdown.relocked"]


def test_a_restart_keeps_the_lock_and_applies_it_to_the_database(client, admin, db_calls, monkeypatch):
    lock_out(client, admin)
    monkeypatch.setattr(lockdown, "_last_seen", None)
    db_calls.clear()
    assert lockdown.sync().locked and db_calls == ["block"]
    lockdown.sync()
    assert db_calls == ["block"]


def test_a_failed_database_lock_keeps_the_portal_locked_and_can_be_tried_again(client, admin, monkeypatch):
    def broken(end_own=False):
        raise lockdown_db.DatabaseLockError("no login of its own.")

    monkeypatch.setattr(lockdown_db, "block", broken)
    sign_in(client, "ADMIN1")
    assert "The database is not locked" in act(client, "lock").content.decode() and lockdown.is_locked()
    monkeypatch.setattr(lockdown_db, "blocked", lambda: False)
    sign_in(client, "ADMIN1")
    client.post(STEP2, {"passphrase": PHRASE}, secure=True)
    assert "Try again" in client.get(PAGE, secure=True).content.decode()
    assert "no login of its own" in act(client, "retry").content.decode()
    monkeypatch.setattr(lockdown_db, "block", lambda end_own=False: None)
    assert act(client, "retry").status_code == 302 and not lockdown.database_problem


def test_a_failed_database_unlock_leaves_everything_locked(admin, monkeypatch):
    lockdown.lock(admin, **SECRETS)

    def broken():
        raise lockdown_db.DatabaseLockError("server gone.")

    monkeypatch.setattr(lockdown_db, "allow", broken)
    with pytest.raises(lockdown.LockdownError, match="still locked"):
        lockdown.unlock(admin, **SECRETS)
    assert lockdown.is_locked()


def test_restore_and_lock_exclude_each_other(client, admin, tmp_path):
    (tmp_path / "backups").mkdir()
    restore._marker().touch()
    with pytest.raises(lockdown.LockdownError, match="being restored"):
        lockdown.lock(admin, **SECRETS)
    assert not lockdown.is_locked()
    restore._marker().unlink()
    lockdown.lock(admin, **SECRETS)
    with pytest.raises(restore.RestoreError, match="while APMS is locked"):
        restore.restore_backup("apms-backup-20260101-090000.tar.gz", "ADMIN1")
    sign_in(client, "ADMIN1")
    client.post(STEP2, {"passphrase": PHRASE}, secure=True)
    url = reverse("core:restore", args=["apms-backup-20260101-090000.tar.gz"])
    assert client.get(url, secure=True).url == reverse("core:backups")


def test_background_jobs_stop(admin, monkeypatch):
    from apps.projects.similarity_worker import Worker

    lockdown.lock(admin, **SECRETS)
    out = io.StringIO()
    call_command("apms_tick", stdout=out)
    assert "APMS is locked" in out.getvalue()
    worker = Worker()
    monkeypatch.setattr(worker, "run_once", lambda: pytest.fail("read while locked"))
    assert worker.step() is False


def test_the_designated_admin_cannot_be_deactivated(admin, make_faculty):
    with pytest.raises(ActionNotAllowed, match="designated Admin"):
        academics._sync_sign_in(admin, False)
    admin.refresh_from_db()
    assert admin.is_active


def test_a_password_reset_does_not_change_the_passphrase(admin):
    admin.set_password("another-pass-1")
    admin.save()
    lockdown.lock(admin, "another-pass-1", PHRASE)
    assert lockdown.is_locked()
