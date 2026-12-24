# Full Admin Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task (the user has not asked for subagents). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One long Admin dashboard: first the work that waits for Admin or the Head, then the blockers APMS finds itself, then every other block by how often it is used.

**Architecture:** `admin_home.py` keeps the first block, which Updates also shows. `stuck.py` finds the unreported blockers and the Batch sets behind them. `college.py` holds the lower blocks. All three read one `batch_states` result per page. Refused sign-ins and failed pages are written to the existing Audit log.

**Tech Stack:** Django 6.1 templates, Tabler, `static/css/dashboard.css`; no new dependency, no migration.

**Spec:** `docs/superpowers/specs/2026-12-23-admin-dashboard-full-design.md`

## Global Constraints

- Order: waiting for Admin or the Head; stuck and nobody reported it; then by use.
- A number opens a list with the same number. The same count is not shown twice.
- Red stops someone's work, amber waits without stopping it, green is done; never colour alone.
- One notice per Mentor; nobody is reminded about the same task twice within 24 hours, whoever sends it.
- Never store a typed password or an ID that matches no account.
- No commit and no live release: both need the user's yes. The demo may be restarted.
- `static/css/*.css` must not contain `:has(`. Text is plain English, sentence case.
- Two test parts at a time at most; no browser checks while tests run.

## Review Focus

1. No active semester, or a semester without Batches: every block is left out or says so, no error page.
2. A Prime Section (no branch): counted once, under Prime, not under a student's own branch.
3. A person who is refused, gets in, and is refused again the same day must be listed again.
4. A failing database while a page failure is being recorded must not hide the original error.
5. A Mentor with several hundred waiting Batches: one short notice, a handful of queries.

---

### Task 1: Where every Batch stands, faster

**Files:** Modify `apps/dashboard/overview.py` (`_current_milestones`); test `apps/dashboard/tests/test_overview.py`.

**Produces:** the same `_current_milestones(semester, projects) -> (current, needs_files)`.

- [ ] Test `test_the_current_milestone_is_the_first_pending_one`: compare with a plain reference (sort every pending row, recorded or not, by `sequence_no`; keep the first per project) over projects with all rows recorded, some missing, some approved, an approved later milestone, an inactive definition, a general and a per-project extension. Assert equal definition, deadline and pk per project.
- [ ] Test `test_batch_states_loads_one_milestone_per_batch`: with 3 milestones and 4 Batches, count `MilestoneProgress.from_db` calls: 4, not 12. Run: FAIL.
- [ ] Implement: read `(pk, project_id, definition_id, status)` tuples, choose the first pending definition per project, then load only those rows; build an unsaved row where the chosen one is not recorded.
- [ ] Run the dashboard tests: PASS. Compare old and new on live, read-only.

### Task 2: Who could not sign in

**Files:** Create `apps/accounts/refusals.py`; modify `apps/accounts/apps.py` (connect `user_login_failed`), `apps/accounts/views.py` and `templates/accounts/user_list.html` (`password=refused`); test `apps/accounts/tests/test_refusals.py`.

**Produces:** `CODE = "user.sign_in_refused"`, `note(sender, credentials, **kwargs)`, `locked_out(now=None) -> {user pk: datetime}`.

- [ ] Tests, through the login page: a wrong password records one entry for the account with no actor and no typed text; a second the same day records nothing; an unknown ID and an inactive account record nothing; the ID in small letters finds its account; refused, in, refused again records twice; `locked_out` drops people who have signed in since, entries older than 7 days and inactive accounts; All Users `?password=refused` lists exactly those, students too, with the time.
- [ ] Implement, run, PASS.

### Task 3: Failed pages, stopped jobs, disk space

**Files:** Create `apps/core/failures.py`; modify `apps/core/scheduler.py`, `apps/core/management/commands/apms_tick.py`, `apps/core/apps.py`; test `apps/core/tests/test_failures.py`.

**Produces:** `failures.CODE = "page.failed"`, `failures.note(sender, request=None, **kwargs)`, `failures.first_day(now=None) -> date`, `failures.recent(now=None) -> QuerySet`; `scheduler.last_run() -> datetime | None`, `scheduler.mark()`.

- [ ] Tests: a view that raises records the page and the error's name with the person; the address loses its query; the same page and error within an hour records once, another error again; a database error while recording is logged and the visitor still gets the 500 page; `recent` starts at the local start of the day 2 days ago; `apms_tick` leaves a time that `last_run` reads, and leaves none when it is skipped.
- [ ] Implement, run, PASS.

### Task 4: Waiting for Admin or the Head

**Files:** Modify `apps/dashboard/admin_home.py`; test `apps/dashboard/tests/test_admin_attention.py`.

**Produces:** `attention(user, semester, offerings, now=None)` rows with an extra `who` ("" or "Head"). New keys: `semester`, `set-up`, `review:<n>`, `ready:<n>`, `marks:<n>`, `results:<n>`, `issue:<pk>`, `record:<batch>:<roll>`, `outside`, `coordinator`. `never` leaves for Task 6. `overview.overdue_evaluations` gains `kind="MENTOR"`.

- [ ] One test per row: present with number, tone, text, detail and a link that opens and lists the same number; absent when solved. `review` rows: only the next review, or marks due within 30 days; amber beyond 30 days. `marks` counts Mentor and Reviewer evaluations nobody can enter. `record` disappears once Admin's part is done. `hod` is red while an outside event waits for a branch without one.
- [ ] Implement with `_section_blockers`, `years.services.readiness`, `results.services.readiness`, `workspace.locate_student`, `outside.mentor_approval_queue`; run, PASS, with Updates' tests.

### Task 5: The lists behind the new rows

**Files:** Modify `apps/dashboard/views.py` (`head_batches`), `templates/dashboard/head_batches.html`, `apps/academics/views.py`, `templates/academics/student_list.html`, `faculty_list.html`; create `apps/dashboard/stuck.py` (sets only); tests `apps/dashboard/tests/test_batch_lists.py`, `apps/academics/tests/test_missing_filters.py`.

**Produces:** `stuck.leader_blocked(semester) -> QuerySet[Batch]`, `stuck.titles_waiting(semester) -> {batch pk: ProblemSubmission}`; `/dashboard/batches/?state=leader|title&year=&branch=&mentor=&page=`; Students `missing=phone|email|photo|section`, `batch=left`; Faculty `missing=phone|email`.

- [ ] Tests: Admin and Head open the lists, others get 404; `leader` shows the Leader's phone, Reset password (Admin) and Change Leader, and names the members who have signed in; `title` shows how long each waits; Year, branch and Prime filters; 50 to a page with the full count in the heading; each missing filter; `batch=left` lists only students in no Batch of a finalised Section, not those removed with a reason.
- [ ] Implement, run, PASS.

### Task 6: Stuck, and nobody reported it

**Files:** Modify `apps/dashboard/stuck.py`, `apps/dashboard/remind.py`, `apps/notifications/reminders.py`, `apps/dashboard/views.py`, `urls.py`; tests `apps/dashboard/tests/test_stuck.py`, `apps/notifications/tests/test_reminders.py` (or its present home).

**Produces:** `stuck.rows(semester, states, offerings, now) -> [row]` with keys `refused, never, leader, decisions, title, overdue, formation, left, failed, jobs, disk`; `reminders.deliver_bundles(bundles, notification_type, title, fallback_link="", *, source="manual", now=None) -> set[user pk]`; `remind.waiting_on_mentors(semester, states=None, faculty=None) -> {User: {key: (line, link)}}`; POST `dashboard:remind_mentors` (optional `mentor`), Admin only, returning to the dashboard.

- [ ] One test per row as in Task 4. `decisions` and `title` turn red at 7 days. The reminder: one notice per Mentor with one line per Section and milestone; shares keys with the Head's reminder in both directions; not offered again within 24 hours but says when; a Mentor who left is not told; query count does not grow with Batches; GET is refused; other roles get 404.
- [ ] Implement, run, PASS.

### Task 7: The page's first half

**Files:** Modify `templates/dashboard/admin.html`, `static/css/dashboard.css`, `admin_home.context`; create `templates/dashboard/_adm_tasks.html`; test `apps/dashboard/tests/test_admin_page.py`.

- [ ] Tests: headings in the spec's order; the heading's totals; both task blocks; a row with a second button keeps its link; role bars under the Year bars; 8 changes; query count does not grow with the college.
- [ ] Implement: rows of blocks are flex lines, so a missing block leaves its space to its neighbour. Run, PASS.

### Task 8: HoDs, coordinators and missing records

**Files:** Create `apps/dashboard/college.py`; template and styles; test `apps/dashboard/tests/test_college.py`.

**Produces:** `offices(semester)`, `missing()`.

- [ ] Tests: each HoD once with branches, phone, last sign-in; branches without one link to appointing for that branch; Years without a coordinator; a retired holder is not shown; each missing count equals its list; a zero has no link.
- [ ] Implement, run, PASS.

### Task 9: Sections and Mentors

**Files:** `college.py`, `admin_home.section_tiles` moves there; Mentors page filter `mentor=`; template and styles; tests `test_admin_sections.py`, `test_college.py`.

**Produces:** `sections(semester, offerings, states)`, `mentors(semester, states, now)`.

- [ ] Tests: per Year and branch the titles, the three-part milestone bar with its words, students signed in; Prime apart; a tile's words; Mentors ordered by never signed in with work, then longest wait, then most waiting; 8 shown, the rest behind one click; a Mentor's number equals the list.
- [ ] Implement, run, PASS.

### Task 10: Projects, milestones, reviews, dates, hours

**Files:** `college.py`, template, styles, `test_college.py`.

**Produces:** `projects(semester)`, `milestones(semester, states)`, `reviews(semester, now)`, `coming_up(semester, now)`, `hours(semester, now)`.

- [ ] Tests: each figure against a small college and its list; each block absent without data; milestones only up to the next one due; Coming up groups Batches by date; attendance leaves withdrawn meetings out.
- [ ] Implement, run, PASS.

### Task 11: Check, document, show

- [ ] Update `analysis/academic_project_management_interface_design_model.md` §9, the permission matrix (Batches lists, Mentor reminders), the business rules (what is recorded) and the note in `analysis/admin-capabilities-plan.md`.
- [ ] Complete suite in two parts; Ruff on changed files.
- [ ] Live, read-only: every row against its list, time and queries of the page; old against new milestone query.
- [ ] Browser checks at 390, 768, 1024, 1366, 1600 px, keyboard, forced colours, colour-blind; every link opens.
- [ ] Self-review of the whole change; fix with a failing test first.
- [ ] Restart the demo and check it; memory notes; report.
