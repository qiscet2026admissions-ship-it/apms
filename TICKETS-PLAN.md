# APMS — Plan for the open tickets

Companion to [TICKETS.md](TICKETS.md). Paths are relative to `backend/`.

## How the tests work

Every ticket has tests written **before** the fix, from the "Expected" in its ticket. They live in one
`tests/test_tickets.py` per app and are marked `@open_ticket("T-xx")` (defined in `conftest.py`):

- The marker is `xfail(strict=True)`: today the test fails, and `make check` stays green.
- When a fix makes the test pass, strict xfail turns it **red** — remove the `@open_ticket` line, keep the test,
  set the ticket to Done.
- **Guard** tests (no marker) pass today and pin the behaviour a fix must keep.
- `pytest -m ticket` runs only the ticket tests; `pytest -m ticket --runxfail` shows why each one fails.
- Shared fixtures in `conftest.py`: `review_world` (Review 1 published for IV CSE II, two finalised Batches,
  Reviewer Shah, a session that started yesterday), `submit_final()`, `full_marks()`, `service_marks()`.

Every ticket test was checked with `--runxfail` to fail for the reason the ticket describes (missing behaviour or
text), not because of set-up.

**Status 07 Oct 2026: all 19 tickets Done.** Every `@open_ticket` marker is removed; the ticket tests now run
as ordinary tests (plus one added for T-05: a Section given a Mentor stays in view under "Without a Mentor only").

"Unit" below means a service or function test; "Acceptance" means a page test through the Django test client as
the user in question. Behaviour that only exists in the browser (JavaScript) is listed under **Browser check** and
is verified by hand or with the headless Chromium walkthrough after the fix.

## Order of work

| Phase | Tickets | Why this order |
|---|---|---|
| 0. Decide | T-01 | **Done 07 Oct 2026** — decided: marks open only when the presentation starts. |
| 1. Correctness | T-04, T-03, T-02, T-06 (500 crash part) | Wrong data or a crash; small, contained fixes. |
| 2. Daily friction | T-08, T-09, T-11, T-05, T-06, T-07 | Biggest time savers seen in the walkthrough. |
| 3. Set-up helpers | T-13, T-12, T-14 | New actions; medium size. |
| 4. Polish | T-10, T-15, T-16, T-17, T-18, T-19 | Wording, labels, links. |
| 5. Re-walk | — | Repeat the IV ECE Section I walkthrough in Chromium against the fixed build. |

Each fix: make its ticket tests pass, remove their markers, run `make check`, mark the ticket Done.

---

## Phase 0 — decision

### T-01 · Marks and results before the session · P1
**Decided and done (07 Oct 2026).** Rule as built:
1. An evaluation can be saved or submitted only after **that Batch's** scheduled session for the review has started.
2. Release is blocked while any of the Section's Batches has a session that has not started:
   "N Batches have not had their Review 1 session yet."
3. The form says when marking opens: "Marks open when Batch 3's Review 1 session starts (Wed 14 Oct, 10:00)."

**Approach:** add a state check to `evaluation.edit` in `apps/evaluations/policies.py` using the Batch's
`SessionBatch` → `ReviewSession` start; add the problem to `apps/results/services.readiness`; show the message on
the form instead of an editable grid.

**Knock-on:** sessions placed in the future and then evaluated break —
`apps/reviews/tests/test_acceptance_review_cycle.py` (`_ready(…, day=7)`), and any test that uses `mark_published`
without a session. Decide whether "no session at all" blocks (strict) or allows (only reachable through
`mark_published` in tests). Recommended: block, and give `mark_published` a session in the past.
`create_demo_results` already uses past dates. **Resolved:** "no session" blocks; `mark_published` gives each Batch a
session that started yesterday; review-cycle tests, the assistant's eval fixture and two lock tests were adjusted.

| Tests | |
|---|---|
| Unit | `reviews/tests/test_tickets.py::test_t01_marks_wait_until_the_batch_session_starts`, `::test_t01_release_waits_for_every_batch_session` |
| Acceptance | `::test_t01_evaluation_form_says_when_marking_opens` |
| Guard | `::test_t01_marks_allowed_once_the_session_has_started` |

---

## Phase 1 — correctness

### T-04 · Opening an evaluation form creates a Draft · P1
**Approach:** `evaluation_form` (GET) builds an unsaved `Evaluation(review, batch, kind, rubric, evaluator)` for
display; `get_or_start` runs only on POST. The worklist and progress keep reading saved rows only.
**Files:** `apps/evaluations/views.py`, possibly `services.get_or_start` (split "find" from "create").

| Tests | |
|---|---|
| Acceptance | `evaluations/tests/test_tickets.py::test_t04_opening_the_form_creates_nothing` |
| Guard | `::test_t04_saving_a_draft_starts_the_evaluation` |

### T-03 · "Approve and Complete Project" offered when it will be refused · P1
**Approach:** move the checks at the top of `submissions.services.approve` into
`approval_problems(project) -> list[str]` ("Approve M1–M2 first.", open challenge); `approve` raises with them;
the final tab shows them with a link to `?tab=milestones` and renders the button `disabled`.
**Files:** `apps/submissions/services.py`, `apps/submissions/views.py`, `templates/submissions/project_tab_final.html`.

| Tests | |
|---|---|
| Unit | `submissions/tests/test_tickets.py::test_t03_approval_problems_list_the_pending_milestones` |
| Acceptance | `::test_t03_final_tab_shows_the_blocker_before_the_click` |
| Guard | `::test_t03_nothing_blocks_once_milestones_are_approved` |

### T-02 · Head not told about Sections without a Mentor · P1
**Approach:** in `apps/dashboard/services.py`, count Year × Branch × Section groups with Active students in the
semester's course semester (same query as the Mentors page) minus those with an active `MentorAssignment`;
add "N Sections have students but no Mentor." linking to `batches:mentor_assignment` with `?without=1` (T-05).
Use that same count for the "Sections" tile. Name the Section in "Batches not finalised in …" when there is one.

| Tests | |
|---|---|
| Unit | `dashboard/tests/test_tickets.py::test_t02_head_is_told_about_sections_without_a_mentor`, `::test_t02_sections_tile_counts_sections_with_students`, `::test_t02_unfinalised_batches_name_the_section` |
| Acceptance | `::test_t02_head_dashboard_shows_it` |

### T-06 (crash part) · empty Mentor choice → 500
Handle a blank or invalid `faculty` in `mentor_assignment` before `get_object_or_404` → message "Choose a Mentor."
Test: `batches/tests/test_tickets.py::test_t06_add_without_choosing_asks_for_a_mentor` (acceptance).

---

## Phase 2 — daily friction

### T-08 · Next Batch after submitting · P2
**Approach:** after a successful submit, redirect to the next row of `services.my_worklist(user)` that is not
submitted (same review first), else to `evaluations:list`; message "Evaluation submitted. Next: Batch 2."
**Files:** `apps/evaluations/views.py`.
Acceptance: `evaluations/tests/test_tickets.py::test_t08_submit_moves_to_the_next_pending_evaluation`.

### T-09 · Dashboard opens the wrong tab · P2
**Approach:** card notes carry their tab — `("Problem change to review", "warning", "problem")`,
`("Final submission to review", "warning", "final")`, the issue note → `"overview"`; use it when building the link.
**Files:** `apps/dashboard/services.py` (around line 314 and 345), `templates/dashboard/faculty.html`.

| Tests | |
|---|---|
| Unit | `dashboard/tests/test_tickets.py::test_t09_problem_change_links_to_problem_tab` |
| Acceptance | `::test_t09_final_submission_links_to_final_tab` |

### T-11 · Form Batches: Leader and lost ticks · P2
**Approach:** message in `_check_members` → "The Leader must be one of the ticked students."; on a create error
the board view re-renders (200) with the posted members ticked and Leader chosen instead of redirecting; add a
"Filter students" box (`data-filter-students`) above the list; choosing Leader ticks that student (JS).
**Files:** `apps/batches/services.py`, `apps/batches/views.py` (`board`), `templates/batches/board.html`.

| Tests | |
|---|---|
| Unit | `batches/tests/test_tickets.py::test_t11_leader_outside_the_ticked_students_is_explained` |
| Acceptance | `::test_t11_an_error_keeps_the_ticked_students`, `::test_t11_students_can_be_filtered` |
| Browser check | Clicking "Leader" ticks the student; typing in the filter hides other students. |

### T-05 · Mentors page filters and position · P2
**Approach:** GET filters `year`, `branch`, `without=1` (rows without an active Mentor) on `mentor_assignment`;
the filter form keeps the semester; after Add/Remove redirect to the same query string plus `#row-<year>-<branch>-<section>`;
each row gets that id; message "Dr. Priya R assigned to IV Year · ECE · Section I."
**Files:** `apps/batches/views.py`, `templates/batches/mentor_assignment.html`.

| Tests | |
|---|---|
| Acceptance | `batches/tests/test_tickets.py::test_t05_filter_by_branch`, `::test_t05_only_sections_without_a_mentor`, `::test_t05_add_keeps_the_filter_and_names_the_section` |
| Browser check | After Add the page lands on the same row. |

### T-06 · Person dropdowns · P2
**Approach:** a shared include for faculty `<select>`s: first option `<option value="">Choose…</option>` with
`required`, `<optgroup label="<dept>">` per department with the Section's branch department first, option text
`Dr. Priya R · EMP2006`. Use it on the Mentors page and on Assign Reviewers (both per-Batch and per-Mentor forms).
**Files:** new `templates/includes/faculty_select.html`, `mentor_assignment.html`, `reviews/reviewer_assignment.html`,
the two views (department ordering).

| Tests | |
|---|---|
| Acceptance | `batches/tests/test_tickets.py::test_t06_mentor_dropdown_starts_empty_shows_ids_and_groups`, `::test_t06_add_without_choosing_asks_for_a_mentor`, `::test_t06_reviewer_dropdown_starts_empty` |

### T-07 · Milestone approvals · P2
**Approach:** `projects.services.approve_milestones_up_to(actor, project, progress) -> int` approves every pending
milestone up to and including `progress` in order (same rules and one notification); Milestones tab gets an
"Approve up to here" button per pending row (`action=approve_up_to`), message "M1–M5 approved.". Project header
gets "Previous Batch" / "Next Batch" links across the viewer's own Batches (Mentor) or the Section (Head).
A Section-wide milestone view is a follow-up, not in this round.
**Files:** `apps/projects/services.py`, `apps/projects/views.py`, `templates/projects/detail.html` and milestones tab.

| Tests | |
|---|---|
| Unit | `projects/tests/test_tickets.py::test_t07_approve_milestones_up_to` |
| Acceptance | `::test_t07_approve_up_to_from_the_milestones_tab`, `::test_t07_project_page_links_to_the_mentors_next_batch` |

---

## Phase 3 — set-up helpers

### T-13 · Copy the document checklist · P2
**Approach:** `reviews.services.copy_documents(actor, review, source)` (requires `review.configure`; replaces the
list) and a "Copy from Review N" select on the documents card (`action=copy_documents`), message
"Document checklist copied from Review 1." Offer reviews of the same academic year that have documents.

| Tests | |
|---|---|
| Unit | `reviews/tests/test_tickets.py::test_t13_copy_documents_service` |
| Acceptance | `::test_t13_copy_documents_from_the_review_page` |

### T-12 · Propose the whole problem · P2
**Approach:** `projects.services.propose_problem(actor, project, values)` creates one pending `DefinitionChange`
per changed field and sends **one** notification; `decide_all(actor, project, approve)` decides every pending
change. Problem tab: while there is no approved title, students get a four-field form (`action=propose_problem`);
the Mentor gets "Approve all" / "Reject all" (`action=approve_all_proposals` / `reject_all_proposals`). The
single-field "Propose a change" stays for later edits.

| Tests | |
|---|---|
| Unit | `projects/tests/test_tickets.py::test_t12_students_propose_the_whole_problem_at_once` |
| Acceptance | `::test_t12_problem_tab_offers_the_full_form_and_approve_all` |

### T-14 · One results row per criterion with separate rubrics · P3
**Approach:** in `results.services.batch_results`, key the line by `(section.code, criterion.name)` instead of
`criterion.pk`, so matching Mentor and Reviewer criteria share a row; criteria that differ keep their own rows.
Template unchanged.

| Tests | |
|---|---|
| Unit | `results/tests/test_tickets.py::test_t14_matching_criteria_share_one_row` |
| Acceptance | `::test_t14_student_results_tab_lists_each_criterion_once` |

---

## Phase 4 — polish

| Ticket | Approach | Files | Tests |
|---|---|---|---|
| T-10 | Project notes get optional `link_label`; the Reviewer note uses "Challenge Milestone / TRL". Empty Issues page: "Reviewers raise an issue with Challenge Milestone / TRL on the project or evaluation page." | `apps/disputes/services.py` (`reviewer_action_note`), `templates/projects/detail.html:11`, `templates/disputes/list.html` | acceptance `disputes/tests/test_tickets.py::test_t10_challenge_button_says_what_it_does`, `::test_t10_empty_issues_page_says_where_to_raise`; guard `::test_t10_project_page_offers_the_reviewer_a_challenge` |
| T-15 | Rename the column "Set-up" (it lists every publish blocker). | `templates/reviews/list.html:15` | acceptance `reviews/tests/test_tickets.py::test_t15_set_up_problems_are_not_labelled_rubric` |
| T-16 | `_upcoming_sessions` excludes `review__status=COMPLETED`. | `apps/dashboard/services.py:50` | unit `dashboard/tests/test_tickets.py::test_t16_completed_review_session_is_not_upcoming`; guard `::test_t16_upcoming_session_of_a_running_review_is_listed` |
| T-17 | "You can still evaluate." only while `may_edit`; optional missing documents `text-secondary`; Issue page "Resolve by" and "Resolve-by date saved." (update `test_acceptance_review_cycle.py` which asserts the old text); `project_note` returns None for completed projects. | `templates/evaluations/form.html:8,103`, `templates/disputes/detail.html:57,62`, `apps/disputes/views.py:82`, `apps/disputes/services.py:279` | acceptance `evaluations/…::test_t17_locked_evaluation_does_not_invite_evaluating`, `::test_t17_missing_optional_document_is_not_a_warning`, `disputes/…::test_t17_issue_page_says_resolve_by`; unit `disputes/…::test_t17_no_issue_note_on_a_completed_project` |
| T-18 | Labels get `for`; the new-session and edit forms use a per-form `auto_id` (e.g. `s<offering>_%s`, `e<session>_%s`) so ids are unique. | `templates/reviews/_session_fields.html`, `apps/reviews/views_schedule.py` | acceptance `reviews/tests/test_tickets.py::test_t18_session_form_labels_point_at_their_inputs` |
| T-19 | `stretched-link` on the "Batch N" link with `position-relative` rows. | projects list template | acceptance `projects/tests/test_tickets.py::test_t19_project_rows_are_links` |

---

## Phase 5 — re-walk

Repeat the walkthrough on a fresh Section with the Chromium driver used on 07 Oct (Head → Mentors → Batches →
Reviews 1–3 → issue → final submission), with the browser checks above, and record any new findings in
`TICKETS.md`.

## Ticket → test count

| Ticket | Unit | Acceptance | Guard | | Ticket | Unit | Acceptance | Guard |
|---|---|---|---|---|---|---|---|---|
| T-01 | 2 | 1 | 1 | | T-11 | 1 | 2 | — |
| T-02 | 3 | 1 | — | | T-12 | 1 | 1 | — |
| T-03 | 1 | 1 | 1 | | T-13 | 1 | 1 | — |
| T-04 | — | 1 | 1 | | T-14 | 1 | 1 | — |
| T-05 | — | 3 | — | | T-15 | — | 1 | — |
| T-06 | — | 3 | — | | T-16 | 1 | — | 1 |
| T-07 | 1 | 2 | — | | T-17 | 1 | 3 | — |
| T-08 | — | 1 | — | | T-18 | — | 1 | — |
| T-09 | 1 | 1 | — | | T-19 | — | 1 | — |
| T-10 | — | 2 | 1 | | **Total** | **14** | **27** | **5** |
