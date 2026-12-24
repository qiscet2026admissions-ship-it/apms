# Emergency lockdown

**22 December 2026 · Approved with three fixes, built 23 December, not yet on live**

## Why

In an emergency, one designated Admin must be able to shut everyone else out of APMS and its database, and be the only person who can open it again. The type of emergency was not specified, so the design assumes the worst likely case: someone else's account or session cannot be trusted.

## Agreed with the user

| Subject | Decision |
| --- | --- |
| Who | One designated Admin locks and unlocks. Every other account is blocked, other Admins included. |
| Secrets | The Admin password and a separate emergency passphrase, both to lock and to unlock. |
| Forgotten passphrase | No recovery inside APMS. A password reset never changes the passphrase. |
| During the lock | The Admin can do everything except restore a backup. Backups can still be made and downloaded. |
| Everyone else | Signed out at once. The sign-in page looks normal and gives the usual "Login ID or password is incorrect." |
| Database | Ordinary connections are ended and blocked. |
| Background jobs | Stopped. |
| Where from | The college network only, never the public link. |
| Deadlines | Unchanged, even if they pass during the lock. |
| How long | Until unlocked. Restarts and updates do not end it. |
| Lock state unreadable | APMS reopens. The lock returns when the state can be read again. |
| Server | The current Windows server with PostgreSQL 17. |
| Trusted | Windows administrators of the server and PostgreSQL superusers. |

## Approaches

| Question | Option | Trade-off | Outcome |
| --- | --- | --- | --- |
| Where the lock runs | **Inside APMS** | No service to fail separately. If APMS stops, the portal is down and the database stays locked until it returns. | **Chosen** |
| | Windows service and monitor | Managed outside APMS, but a crash of the service reopens the portal. | Rejected |
| Protecting the secrets | **An https address for the Admin** | Each Admin device needs a certificate installed, or shows a warning. | **Chosen** |
| | HTTPS for everyone | Needs a domain and trusted certificate first. | Not now |
| | Plain http | Both secrets could be read on the network. | Rejected |

This replaces the "lockdown service" and "independent monitoring" parts of the pasted plan. Everything below is a proposal unless it appears in the tables above.

## Design

### Lock state

- One small file in `C:\apm\data\lockdown`, readable only by the APMS service and Windows administrators. It holds the designated Admin, the passphrase as a password hash, whether APMS is locked, since when, and a random id for this lock.
- It is outside the database, the uploaded files and the backups, so restoring a backup cannot change it.
- It is written to a temporary file and then renamed, so a power cut cannot leave half a file.
- APMS checks it on every request. When the state changes, including at startup, APMS makes the database match it.
- No file means lockdown has not been set up. An unreadable file opens both the portal and the database, and is logged as an error.

### Portal

- A check after sign-in handling covers every address, including `/django-admin/`, file downloads and JSON calls. Only `/healthz/` and the sign-in page are left out.
- While locked, a request passes only if it comes over the https address, belongs to the designated Admin, and has a session that gave the passphrase for this lock. Anything else goes to the sign-in page, as an expired session does today.
- While locked, the designated Admin's correct password leads to the passphrase page on the https address.
- Once lockdown is set up, that account signs in only at the https address, locked or not. The ordinary address gives it the usual failure message (approved fix).
- Five wrong passphrases stop further tries for 15 minutes. This step is reachable only with the right password, so a stranger cannot use it to keep the Admin out.

### Database

- The APMS service gets its own PostgreSQL login, `apms_service`, which acts as `apms`, so tables keep their present owner. Its password is in the protected folder.
- `apms`, the login in `apms.env` used by scripts, is the ordinary one. Locking sets it to `NOLOGIN` and ends its connections. Unlocking reverses that.
- PostgreSQL keeps `NOLOGIN` across restarts.
- `apms_service` gets only the extra right to change the `apms` login. It is not a superuser.

### Locking and unlocking

The order when locking:

1. Check both secrets, and that no restore is running.
2. Save the locked state, which blocks new requests.
3. Delete every session.
4. Block `apms` and end every other database connection, so unfinished work is rolled back.
5. Check the result, write the audit entry and show a confirmation page.

If step 4 fails, the portal stays locked. The page says the database is not locked and offers **Try again**.

Unlocking checks both secrets again, unblocks `apms`, saves the state and writes the audit entry.

### Background jobs

The similarity reader pauses while locked, and `apms_tick` exits without doing anything.

### Secure address

- Nginx also listens at `https://10.10.10.38`. It accepts the same private networks as today but not `127.0.0.1`. The ngrok link arrives from there, and only through the http address.
- The https address has its own secure cookies, so a session is never shared between the two addresses.
- Waitress is told to trust Nginx's https header; by default it drops it, and APMS would never recognise the secure address.
- The certificate lasts 825 days, the longest iPhones accept. After it expires the browser warns, but the address still works.
- Windows Firewall needs port 443 opened.

### Screens

Admin gets one page, **Emergency lockdown**, which works only on the https address. On the ordinary address it shows a link to the secure one.

```
Emergency lockdown                         Not locked
Locking signs everyone out and blocks all other accounts.
Only you can unlock. A forgotten passphrase cannot be reset.

Admin password         [______________]
Emergency passphrase   [______________]
                                        [ Lock APMS ]
Change passphrase
```

- While locked, the same page shows when the lock began, whether the database is locked, and **Unlock APMS**.
- The first visit sets the passphrase: at least 15 characters, typed twice, with the Admin password. The Admin who does this becomes the designated one. Only that Admin can change the passphrase or hand the role over.
- While designated, that account cannot be deactivated or lose the Admin role.

### Audit

Setup, passphrase changes, locking, unlocking, blocked sign-ins, wrong passphrases, and any reopening or relocking caused by the state file go to the existing audit log. Secrets are never logged.

## Limits

- Until `permissions.ps1 -Apply` is run, any Windows account on the server can change files under `C:\apm`, including the APMS code, and so remove the lock (approved fix).
- If the `apms_service` password file is lost, APMS cannot reach the database until `setup.ps1 -DatabaseOnly` gives it a new password. A lock stays on (approved fix).
- Backups already downloaded or copied elsewhere are not protected.
- A password typed at the http address still crosses the network unencrypted, even though the sign-in is refused. The Admin changes their password once after setup.

## Non-goals

Encrypting the database, https for all users, Ubuntu support, extending deadlines, and limiting sign-in attempts outside the passphrase step.

## Verification

- Automated: every role against every route while locked, old sessions, http and https, wrong secrets, the attempt limit, blocked restore, paused jobs, and missing, damaged and recovered state files.
- On a throwaway PostgreSQL 17 with made-up users: blocking `apms`, ending connections, restarting while locked, backup and restore through `apms_service`, and a failed database step.
- In a browser on desktop and phone sizes: set up, lock, sign in, work, unlock.
- Live is never locked as a test unless the user agrees a time.

## Release

One-time steps on the server, each needing the user's approval: create `apms_service` (asks for the PostgreSQL superuser password), create the protected folder and certificate, update Nginx, open port 443, point the service at its new login, and restart. No tables change. The business rules, SRS, permission matrix, `DEPLOY.md` and a decision record are updated with the build.
