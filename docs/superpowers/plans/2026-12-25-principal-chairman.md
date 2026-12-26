# Principal and Chairman Implementation Plan

> **For agentic workers:** run in one session with superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Add the Principal and the Chairman, each with an own login, own first page and exact access.

**Architecture:** The Principal is an HoD scope with every active branch, so the HoD's pages serve both. The Chairman gets three read-only pages and a middleware that refuses every other address. The HoD's result measures are folded by Section or by branch from one pass, so both roles read the same numbers.

**Tech Stack:** Django templates, plain CSS and JavaScript already in the project. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-25-principal-chairman-design.md`

## Global Constraints

- One migration, role names only: `makemigrations --check` stays clean.
- `NON_HOD_ROLES` keeps its five roles. No other role gains or loses anything.
- Screen only for both roles: no Excel, no print page, on any address.
- `app.css` holds no `:has(` and has a plain colour before every `oklch(from …)`.
- No change in `C:\apm` or in the running demo until the user agrees.

## Review Focus

- A Prime Batch with students of three branches: once in the college's figure, once in each branch's.
- No semester running, an empty semester, and no project with a title: each page still opens and says so.
- A project whose title or problem is very long, or holds `<script>`: shown as text, inside its card.
- An address with a made-up branch, year, page number or project: no error page, and nothing outside this semester.
- Two people typing passwords for the Principal's login at the same moment: never a sixth try.

---

### Task 1: Roles and one holder

**Files:** `apps/core/roles.py`, `apps/accounts/migrations/0005_seed_principal_chairman.py`, new `apps/accounts/leaders.py`, `apps/accounts/policies.py`; test `apps/accounts/tests/test_leaders.py`.

**Produces:** `roles.PRINCIPAL`, `roles.CHAIRMAN`, `roles.LEADERS`; `leaders.holder(role) -> User | None`; `leaders.give(actor, role, *, full_name, login_id, phone, password) -> User`; `leaders.end(actor, role) -> User | None`; action `leader.manage` (Admin).

- [ ] Tests: neither role shares a login with any other, in both directions; only Admin may give or end; the old login is off, role-less and signed out; shortlists shared with the old Chairman reach the new one; bad Login IDs and weak passwords are refused with nothing saved.

### Task 2: Admin's page

**Files:** `apps/accounts/forms.py`, new `apps/accounts/leader_views.py`, `apps/accounts/urls.py`, templates `accounts/leaders.html` and `accounts/leader_form.html`, `apps/core/navigation.py`.

**Produces:** `/principal-chairman/` (`accounts:leaders`), `/principal-chairman/<role>/` (`accounts:leader_give`), `/principal-chairman/<role>/end/` (`accounts:leader_end`, POST).

- [ ] Tests: empty, one and both holders; the form names the login it replaces; Head and others are refused.

### Task 3: Password tries

**Files:** new `apps/accounts/sign_in_limit.py`, `apps/accounts/forms.py`, `apps/accounts/refusals.py`; test `apps/accounts/tests/test_sign_in_limit.py`.

**Produces:** `sign_in_limit.locked_row(login_id) -> User | None`, `minutes_left(user, now=None) -> int`, `count_wrong(user)`.

- [ ] Tests: the fifth wrong password stops the right one; 15 minutes or Admin's reset opens it; a sign-in starts the count again; other roles are never stopped; capitals typed wrongly are not counted.

### Task 4: Access

**Files:** `apps/accounts/middleware.py` (`ChairmanPagesMiddleware`), `config/settings/base.py`, the policies and views listed in the spec, `apps/batches/hod_scope.py`; test `apps/core/tests/test_principal_chairman_access.py`.

**Produces:** `hod_scope.is_viewer(user)`; action `report.download`; action `chairman.view`.

- [ ] Tests: every route as Chairman is refused but the short list; every POST as Principal changes no project record; no route gives either role a file to download by `format` or `export`; an announcement to everyone reaches the Principal and not the Chairman.

### Task 5: The Principal's pages

**Files:** `apps/dashboard/hod_results.py`, new `apps/dashboard/principal.py`, `apps/dashboard/hod_views.py`, `views.py`, `urls.py`; templates `dashboard/principal.html`, `hod.html`, `_hod_bar.html`, `_hod_results.html`, `hod_section.html`, `hod_search.html`, `hod_mentors.html`.

**Produces:** `hod_results.by_branch(scope, rows, now=None) -> list[Card]`; `principal.context(scope)`; `/hod/branches/<pk>/` (`dashboard:branch`).

- [ ] Tests: each branch's value equals the figure of that branch's own HoD page, with Prime Batches, a student who moved, released marks and personal achievements in the data; the number of queries does not grow with branches.

### Task 6: The Chairman's pages

**Files:** new `apps/dashboard/chairman.py`, `chairman_projects.py`, `chairman_views.py`, templates `dashboard/chairman.html`, `chairman_projects.html`, `chairman_project.html`, `static/css/chairman.css`.

**Produces:** `/chairman/`, `/chairman/projects/`, `/chairman/projects/<pk>/`.

- [ ] Tests: every figure against hand-counted data; each filter, tab and order; Previous and Next; never a phone number, roll number or mark in the HTML; the five lines under Review Focus.

### Task 7: Menu, header and look

**Files:** `apps/core/navigation.py`, `context_processors.py`, `templates/includes/header.html`, `sidebar.html`, `static/css/app.css`.

- [ ] Tests: the agreed areas and pages for both; the Chairman's header has no search, bell or announcements.

### Task 8: Demo, rules and Help

**Files:** `apps/accounts/management/commands/`, `docs/demo-walkthrough.md`, `analysis/` rules and matrix.

- [ ] Both logins, achievements and a Head's shortlist in the demo builder.

### Task 9: Checks

- [ ] Whole suite, lint, `makemigrations --check`; every other role's answer to every address before and after; all pages at 360 to 1920 px, keyboard, high contrast.
