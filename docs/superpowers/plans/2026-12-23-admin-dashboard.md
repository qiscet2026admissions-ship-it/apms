# Admin Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline, in this session). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Admin dashboard starts work: what is stuck, a person's record in one search, recent record changes, and every Section as a tile.

**Architecture:** `workspace.offerings_for` (made fast first) feeds everything about Sections. Three small modules in `apps/dashboard` build the page: `admin_home` (attention, tiles, sign-in bars, reminder), `people` (search) and `record_changes`. Updates reads the same attention list. The search is a plain form to All Users that `find-person.js` turns into results in place.

**Tech Stack:** Django 6.1 templates, Tabler, plain JavaScript. SQLite on the demo and in tests, PostgreSQL on live.

**Spec:** `docs/superpowers/specs/2026-12-23-admin-dashboard-design.md` (approved). Drawing: `.superpowers/brainstorm/admin-dashboard/admin-dashboard.html`.

## Global Constraints

- No migration and no new dependency. Permissions, approval rules, the 24-hour reminder rule, the Head's dashboard and the top-bar search do not change.
- One screen at 1366 × 768 while no search is open. Each figure appears once.
- Red holds up a Section, amber waits without blocking one, green is done. Red tiles also have a cut corner.
- A count of records opens a list with the same number. Everything except the instant results works without JavaScript.
- No commits. `main` holds other uncommitted work: re-read a file before editing it and change only the lines a task names.
- Tests, from `backend`: `.venv/Scripts/python.exe -X utf8 -m pytest <path> -p no:cacheprovider`.
- Restarting the demo is approved. Live gets read-only checks only.

## Review Focus

1. An account with no student or faculty record, such as an HoD login: the search shows its role and only Reset password. (Task 4)
2. `&`, `%` or `<` typed in the search: the link to All Users carries the same text, and nothing typed runs as HTML. (Task 4)
3. A `next` address on another site: ignored, and the page returns where it did before. (Task 3)
4. A change whose record has since been deleted, such as a removed Batch member: the line still says what changed and who did it. (Task 6)
5. A Section whose Review 1 has started while its Batches are open: its Mentors are not on the Remind button, because the server would not remind them. (Task 7)

### Task 1: A fast list of Sections

**Files:** Modify `apps/batches/workspace.py` (`offerings_for`). Test `apps/batches/tests/test_offerings_query.py`.

**Produces:** the same `offerings_for(user) -> (offerings, not_started)`, with `batch_count`, `member_count`, `placed`, `removed` and `invalid_batches` each from its own subquery.

- [ ] Failing test `test_sections_are_counted_without_joining_every_member`: in the captured SQL, `'LEFT OUTER JOIN "batches_batchmember" ON'` is absent. The join repeats the slow subqueries once per member.
- [ ] `test_section_counts_match_a_count_by_hand`: Sections with two Batches and two Mentors, with a one-student Batch, with a removed student still Active, and with no Batch.
- [ ] Implement, run `apps/batches/tests`, then compare old and new on live, read-only.

### Task 2: Never signed in

**Files:** Modify `apps/academics/views.py` (`student_list`, `faculty_list`), `templates/academics/student_list.html`, `templates/academics/faculty_list.html`. Test `apps/academics/tests/test_never_signed_in.py`.

**Produces:** `?signin=never` on `academics:student_list` and `academics:faculty_list`; it combines with the other filters.

- [ ] Failing tests: only people whose `last_login` is empty are listed; the choice stays selected and stays in the page links; another value lists everyone; Faculty shows each phone as a `tel:` link, and nothing for a person without one.
- [ ] Implement and run `apps/academics/tests`.

### Task 3: Back to where the fix started

**Files:** Modify `apps/core/navigation.py`, `apps/achievements/views.py` (use the shared helper), `apps/academics/views.py` (student and faculty edit and status), `apps/academics/correction_views.py`, `apps/core/corrections.py`, `apps/accounts/views.py` (`reset_password`), `templates/accounts/reset_password.html`, `apps/core/views.py` (`backups`), `apps/batches/views.py` (`formation_index` POST). Test `apps/core/tests/test_return_to.py`.

**Produces:** `navigation.safe_next(request) -> str`, the `next` address when it is on this site, else `""`. `corrections.serve(..., done="")`, where a saved correction goes; `back` stays the Cancel link.

- [ ] Failing tests, one per page: with `?next=/` a save goes to `/`; without it, to the page it goes to today; with `?next=https://example.com/`, also to today's page. The correction page keeps `next` on its links. Cancel on Reset password follows `next`.
- [ ] Implement and run `apps/core/tests apps/academics/tests apps/accounts/tests apps/achievements/tests`.

### Task 4: Find a person

**Files:** Create `apps/dashboard/people.py`, `templates/dashboard/_people_found.html`. Modify `apps/dashboard/urls.py`, `apps/dashboard/views.py`. Test `apps/dashboard/tests/test_find_person.py`.

**Consumes:** `safe_next` pages (Task 3).

**Produces:** `people.find(query, semester, limit=5, now=None) -> (rows, total)`. A row has `name`, `login_id`, `place`, `batch` (`number`, `url`) or `None`, `status` (empty when Active), `signed_in`, `actions` (`label`, `url`). Route `dashboard:find_person`, `GET /dashboard/find-person/?q=`, an HTML fragment, behind `require(user, "user.reset_password")`.

- [ ] Failing tests: found by name, roll number and employee ID; an exact ID first, then names with a word that starts with the text; five at most, then "See all 7 in All Users", and that page lists 7; a student shows "IV Year · CSE · Section II" and links Batch 1, or says "No Batch" when the Year needs a project; a Mentor shows "Mentor in 2 Sections"; status only when not Active; "Never signed in", "Signed in today", "Signed in 21 Dec"; actions carry `next=%2F`; Review Focus 1 and 2; fewer than two characters finds nobody; the Head gets 403; the same number of queries for one result and for five.
- [ ] Implement and run.

### Task 5: One list of what needs Admin

**Files:** Create `apps/dashboard/admin_home.py`. Modify `apps/core/updates.py`, `apps/core/roles.py`. Test `apps/dashboard/tests/test_admin_attention.py`.

**Produces:** `admin_home.next_steps(offerings) -> list[(offering, assignment, task_key)]`, the Mentors with the next step in each Section, under the keys `services.remind_mentors` uses. `admin_home.attention(user, semester, offerings, now=None) -> list[dict]` with `key`, `n` (or `None`), `tone` (`bad` or `wait`), `text`, `detail`, `link`, `action`, `post`; red rows first, then the order of the spec's table.

- [ ] Failing tests, one per row of the spec's table: absent when clear, then `n`, `tone`, `text`, `detail` and the number on the linked page. Feedback counts new reports and links `?status=OPEN`, because the default list also holds reports already dealt with; replies already notify Admin. Reopen rows only while the Section can still be reopened. Faculty row red with "1 Section is waiting for them", amber without.
- [ ] Failing tests for Updates: the same rows as titles ("7 students without a Batch"), and it no longer opens by itself for Admin.
- [ ] Implement: `_admin_attention` converts these rows, the per-achievement items stay for Mentors only, `ADMIN` joins `MANUAL_UPDATES`. Run with `apps/core/tests apps/assistant/tests`.

### Task 6: Recent changes to records

**Files:** Create `apps/dashboard/record_changes.py`. Test `apps/dashboard/tests/test_record_changes.py`.

**Produces:** `record_changes.recent(limit=4, now=None) -> list[dict]` with `what`, `whose`, `who`, `at`, `when` ("14:14", "21 Dec", "21 Dec 2025"). `record_changes.CHANGES` maps each audit code to its wording and noun.

- [ ] Failing tests: record, password, role and Batch membership changes appear with whose record it was; project work does not; several in a row by one person read "3 students", while three changes to one record name that record; an import reads "240 students"; Review Focus 4; every code in `CHANGES` is one the code base records.
- [ ] Implement and run.

### Task 7: Section tiles, sign-in bars and the reminder

**Files:** Modify `apps/dashboard/admin_home.py`, `apps/reviews/scheduling.py`. Test `apps/dashboard/tests/test_admin_sections.py`.

**Produces:** `section_tiles(offerings) -> {"years": [{"year", "branches": [{"code", "cells": [{"label", "tone", "tip", "name", "url"}]}]}], "legend": [{"n", "text", "tone", "url"}]}`. `signed_in(offerings) -> [{"year", "n", "total", "share", "url"}]`. `reminder(offerings, now=None) -> {"due": int} | {"told": int, "when": str} | None`. `scheduling.sections_started(offering_ids, now=None) -> set[int]`, which `review_one_started` now uses.

- [ ] Failing tests: tone and tip for each kind of tile; a Section without a Batch page opens its set-up page; legend counts equal the filtered Batches page; a bar's missing students equal the list it opens; `due` equals what `services.remind_mentors` then sends; straight after, `told` and "today at 09:29"; `None` when nobody has a next step; Review Focus 5.
- [ ] Implement and run with `apps/reviews/tests`.

### Task 8: The page

**Files:** Create `static/js/find-person.js`. Rewrite `templates/dashboard/admin.html`. Modify `static/css/dashboard.css` (`.adm-*` from the drawing replaces `.sgrid-*`), `apps/dashboard/views.py`, `apps/dashboard/services.py` (drop `admin`), `apps/dashboard/viz.py` (drop `section_grid`, `GRID_STATES`, `group_activity`, `GROUPED`). Delete `templates/dashboard/_section_grid.html`. Tests `apps/dashboard/tests/test_admin_page.py`, and the pinned ones in `test_dashboards.py`, `test_dashviz.py`, `test_feedback.py`.

**Consumes:** Tasks 4 to 7. **Produces:** `admin_home.context(user) -> dict`.

- [ ] Failing tests: the heading's two counts and backup age, which leaves the heading while the backup row is there; the backup row posts; "Nothing needs your attention."; no Sections box and no bars between semesters; the search form works as a plain link to All Users; Remind posts to Batches with `next=/` and asks first; query count does not grow with Sections.
- [ ] Implement. The script drops late answers, reloads when the sign-in has expired, and on failure points to All Users.
- [ ] Run `apps/dashboard/tests`.

### Task 9: Full check, demo, notes

**Files:** Create `backend/var/test_admin_visual.py` (not tracked).

- [ ] Full suite in two parallel parts, and ruff. `test_mentor_reports_ignore_the_status_filter` (2 cases) already fails on 77569da.
- [ ] Chrome at 1366 × 657, 1920 × 937, 1024 × 768, 390 × 844 and 320 px: fits, no sideways scroll, search by keyboard, tile tips, expired sign-in, colour-blind view, counts up to 5,795.
- [ ] Live, read-only: the page's figures and its timing.
- [ ] Self-review of the whole change, restart the demo, check it there, update the memory note.
