# Keep the emergency lockdown inside APMS

One designated Admin can shut every other account out of APMS and its database ([BR-329 to BR-332](../../analysis/academic_project_management_business_rules.md)). The lock runs inside APMS. A separate Windows service with a monitor was rejected, because a failure of that service would have opened the portal during an emergency.

The state is a file outside the database and the backups, so a restore cannot change it. If the file cannot be read, APMS opens: the user chose availability over a permanent lockout.

On the live server APMS signs in to PostgreSQL as `apms_service`, which acts as `apms`. Locking removes the right to sign in from `apms`, the login used by scripts. Blocking a login that APMS itself used would have needed a second login anyway, and a switch between them during the emergency.

The designated Admin uses an https address beside the existing http one, because the two secrets would otherwise cross the network unencrypted. The two addresses use separate session cookies.

Windows administrators and PostgreSQL superusers can get around the lock.
