# APMS Backend (Django)

Server-rendered modular monolith for the Academic Project Management System
(see `../analysis/academic_project_management_complete_architecture.md`).
The UI uses the Tabler layout from `../frontend`.

## Quick start (development)

```bash
make setup        # venv + dev dependencies
make migrate      # on var/pg when it exists (see PostgreSQL below), else var/dev.sqlite3
.venv/bin/python manage.py create_demo_data --reset  # development only: the stakeholder walkthrough
make run          # http://127.0.0.1:8000/
make check        # lint + tests + Django system/deploy checks
```

`create_demo_data` builds IV CSE Section II halfway through the semester (four Batches, one of each kind of
project, each at a different point), five more Sections with Review 1 released, and the announcements,
resources, questions, achievements and reminders around them. Dates count from the day it runs. `--reset`
empties the database first; `--full` adds every Year, Branch and Section (about 12,000 students). The
presenter script is `docs/demo-walkthrough.md`. The step commands it runs (`create_demo_users`,
`create_demo_semester`, `create_demo_cohorts`, `create_demo_batches`) still work on their own, and
`create_demo_results` instead runs Reviews 1–3 to the end and completes every project.

Demo users (password `Demo@2026`): `EMP0001` Admin, `EMP1021` Head of Projects,
`EMP1021F` the same person's Mentor + Reviewer login (the Head's login never mentors or reviews),
`EMP1088` Mentor + Reviewer, `EMP1102` Reviewer, `22CS041` Student,
`22CS099` Student who must change the default password at first sign-in.

## PostgreSQL

Development uses a project-local PostgreSQL in `var/pg`: no system service, no
password, Unix socket only, small memory settings. After installing the server once
(`sudo apt install --no-install-recommends postgresql-18`, then
`sudo systemctl disable --now postgresql`):

```bash
make db-init      # create var/pg (once)
make db-move      # optional: copy data from var/dev.sqlite3
make db-start     # after each reboot; make db-stop to stop
make test-pg      # the test suite on PostgreSQL (make test uses in-memory SQLite)
```

Dev settings use it automatically once `var/pg` exists; delete that folder to fall back to
SQLite. Production setup is in `deploy/DEPLOY.md`.

## Layout

```
config/settings/   base.py (env-driven), dev.py, test.py, prod.py
apps/core/         roles, navigation, status badges, layout context, /healthz/
apps/dashboard/    role dashboards
apps/<module>/     one Django app per functional area, added step by step
templates/         base.html + includes (sidebar = the menu, header, messages)
static/            Tabler vendor files + css/app.css
var/               local runtime data (sqlite, protected files) — not committed
```

## Conventions

- Business rules live in service functions (`apps/<module>/services.py`), not in
  views; reference the rule ID in a comment, e.g. `# BR-58`.
- Views: authenticate → authorise (role + assignment + state) → call service → render.
- Status labels: `{% load apms %}{% status_badge "Approved" %}`.
- Permissions: register each action once in the owning module's `policies.py`,
  then call `require(user, "milestone.approve", obj)` in the view or service.
  Checks run signed in → role → scope (assignment) → state; unregistered actions
  are denied; Admin skips role/scope but not state. In templates:
  `{% load permissions %}{% can_do "milestone.approve" obj as allowed %}`.
- Audit: `apps.audit.services.record(user, "result.release", obj, old=..., new=...)`
  for every high-risk action (Permission Matrix §46). Entries cannot be edited.
- Notifications: `apps.notifications.services.notify(users, type, title, message, link=...)`.
- Files: `apps.files.services.store(upload, user, area)` saves under a generated name;
  downloads only via `/files/<id>/`. A module that owns an area registers who may
  download in `apps.files.services.access_rules[area]`. Numbered histories subclass
  `apps.files.models.FileVersion` and use `services.add_version(...)`.
- Menu entries reference URL names in `apps/core/navigation.py`, grouped into the
  areas of the menu strip; an entry becomes clickable once its URL exists. Its icon
  is a drawing in `apps/core/menu_icons.json`, both plain and as a pin.

## Startup updates

Each role gets a **Your updates** modal once per sign-in, including the first switch
to that role. It shows attention items, review sessions in the next seven days and
visible unread announcements (or recent announcements when all have been read).
It closes after 40 seconds; **Keep open** stops the timer. The calendar button in
the header reopens it without a timer. Displaying updates does not mark notices read.

## Scheduled jobs

Run every 30 minutes on the server (`deploy/apms-tick.timer` does this):

```bash
.venv/bin/python manage.py apms_tick
```

It runs every job registered with `apps.core.scheduler`:

- locks Batches once a Section's Review 1 session has started (also checked live on every change)
- Milestone/TRL challenge reminder one day before the resolve-by date
- evaluation reminder one day before the evaluation deadline (or a reopened evaluation's
  correction date), to evaluators who have not submitted
- final-submission reminder one day before the deadline, to Batches that have not submitted

Each reminder is sent once per deadline; a changed deadline gets a new reminder.

## Assistant

The in-app assistant (decision D-08) answers with the Sarvam model through read-only tools that run
as the signed-in user. Configure `APMS_LLM_API_KEY` (or `APMS_LLM_API_KEY_FILE`); development reads
`../key.txt`. The Admin switches it off and sets daily limits under **Assistant**.

The assistant can shortlist projects for exhibition, incubation or proposal discussions through
`college_outcomes`, using recorded TRL, approved milestones, verified project achievements and unresolved
issues. Ask for a specific project's brief to see its definition and latest accessible mentor progress.
The shortlist includes evidence gaps and suggested next steps; it does not establish commercial viability
or government funding eligibility. Current calls and application deadlines require a supplied source.

Personal tasks include effective evaluation deadlines and whether marks can be entered now. Project and
task lookups do not initialise milestone records. Conversations are restored separately for each selected
role; failed history loads offer a retry or a new chat.
The latest successful answer offers up to three clickable follow-up questions based on its lookup topic
and the selected role. They continue the same conversation and respect the daily question limit.

```bash
.venv/bin/python manage.py apms_ask 22CS041 "What is my rank?"   # one question, with the tools used
make eval-live                      # 46 English and Telugu questions on a throwaway database
APMS_EVAL_ONLY=te-,S-why make eval-live                          # only some cases
```

`make check` runs the question set's tool checks without the model. `make eval-live` sends every
question to Sarvam (about 250,000 tokens), writes a report to `var/assistant-eval/` and fails on any
leak. Run it before a release and read the answers, not only the pass count.

## Deployment

`deploy/DEPLOY.md` covers the server: PostgreSQL, Gunicorn, Nginx limited to the college
network, systemd units, backups and restore. `loadtest/locustfile.py` simulates 100 users.

## Configuration

See `.env.example`. Required in production: `DJANGO_SECRET_KEY`, `DATABASE_URL`,
`DJANGO_ALLOWED_HOSTS`. Uploaded files are stored under `APMS_FILE_ROOT` and are
served only through authorised views.
