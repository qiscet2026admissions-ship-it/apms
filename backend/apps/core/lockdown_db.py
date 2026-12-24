"""The database half of the emergency lockdown.

On the live server APMS signs in to PostgreSQL as its own login, which acts as the ordinary one (`ALTER ROLE ... SET
role`). Locking takes the right to sign in away from the ordinary login and ends its connections; PostgreSQL keeps
that across restarts. Other databases (tests, SQLite) have no logins to block.
"""

import time

from django.db import connection, connections

END_WAIT = 5  # seconds for ended connections to go away


class DatabaseLockError(Exception):
    """The database could not be blocked; the message is shown to the Admin."""


class _Control:
    """A connection of its own, acting as APMS's login instead of the ordinary one."""

    def __enter__(self):
        self.db = connections.create_connection("default")
        self.cursor = self.db.cursor()
        self.cursor.execute("SELECT session_user, current_user")
        self.own, self.ordinary = self.cursor.fetchone()
        self.cursor.execute("SET ROLE NONE")
        return self

    def __exit__(self, *exc):
        self.db.close()

    def set_login(self, allowed):
        name = self.db.ops.quote_name(self.ordinary)
        self.cursor.execute(f"ALTER ROLE {name} {'LOGIN' if allowed else 'NOLOGIN'}")

    def end(self, login, *, this_database=False):
        where = " AND datname = current_database()" if this_database else ""
        find = f"FROM pg_stat_activity WHERE usename = %s AND pid <> pg_backend_pid(){where}"
        self.cursor.execute(f"SELECT pg_terminate_backend(pid) {find}", [login])
        deadline = time.monotonic() + END_WAIT
        while True:
            self.cursor.execute(f"SELECT count(*) {find}", [login])
            left = self.cursor.fetchone()[0]
            if not left or this_database:  # APMS's own threads reconnect straight away
                return
            if time.monotonic() > deadline:
                raise DatabaseLockError(f"{left} connections of {login} could not be ended.")
            time.sleep(0.1)


def block(end_own=False):
    """Block the ordinary login. With `end_own`, also end APMS's other connections, so unfinished work rolls back."""
    if connection.vendor != "postgresql":
        return
    with _Control() as control:
        if control.own == control.ordinary:
            raise DatabaseLockError("APMS has no database login of its own. Run the lockdown setup on the server.")
        control.set_login(False)
        control.end(control.ordinary)
        if end_own:
            connections.close_all()
            control.end(control.own, this_database=True)


def allow():
    if connection.vendor != "postgresql":
        return
    with _Control() as control:
        if control.own != control.ordinary:  # otherwise nothing can have been blocked
            control.set_login(True)


def blocked():
    """True, False, or None when this kind of database has no logins."""
    if connection.vendor != "postgresql":
        return None
    with connection.cursor() as cursor:
        cursor.execute("SELECT NOT rolcanlogin FROM pg_roles WHERE rolname = current_user")
        return cursor.fetchone()[0]
