# HoD pages, Sections first: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the Head of Department pages around Sections: tile home, Section page with Mentors, Batches and students, Mentors tab, scoped search, and the existing project page opened read-only.

**Architecture:** Server-side scope stays in `apps/batches/hod_scope.py`; four new scope helpers decide whether an HoD may open a project, file, semester template or student photo across every eligible semester of the active year. The project page gains HoD viewing rights through the existing permission registry. Its buttons are already gated by `can()`, so no copy of the page is made. `apps/dashboard/hod.py` gains bulk loaders for the tiles, the Section page and the Mentor tiles. `apps/dashboard/hod_views.py` is rewritten to four views: home, Section, Mentors and search.

**Tech Stack:** Django 5, Tabler CSS with `static/css/dashboard.css`, pytest-django, openpyxl through `apps/reports/excel.respond`.

**Spec:** `docs/superpowers/specs/2026-12-17-hod-sections-design.md`

## Global Constraints

- No database migrations.
- HoDs gain viewing rights only. Every POST from an HoD is refused by the existing `require()` calls, and no form or button is shown to them.
- Every HoD request resolves its scope again on the server. Nothing outside the HoD's assigned branches may reach a page, file, search result or export.
- The Section page, search and exports list only the HoD's own students. The project page of a shared Prime Batch shows all of its members.
- Copy is fixed by the spec:
  - Page title "Dashboard", with tabs "Sections" and "Mentors".
  - "Red number: Batches needing attention", "No title yet", "No records", "No phone or email recorded", "No Mentor assigned", "No Batches yet", "Open project ›" and "‹ Dashboard".
  - Attendance reads "present of recorded" and turns red below 75%.
- Years run II → IV. Sections follow `academics.models.offering_sort_key`, which already orders numerals up to XXXIX, so I, II … XI come in numeric order and no new helper is needed.
- A completed semester shows no attention: no red counts and no reasons.
- No `:has(` in `static/css/app.css`. Use none in new CSS either: the Batch opens with `<details>`.
- No decorative icons, gradients or helper sentences. Tap targets are at least 44 px on phones.
- Run tests from `backend` with `.venv/Scripts/python.exe -X utf8 -m pytest apps tests -p no:cacheprovider`. Lint with `var/resources-lint/bin/ruff.exe check . && var/resources-lint/bin/ruff.exe format --check .`.
- Do not commit; the user commits when they ask.

## Review Focus

1. **A Prime offering shared with other branches:** the Section page of Prime I for a CSE+ECE HoD lists Batches 1 and 2 only (not the ME-only Batch 3), and only CSE/ECE students. Test in Task 4.
2. **A Batch whose Mentor was removed, or with no project record:** it sits under "No Mentor assigned" and shows no "Open project ›". Test in Task 4.
3. **A stale or foreign `?batch=`:** a Batch in another Section, out of scope, or not a number. The page renders with nothing open, never a 500. Test in Task 4.
4. **Odd search input:** whitespace only, 300 characters, `%`, `_` or quotes. No error, no leak, and an empty query shows no results. Test in Task 6.
5. **A handover in mid-session:** once an HoD's branches are removed, the project page, a file, the Section page and exports refuse with 403 on the next request. Test in Task 2.

---

### Task 1: Scope helpers for read-only project access

**Files:**
- Modify: `backend/apps/batches/hod_scope.py` (append)
- Test: `backend/apps/batches/tests/test_hod_project_scope.py` (new)

**Interfaces:**
- Produces:
  - `permitted_batches(user) -> QuerySet[Batch]`: every Batch an active HoD may open, in every eligible semester (ACTIVE or `SemesterProject.CLOSED_STATUSES`) of the ACTIVE academic year. A Batch qualifies when its offering branch is assigned to the HoD, or it is Prime with at least one member from an assigned branch. `Batch.objects.none()` for anyone else, including when `permissions.can(user, "hod.view")` is false.
  - `permits_project(user, project) -> bool`
  - `permits_semester(user, semester) -> bool`: the semester is eligible and the HoD has an assigned branch.
  - `permits_student(user, student) -> bool`: the student is a member of a permitted Batch, from any branch (needed for photos on a shared Prime Batch).
  - All four return `False` without a query when `not user.has_role(roles.HOD)`.

- [ ] **Step 1: Write the failing tests**
  - `test_hod_may_open_branch_and_shared_prime_batches_only(prime_world)`:
    - `permits_project(hod_a.user, b1.project)` and `b2.project` are True; `b3.project` (ME only) is False.
    - A Head user gets False for all three.
  - `test_completed_semester_this_year_counts_and_last_year_does_not(...)`:
    - Set `semester.status = "COMPLETED"` → still True.
    - Set `academic_year.status = "ARCHIVED"` with the semester CLOSED → False.
  - `test_handover_empties_permitted_batches(prime_world)`: `update_hod_branches(admin, appt, branches=[], ...)` → `permitted_batches(user).exists()` is False.
  - `test_permits_student_covers_other_branch_members_of_a_shared_batch(prime_world)`:
    - True for the ECE student in b1 and for a CSE student.
    - False for `22ME101` (only in b3).

- [ ] **Step 2: Run them, expect ImportError/AttributeError**
  - Run: `.venv/Scripts/python.exe -X utf8 -m pytest apps/batches/tests/test_hod_project_scope.py -p no:cacheprovider -q`

- [ ] **Step 3: Implement the four functions**
  - One queryset with `Exists(BatchMember ... enrollment__student__branch_id__in=branch_ids)`, as `batches_queryset` does.
  - Branch ids come from `accounts.active_hod_branches(user)`.

- [ ] **Step 4: Run them, expect PASS**

### Task 2: HoD viewing rights on the project page, its files, menu and back link

**Files:**
- Modify: `backend/apps/projects/policies.py`:
  - `historical_access`, `_may_view`, `_may_view_progress` and `_may_view_discussion`.
  - The `project.view`, `progress.view` and `discussion.view` registrations go from `NON_HOD` to `roles.ALL_ROLES`.
- Modify: `backend/apps/achievements/policies.py`: `achievement.view` roles go to `roles.ALL_ROLES`. `_can_see` already admits a verified achievement whose project the user can view, and needs nothing else.
- Modify: `backend/apps/projects/deliverables.py`:
  - `may_open_deliverable`: an HoD may open a file when `permits_project`, also in a closed semester of this year.
  - `_may_open_template`: allowed when `permits_semester`.
- Modify: `backend/apps/academics/photos.py` `may_view_photo`: allowed when `permits_student`.
- `review-files` and `final-submissions` already use `can(user, "progress.view", project)` and need no change.
- Modify: `backend/apps/core/navigation.py`: the HoD's `/projects/` pages keep Dashboard marked.
- Modify: `backend/apps/projects/views.py` and `backend/templates/projects/detail.html`:
  - The view adds `hod_back` when the current role is HOD: `{"url": <Section page>?batch=<id>#batch-<id>, "label": str(offering)}`.
  - The template's pretitle shows `<a href="{{ hod_back.url }}">‹ {{ hod_back.label }}</a> · ` before the existing text.
- Test: `backend/apps/dashboard/tests/test_hod_project_page.py` (new)

**Interfaces:**
- Consumes: Task 1's `permits_project`, `permits_semester` and `permits_student`. Use lazy imports inside functions to avoid import cycles.
- Produces: `dashboard:hod_section` is linked to here but built in Task 4. Until then, build the URL with `reverse("dashboard:hod_section", args=[offering.pk])`, and Task 4 adds the route. Write Task 4's route stub first if running the tests in order.

- [ ] **Step 1: Write the failing tests.** Use the fixtures from `test_dashboards` (`run`, `page`), `cse_hod`, `prime_world` and `review_world`. Move `cse_hod` into this new module, or a small `apps/dashboard/tests/hod_fixtures.py`, since phase 4 goes.
  - `test_hod_opens_every_tab_of_a_permitted_project_read_only`:
    - Each tab in `[overview, problem, milestones, trl, progress, discussion, reviews, final, achievements]` returns 200.
    - Every `<form method="post">` on the page posts to `accounts:logout`.
    - The left menu's active item is "Dashboard".
    - The page holds `‹ IV Year · CSE · Section II`.
  - `test_hod_cannot_open_projects_outside_scope`: an ECE-only HoD gets 403 on `run["b1"].project`.
  - `test_completed_semester_this_year_opens_and_last_year_is_refused`.
  - `test_every_project_post_is_refused_for_hod`:
    - POST each action: `profile`, `approve_milestone`, `note`, `extend`, `trl`, `add_progress`, `comment`, `post`, `venue`, plus reviews `upload` and final `send_back`.
    - Expect a redirect with an error message.
    - `ProgressLog`, `ProjectMessage` (discussion), `current_trl` and milestone status are unchanged.
  - `test_released_marks_show_and_unreleased_do_not`:
    - Submit Mentor and Reviewer marks, leave them unreleased, then GET `?tab=reviews`: no score shows.
    - Release the review: the HoD sees the marks.
  - `test_hod_opens_each_file_kind_of_a_permitted_project_only`: milestone file, milestone template, review file, final submission file, achievement proof and student photo. Each returns 200 for the permitted project and 403 for one outside scope.
  - `test_a_handover_refuses_the_project_page_and_files_at_once` (Review Focus 5).

- [ ] **Step 2: Run them, expect 403s and FAIL**

- [ ] **Step 3: Implement the permission, file, menu and back-link changes above**
  - The HoD case in `historical_access` returns None when `permits_project`.
  - `_may_view`, `_may_view_progress` and `_may_view_discussion` each return None for `permits_project` after their existing checks.

- [ ] **Step 4: Run the new tests, then the projects, achievements, evaluations, submissions and academics suites, expect PASS**

### Task 3: Sections home with tiles, the home Excel, and removal of the old pages

**Files:**
- Modify: `backend/apps/dashboard/hod.py`:
  - Add `SectionTile`, `section_groups` and `batches_by_offering`.
  - Make `batches()` drop reasons when `scope.is_historical_semester`.
  - Delete `SHOW_TITLES`, `filtered`, `branch_rows`, `mentor_rows`, `batch_detail`, `_late_reviews` and `_eval_status`.
- Rewrite: `backend/apps/dashboard/hod_views.py`: `home_context`, plus `_export` and `_scope_lines` kept. Delete `batches`, `branches`, `students`, `batch`, `_show_options` and `BRANCH_COLUMNS`.
- Modify: `backend/apps/dashboard/urls.py`: remove `hod/batches/`, `hod/batches/<pk>/`, `hod/branches/` and `hod/students/`. Keep `hod/mentors/`. Add `hod/export/` (`dashboard:hod_export`, home Excel).
- Rewrite: `backend/templates/dashboard/hod.html` (tiles) and `_hod_bar.html`: tabs Sections and Mentors, plus the semester select only when `eligible_semesters|length > 1`.
- Delete:
  - Templates: `hod_batches.html`, `hod_branches.html`, `hod_students.html`, `hod_batch.html`, `_hod_students_table.html` and `_hod_row.html`.
  - Their CSS in `static/css/dashboard.css`: `.hod-chip`, `.hod-branches`, `.hod-show`, `.hod-row*`, `.hod-branch-table*`, `.hod-students*`, `.hod-summary*`, `.hod-facts`, `.hod-detail-grid` and `.hod-ms*`.
- Modify: `backend/apps/core/navigation.py` comment on `/hod/`.
- Delete tests: `backend/apps/dashboard/tests/test_hod_phase4.py` and `test_hod_phase5.py`.
- Test: `backend/apps/dashboard/tests/test_hod_sections.py` (new)

**Interfaces:**
- Produces:
  - `SectionTile(offering, batches: int, attention: int)`:
    - `.numeral`: `offering.section.label`.
    - `.name`: `str(offering)`.
    - `.aria`: `"IV Year · CSE · Section II, 2 Batches need attention"`, or just the name when the count is 0.
  - `section_groups(scope, rows) -> list[dict]`:
    - Shape: `[{"year": YearDefinition, "lines": [{"label": str, "tiles": [SectionTile]}]}]`, in `offering_sort_key` order.
    - Line labels: branch code, or `"Prime"` for Prime lines. `""` for a one-branch HoD's branch line.
    - Every branch offering of the selected semester and branches appears, even with no Batches.
    - A Prime offering appears only when it holds a permitted Batch.
    - Tile counts come from `rows` (the `HodBatch` list).
  - `batches_by_offering(rows) -> dict[offering_id, list[HodBatch]]`
  - `hod_views.BATCH_HEADERS` is unchanged. `_batch_rows(rows)` is kept for the home Excel.
  - `home_context` gives context keys `hod_scope`, `tab="sections"`, `qs`, `groups`, `sections` (count) and `attention` (count).

- [ ] **Step 1: Write the failing tests**
  - `test_home_shows_one_tile_per_section_with_red_counts`, using `run` plus a second empty IV CSE Section offering:
    - Two tiles, I and II, in that order.
    - II carries `attention == 1` after b1 goes blocked (use `_progress` and `submissions_suspended`).
    - The page has `aria-label="IV Year · CSE · Section II, 1 Batch needs attention"` and the meta reads "2 Sections · 1 Batch needs attention".
  - `test_sections_sort_numerically_past_ten`: create Sections V, IX, X and XI → tiles read `["I", "II", "V", "IX", "X", "XI"]`.
  - `test_one_branch_hod_has_no_branch_label_and_two_branches_do(prime_world, ...)`.
  - `test_prime_line_counts_only_batches_with_own_students(prime_world)`: the CSE+ECE HoD's Prime tile shows 2 Batches, and an ME-only offering never shows.
  - `test_completed_semester_has_no_red_counts`.
  - `test_home_excel_has_every_permitted_batch_and_is_audited`:
    - Headers equal `BATCH_HEADERS` and there is one row per Batch.
    - There is one `AuditLog(action_code="hod.export")` without row data.
    - The print format is refused (Excel only on the home).
  - `test_old_hod_links_are_gone`: `/hod/batches/`, `/hod/batches/1/`, `/hod/branches/` and `/hod/students/` all return 404.
  - `test_other_roles_get_404_on_hod_pages`.
  - `test_home_queries_do_not_grow_with_sections_and_batches`: add a Section with 3 Batches; the count grows by at most 2.

- [ ] **Step 2: Run them, expect FAIL**

- [ ] **Step 3: Implement the data functions, views, templates and CSS**
  - Tile classes: `.hod-tiles` (flex wrap, gap) and `.hod-tile` (min 2.75rem square, a red tint with the count in `.hod-tile-count` when attention is above 0).
  - Phone layout: a Year heading, then a line label above its tiles.

- [ ] **Step 4: Run the dashboard tests, expect PASS**

### Task 4: Section page with Mentors, Batches, students, and Excel/Print

**Files:**
- Modify: `backend/apps/dashboard/hod.py`: add `section_page(scope, offering) -> dict`.
- Modify: `backend/apps/dashboard/hod_views.py`: add `section(request, pk)` and `SECTION_HEADERS`.
- Modify: `backend/apps/dashboard/urls.py`: `hod/sections/<int:pk>/` → `dashboard:hod_section`.
- Create: `backend/templates/dashboard/hod_section.html`
- Keep: `_hod_reasons.html` and `_hod_contact.html`.
- Test: `backend/apps/dashboard/tests/test_hod_section_page.py` (new)

**Interfaces:**
- Consumes: Task 3's `hod.batches(scope, only=...)` and `hod.student_rows(scope, batches)`.
- Produces:
  - `section_page(scope, offering)` returns:
    ```
    {"groups": [{"mentor": Faculty|None, "attention": int, "rows": [HodBatch]}],
     "students": {batch_id: [row dict as student_rows gives]},
     "batches": int, "students_count": int, "attention": int}
    ```
  - Groups with attention come first, then by full name; `None` comes last.
  - Within a group, `attention(rows)` comes first, then the rest by number.
  - The view resolves scope with `{"semester": offering.semester_id}`, then requires the offering:
    - A branch offering needs its branch among the assigned branches.
    - A Prime offering needs at least one permitted Batch.
    - Otherwise `ActionNotAllowed` (403).
  - `?batch=<id>` sets `open_batch` to that id only when it is one of the page's Batches.
  - Each Batch has `id="batch-<pk>"`; each Mentor heading has `id="mentor-<faculty pk>"`.
  - `SECTION_HEADERS = ["Mentor", "Mentor phone", "Batch", "Project title", "Status", "Roll number", "Name", "Leader", "Attendance"]`.
  - Print uses `groups` with the label `"Batch N · title · Mentor"` and columns Roll number, Name, Leader and Attendance.

- [ ] **Step 1: Write the failing tests**
  - `test_section_page_groups_batches_under_mentors_with_contacts`:
    - Kumar's heading has `tel:` and `mailto:` links; Menon shows "No phone or email recorded".
    - Batch counts are correct, and attention Batches come first.
  - `test_opening_a_batch_lists_its_students_with_attendance`:
    - The Leader is tagged.
    - Attendance is "0 of 1" (red) where one log marks the student absent.
    - A student with no logs shows "No records".
    - A withdrawn log is not counted.
  - `test_batch_query_param_opens_that_batch_only_when_it_belongs` (Review Focus 3).
  - `test_prime_section_lists_only_permitted_batches_and_own_students(prime_world)` (Review Focus 1).
  - `test_no_mentor_group_and_no_project_link` (Review Focus 2): deactivate b2's assignment and delete b1's project.
  - `test_out_of_scope_section_is_refused`: an ECE HoD on the CSE offering gets 403; a missing pk gets 404.
  - `test_back_link_keeps_the_semester`: `href="/?semester=<pk>"`.
  - `test_empty_section_says_no_batches_yet`: an offering with enrolled students and no Batches shows "No Batches yet" and lists no students.
  - `test_completed_semester_shows_states_without_reasons`.
  - `test_section_excel_and_print_rows_and_audit`:
    - One row per permitted student, with `SECTION_HEADERS`.
    - Print has the group labels.
    - Audit `report == "section"` and `offering == pk`.
    - No marks or notes appear.
  - `test_section_page_queries_do_not_grow_with_batches`.

- [ ] **Step 2: Run them, expect FAIL**

- [ ] **Step 3: Implement**
  - The template uses `<details class="hod-batch" id="batch-{{pk}}"{% if open %} open{% endif %}>`, with `<summary>` holding the number, title and reasons line.
  - The students table follows, then "Open project ›" when `batch.project` exists.

- [ ] **Step 4: Run them, expect PASS**

### Task 5: Mentors tab with Section tiles

**Files:**
- Modify: `backend/apps/dashboard/hod.py`: add `mentor_tiles(scope, rows) -> list[dict]`.
- Modify: `backend/apps/dashboard/hod_views.py`: rewrite `mentors` with no export.
- Rewrite: `backend/templates/dashboard/hod_mentors.html`
- Test: `backend/apps/dashboard/tests/test_hod_mentors_tab.py` (new)

**Interfaces:**
- Produces:
  - `mentor_tiles(scope, rows)` returns `[{"faculty": Faculty, "attention": int, "tiles": [{"offering": SectionOffering, "label": str, "attention": int}]}]`.
    - Sorted by `(-attention, full_name, employee_id)`.
    - Tiles follow `offering_sort_key`.
    - Labels: `"IV CSE II"`, or `"IV · II"` for a one-branch HoD; `"IV Prime I"` or `"IV · Prime I"` for Prime.
  - Each tile links to `dashboard:hod_section` with `#mentor-<faculty pk>`.

- [ ] **Step 1: Write the failing tests**
  - `test_mentors_tab_orders_by_attention_then_name_with_section_tiles`.
  - `test_mentor_tiles_count_only_permitted_batches(prime_world)`: the ME-only Mentor is absent, and the shared Mentor has one Prime tile with no ME Batch counted.
  - `test_mentors_tab_has_no_export`: `?format=xlsx` renders the page (200, HTML), not a file.

- [ ] **Step 2: Run them, expect FAIL**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run them, expect PASS**

### Task 6: Scoped search for HoDs

**Files:**
- Modify: `backend/apps/dashboard/hod_views.py`: add `search(request)`.
- Modify: `backend/apps/dashboard/urls.py`: `hod/search/` → `dashboard:hod_search`.
- Create: `backend/templates/dashboard/hod_search.html`
- Modify: `backend/templates/includes/header.html`:
  - For `current_role == "HOD"`, the form posts (GET) to `dashboard:hod_search`, with `<input type="hidden" name="semester">` when `hod_scope.semester`.
  - Other staff keep `projects:list`.
- Test: `backend/apps/dashboard/tests/test_hod_search.py` (new)

**Interfaces:**
- Matching: the query is `q.strip()[:100]`, and an empty query gives no results.
  - Students: `members_queryset()` filtered by `roll_number__icontains` or `user__full_name__icontains`.
  - Batches: `batches_queryset()` filtered by `project__title__icontains`, or `number` when the query is all digits.
  - Mentors: `mentors_queryset()` filtered by `user__full_name__icontains` or `employee_id__icontains`.
  - Each group is capped at 25, with "25 of N shown" when cut.
- Result links:
  - Student and Batch results go to `dashboard:hod_section <offering>?batch=<id>#batch-<id>`.
  - Mentor results go to `dashboard:hod_mentors?semester=<pk>#mentor-<faculty pk>`.

- [ ] **Step 1: Write the failing tests**
  - `test_search_finds_own_students_batches_and_mentors_only(prime_world)`:
    - A CSE-only HoD searching "22" finds 22CS101 and 22CS102 only. No ECE student appears, and `22ME101` never does.
    - "Shared" finds the Mentor.
  - `test_search_by_batch_number_and_title`.
  - `test_search_keeps_the_pages_semester`: the header form has the hidden semester on HoD pages.
  - `test_odd_queries_are_safe` (Review Focus 4): `""`, `"   "`, `"%"`, `"_"`, `"'"` and `"x" * 300` all return 200, with no results for the blank queries.
  - `test_search_queries_are_bounded`.

- [ ] **Step 2: Run them, expect FAIL**
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run them, expect PASS**

### Task 7: Demo data and documents

**Files:**
- Modify: `backend/apps/accounts/management/commands/create_demo_data.py` (or `create_demo_users.py`):
  - Add an HoD login `HOD_CSE_ECE` for a demo faculty member, appointed through `accounts.appoint_hod` with branches CSE and ECE.
  - Call `password_changed` so the demo password works without a forced change, matching other demo logins.
- Modify: the `SMALL` defaults in `create_demo_data.py`, so CSE has Sections across II, III and IV Year (e.g. `years: "2,3,4"`, sections I–IV for CSE) and some Batches need attention.
  - Keep the build time reasonable. Check the `Story` expectations: it needs IV CSE II with 4 Batches.
- Modify: `demo.txt` and `docs/demo-walkthrough.md`: the HoD login and what to look at.
- Modify:
  - `analysis/academic_project_management_business_rules.md` §44 (BR-323)
  - `analysis/academic_project_management_role_permission_matrix.md` §49
  - `analysis/academic_project_management_srs.md` (HoD lines)
  - `analysis/head-of-department-plan.md`
  - Each takes the "Rules that change" table from the spec.
- Test: `backend/apps/accounts/tests/test_demo_hod.py`: after `create_demo_users`/the HoD step, `HOD_CSE_ECE` can sign in, and `resolve_hod_scope` gives branches CSE and ECE.

- [ ] **Step 1: Write the failing test.** **Step 2:** Run it, expect FAIL. **Step 3:** Implement. **Step 4:** Run it, expect PASS.
- [ ] **Step 5: Update the documents**

### Task 8: Whole-suite verification and screenshots

- [ ] **Step 1:** Run the full suite (command above): all pass.
- [ ] **Step 2:** Run ruff check and format check: clean. Run `grep -c ":has(" static/css/app.css`: 0.
- [ ] **Step 3:** Update `backend/var/test_hod_visual.py`.
  - Shoot the home, the Section page with a Batch open, the project page as the HoD, the Mentors tab and search.
  - Viewports: 1366×657, 1920×937 and 390×844.
  - Check: no horizontal scroll, tiles at 44 px or more on the phone, nothing overlapping.
- [ ] **Step 4:** Ask the user before stopping and rebuilding the demo:
  - Stop it.
  - Back up `var/demo.sqlite3`.
  - Run `create_demo_data --reset`.
  - Start it.
