# APMS Frontend — Tabler UI prototype

Static, clickable UI prototype for the Academic Project Management System,
built with [Tabler](https://tabler.io) 1.6.1 (Bootstrap 5) and Tabler Icons.
All pages use sample data and need no server or internet, so they work on the
college LAN.

## Run

Open `login.html` in a browser, or serve the folder:

```bash
python3 -m http.server 8080   # then visit http://localhost:8080/
```

Use the **Preview** selector in the header to switch roles
(Admin, Head, Mentor, Reviewer, Student). Menus, actions and visible data
change per role, following the Role/Permission Matrix.

## Structure

```
assets/
  vendor/            Tabler JS (copied from node_modules), Tabler CSS with explicit
                     light/dark values (tools/build-tabler-css.py), and a subset of
                     the icon font with only the icons in use (tools/subset-icons.py)
  css/app.css        Small additions: TRL bar, milestone timeline, board styles,
                     accessible ink colours, table/card header tints, and
                     .stat tiles (stat-blue | amber | red | green | neutral by meaning),
                     .table-stack (phones) / .table-stack-lg (below 992px)
  js/app.js          Shared shell: sidebar, header, context bar, role menus,
                     data-roles visibility, status badge colours
  js/batch-formation.js, evaluation.js, rankings.js   Page interactions
*.html               One file per screen
tools/build-tabler-css.py  Rebuilds vendor Tabler CSS; rerun after updating @tabler/core
tools/subset-icons.py      Rebuilds the icon subset; rerun after using a new icon
```

Page conventions:

- Each page contains only `<div class="page-wrapper">…</div>`; `app.js`
  injects the sidebar, header and footer.
- `<body data-role="head">` fixes a page to one role; `data-role="shared"`
  uses the role chosen in the preview selector.
- `data-roles="mentor head"` on any element removes it for other roles.
- `<span class="status">Approved</span>` is coloured automatically from its text.
- `<body data-context="academicYear semester year">` limits the header context
  to the dimensions a page is scoped by; leave out any the page filters itself
  (e.g. Section on Rankings). `data-context=""` hides the context bar.

## Screens

| Role | Pages |
|---|---|
| All | login, change-password, profile, notifications, announcements, rankings |
| Admin | admin-dashboard, users, master-data, promotion, academic-years, reports, audit |
| Head | head-dashboard, academic-years, semester-setup, mentor-assignment, batch-formation, reviews, rubric-builder, reviewer-assignment, result-release, issues |
| Mentor / Reviewer | faculty-dashboard (combined), batch-formation, batch, reviews, evaluation, issues |
| Student | student-dashboard, batch (tabs: milestones, progress, reviews, results, discussion, final submission) |

Interactive behaviour (client-side only):

- **Batch formation** — minimum of two students, unique Batch number, unassigned count, Mentor confirmation.
- **Evaluation** — whole-number 0..max validation, AB disables individual criteria, live totals, auto-save indicator, submit lock.
- **Rankings** — Student/Batch × Review/Final, dense ranking with tie-breaks; filters do not change rank.
- **Result release** — Section readiness and release confirmation.

## Updating Tabler

```bash
npm install
cp node_modules/@tabler/core/dist/css/tabler.min.css assets/vendor/tabler/css/
cp node_modules/@tabler/core/dist/js/tabler.min.js   assets/vendor/tabler/js/
cp node_modules/@tabler/icons-webfont/dist/tabler-icons.min.css assets/vendor/icons/
cp node_modules/@tabler/icons-webfont/dist/fonts/tabler-icons.woff* assets/vendor/icons/fonts/
```
