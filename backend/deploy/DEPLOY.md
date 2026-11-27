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

### Restoring (manual, BR-309)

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
