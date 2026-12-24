# Deploying APMS on the college server

One Ubuntu server on the college LAN runs PostgreSQL, the Django app under Gunicorn,
Nginx in front, and a 30-minute timer for scheduled jobs (Architecture §39–42, §67).

## 1. Packages and user

```bash
sudo apt update
sudo apt install -y python3-venv python3-dev postgresql nginx git
sudo useradd --system --home /opt/apms --shell /usr/sbin/nologin apms
sudo mkdir -p /opt/apms /srv/apms/{files,static,backups} /etc/apms
sudo chown -R apms:apms /opt/apms /srv/apms
```

## 2. Database

```bash
sudo -u postgres createuser --pwprompt apms        # choose a strong password
sudo -u postgres createdb --owner apms apms
```

## 3. Application

```bash
sudo -u apms git clone <repository> /opt/apms        # or copy the project folder
cd /opt/apms/backend
sudo -u apms python3 -m venv .venv
sudo -u apms .venv/bin/pip install -r requirements.txt
sudo cp deploy/apms.env.example /etc/apms/apms.env
sudo nano /etc/apms/apms.env                         # secret key, hosts, database password, assistant key
sudo chown root:apms /etc/apms/apms.env && sudo chmod 640 /etc/apms/apms.env

run() { sudo -u apms env $(sudo cat /etc/apms/apms.env | xargs) DJANGO_SETTINGS_MODULE=config.settings.prod .venv/bin/python manage.py "$@"; }
run migrate
run collectstatic --noinput
run check --deploy
run createsuperuser                                  # the first Admin: Employee ID, name, password
```

## 4. Services

```bash
sudo cp deploy/apms.service deploy/apms-tick.service deploy/apms-tick.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now apms apms-tick.timer
sudo cp deploy/nginx-apms.conf /etc/nginx/sites-available/apms
sudo ln -s /etc/nginx/sites-available/apms /etc/nginx/sites-enabled/apms
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```

Edit the `allow` lines in the Nginx file to match the college network. Requests from
anywhere else are refused (BR-313).

## 5. Check

```bash
curl -s http://apms.college.local/healthz/           # {"status": "ok", "database": "ok"}
systemctl list-timers apms-tick.timer
journalctl -u apms -f                                # application log
```

## Using apms.local on Windows

The server's hosts file affects only that computer. The optional `APMS-mDNS` service advertises
`http://apms.local/` on each selected LAN using that adapter's own address. Clients must support
[multicast DNS](https://datatracker.ietf.org/doc/html/rfc6762#section-3). For other subnets or Wi-Fi that blocks
multicast, use a campus DNS record under the college's domain.

Keep `DJANGO_ALLOWED_HOSTS` in `apms.env` and the APMS Windows service in sync. An explicit list should include
both IPs, `apms.local` and any campus DNS name. With `*`, [Django accepts any valid hostname](https://docs.djangoproject.com/en/6.1/ref/settings/#allowed-hosts)
and uses the supplied name in absolute links. Restart APMS after changing the service setting.

From `C:\apm\backend`, install the publisher's packages into a separate folder.

```powershell
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: --target .\var\mdns-packages `
    zeroconf==0.154.1 ifaddr==0.2.0
```

In an administrator PowerShell window, install the publisher using the server's static IPv4 addresses.
Repeat this step after updating Python or changing the addresses.

```powershell
cd C:\apm\backend
$pythonHome = .\.venv\Scripts\python.exe -c "import sys; print(sys.base_prefix)"
.\deploy\mdns\setup.ps1 -Address '10.10.10.38','192.168.99.240' `
    -PythonHome $pythonHome -Packages C:\apm\backend\var\mdns-packages
```

From a different device on each LAN, open `http://apms.local/healthz/` and check that both status values are
`ok`. Check `C:\Program Files\APMS-mDNS\errors.log` if the publisher fails. To disable it while leaving IP access
in place, stop the service, set its startup type to Disabled and disable the `APMS-mDNS` firewall rule.

## Assistant

Put the Sarvam key in `APMS_LLM_API_KEY` in `/etc/apms/apms.env` and restart (`sudo systemctl restart apms`).
The server needs outbound HTTPS to `api.sarvam.ai`; nothing else leaves the campus. Leave the key empty to
hide the assistant. The Admin switches it off and sets daily limits under **Assistant** in the menu.

## Backups (BR-307)

Admin → **Backups** → **Create Backup**, or on the server:

```bash
run apms_backup                                      # writes /srv/apms/backups/apms-backup-<date>.tar.gz
```

Each archive holds `database.sql` (pg_dump), every uploaded file and `manifest.json`.
Copy archives to a disk kept away from the server. Automatic backups are not required
(BR-308); to add one, schedule `apms_backup` with another systemd timer or cron.

### Restoring (BR-309)

Admin → **Backups** → **Restore** beside the backup. To use an archive kept elsewhere, copy it into
`APMS_BACKUP_ROOT` under its original name first. The current data is backed up before it is replaced.

If the portal does not open, restore by hand:

```bash
sudo systemctl stop apms
tar -xzf apms-backup-<date>.tar.gz -C /tmp/restore
sudo -u postgres dropdb apms && sudo -u postgres createdb --owner apms apms
sudo -u apms psql apms < /tmp/restore/database.sql
sudo rsync -a --delete /tmp/restore/files/ /srv/apms/files/
sudo systemctl start apms
```

## Updating

```bash
cd /opt/apms && sudo -u apms git pull
cd backend && sudo -u apms .venv/bin/pip install -r requirements.txt
run migrate && run collectstatic --noinput
sudo systemctl restart apms
```

`collectstatic` must run on every release: static files get content-hashed names
(`app.<hash>.css`) so browsers load new CSS and JavaScript at once, and pages fail with
"Missing staticfiles manifest entry" until it has run.

```bash
```

## Emergency lockdown (BR-329, Windows server)

Without this setup the feature is off and its page does not exist. In PowerShell opened as administrator:

```powershell
cd C:\apm\backend\deploy\lockdown
.\setup.ps1                    # asks for the PostgreSQL administrator (postgres) password
Restart-Service APMS-Nginx, APMS
```

Then install `C:\apm\data\lockdown\tls\apms-certificate.crt` as a trusted root certificate on each device the Admin
uses, open `https://10.10.10.38/lockdown/` and set the passphrase. The certificate lasts 825 days. To renew it, delete
the `tls` folder, run `setup.ps1` again, restart `APMS-Nginx` and install the new certificate.

| Problem | Do |
| --- | --- |
| APMS cannot sign in to the database, or `database-url` is lost | `.\setup.ps1 -DatabaseOnly`, then `Restart-Service APMS`. A lock stays on. |
| The page says the lock file cannot be read | APMS is open. Check that SYSTEM can read `C:\apm\data\lockdown\state.json`. |
| The feature must be removed | `.\undo.ps1`, which refuses while APMS is locked. |

While APMS is locked, `env.ps1` and the management commands cannot reach the database.

`permissions.ps1` lists who can open and change `C:\apm`. With `-Apply` only Windows administrators, the services and
the WebConfig account keep access; `-Undo` reverses it.

## Office previews (Windows server)

The in-app viewer shows PDFs, images, text and ZIP lists without any setup. Word, PowerPoint and Excel files need
LibreOffice and the converter service; without them the viewer offers the download. Install LibreOffice, then in
PowerShell opened as administrator:

```powershell
cd C:\apm\backend\deploy\preview
.\setup.ps1
Restart-Service APMS
```

| Problem | Do |
| --- | --- |
| "Previews of Office files aren't available right now." | `Restart-Service APMS-Preview`. Its errors are in `C:\ProgramData\apms-preview\outbox\converter.log`. |
| A file that should open is reported as damaged | Delete the matching `.failed` file, or all of them, in `backend\var\previews`. |
| LibreOffice was moved, or `converter.py` changed in a release | Run `setup.ps1` again. |
| Previews must be removed | `.\undo.ps1`, then `Restart-Service APMS`. |

The converter is kept off the network only while Windows Firewall is on; `setup.ps1` warns when it is not. Even then it can
reach programs on the same PC, such as APMS and PostgreSQL, which ask for a login.

Stored previews (`APMS_PREVIEW_CACHE`, at most 2 GB) are not part of backups and can be deleted at any time.

## Windows Firewall (Windows server)

In PowerShell opened as administrator, at a quiet time:

```powershell
cd C:\apm\backend\deploy
.\firewall.ps1           # lists what stays open; changes nothing
.\firewall.ps1 -Apply    # on for 15 minutes, then off again by itself
.\firewall.ps1 -Keep     # after APMS opened from another computer: stays on
```

`-Undo` puts it back. APMS (80, 443) and Remote Desktop (3389) stay open. PostgreSQL (5432) closes to other computers;
it already refuses them. Blocked connections are listed in `C:\Windows\System32\LogFiles\Firewall\pfirewall.log`.

## HTTPS (optional on the LAN)

If the college has a certificate, add a `listen 443 ssl` server block in Nginx and set
`APMS_HTTPS=true` in `/etc/apms/apms.env`; cookies then become secure-only and HTTP
redirects to HTTPS.

## Load test

```bash
.venv/bin/locust -f loadtest/locustfile.py --host http://<server> --headless -u 100 -r 1 -t 3m
```

Baseline (4-core laptop, SQLite copy of development data, 4 Gunicorn workers, Locust on
the same machine, 100 users arriving one per second): 3,576 requests, no failures; page
median 86–250 ms, 95th percentile 0.5–1.1 s. Signing in takes 1.6 s median because password
hashing is deliberately slow (about 1.2 s of CPU per sign-in); a burst of 100 sign-ins within
ten seconds queues for up to 30 s on 4 cores. Expect better figures on PostgreSQL and a
dedicated server.
