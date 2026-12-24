# Saved Projects Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Private bookmarks with notes, configurable following, and creator-owned shortlists, on one Saved Projects page.

**Architecture:** A new `apps.saved` app owns the tables, access rules, page and buttons. `access.py` alone decides whose title line and which shortlists a person sees, on every request. Existing services report events to `following.tell`, which notifies followers after the action commits.

**Tech Stack:** Django, Tabler, plain JavaScript. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-23-saved-projects-design.md`

## Global Constraints

- New tables only. No migration in any other app.
- Limits: note 1,000 characters, remark 500, shortlist name 100, 30 rows a page.
- Notes, follows and shortlist edits are looked up by owner (`owner=request.user`, else 404), never through `require`, because Admin passes scope checks.
- Note text never enters the audit log, a notice, the Assistant or a log message.
- Every change is a CSRF-protected POST that works without JavaScript and returns to `safe_next(request)`.
- `static/css/app.css` must not contain `:has(`. Touch targets are 44 px on phones. Load `anti-ai-slop` (ui) before each template step.
- No commits: the working tree holds the user's uncommitted work. Migrating or restarting the demo or live needs a separate yes.
- Tests run from `C:\apm\backend`: `.venv/Scripts/python.exe -X utf8 -m pytest <path> -p no:cacheprovider`. Never use port 8099.
- In each task: write the tests, see them fail for the missing name or page, implement, see them pass, then run `backend/var/resources-lint/bin/ruff.exe check` and `format --check` on the files touched.

## Review Focus

1. Two quick presses, or two tabs, on Bookmark: one row, no server error. (Task 2)
2. A project with no title yet: rows and notices say "Untitled project" with the Batch, never a blank link. (Tasks 2 and 3)
3. Someone who holds two roles, such as Mentor and Reviewer, or who both follows and mentors: one notice. (Task 3)
4. A follower who lost access after following, for example a Mentor who left the Section: no notice, and the row's link is gone. (Task 3)
5. A `<script>` in a note, remark or shortlist name: shown as text everywhere, including confirm messages. (Tasks 2 and 4)

## Files

| File in `backend/apps/saved/` | Responsibility |
| --- | --- |
| `models.py` | The six tables |
| `access.py` | Title lines, who may save, which shortlists are visible |
| `services.py` | Changes to bookmarks, follows and shortlists |
| `following.py` | Categories, preferences, telling followers, overdue job |
| `controls.py` | Button state for a list of projects, in fixed queries |
| `views.py`, `urls.py`, `apps.py` | Page, POST endpoints, registration |

Templates go in `templates/saved/`, script in `static/js/saved.js`, tests in `apps/saved/tests/`.

---

### Task 1: Tables, access rules, page and sidebar

**Files:** Create the app files above except `following.py` and `controls.py`, plus `migrations/0001_initial.py`, `templates/saved/index.html`, `tests/test_access.py`, `tests/test_page.py`. Modify `config/settings/base.py`, `config/urls.py`, `apps/core/navigation.py`.

**Produces:**

- `Bookmark(user, project, note, created_at)`, `Follow(user, project, categories: JSON list or None, created_at)`, both unique on user and project.
- `FollowDefaults(user one-to-one, categories: JSON list)`.
- `Shortlist(owner, name, sharing, department nullable, students: bool, created_at, updated_at)`, unique on owner and name. `Shortlist.Sharing`: `PRIVATE`, `INSTITUTION`, `DEPARTMENT`, `PEOPLE`; default `PRIVATE`.
- `ShortlistPerson(shortlist, user)` and `ShortlistEntry(shortlist, project, remark, added_at)`, each unique on its pair.
- Every foreign key uses `CASCADE`, except `Shortlist.department`, which uses `PROTECT`.
- `access.listed_projects(user) -> QuerySet[Project]`: title lines the person may see, open or closed semester.
- `access.may_save(user, project) -> bool`.
- `access.openable(user, projects) -> set[int]`: project ids whose page the person can open.
- `access.visible_shortlists(user) -> QuerySet[Shortlist]`, own ones included.
- `access.may_create_shortlist(user) -> bool`: any role except Student.
- URL names `saved:bookmarks` (`/saved/`), `saved:following` (`/saved/following/`), `saved:shortlists` (`/saved/shortlists/`).

**Rules to implement:**

- `listed_projects`: every project for Admin, Head, Mentor, Reviewer and Student. For an HoD, projects of an offering in `active_hod_branches(user)`, or a Prime Batch with a member from one; do not filter by year. Do not reuse `permitted_batches`, which drops past years.
- `may_save`: `can(user, "project.view", project)`; or `can(user, "report.project_titles")` while the semester is open; or the project is already in the person's own bookmarks, follows or shortlists and is in `listed_projects`. The last case lets someone shortlist a bookmark from a past semester.
- `visible_shortlists`: owner always. `INSTITUTION`: any non-student. `DEPARTMENT`: Admin, Head, `faculty.department`, or an HoD of one of the department's branches. `PEOPLE`: listed people only. A student needs `students=True` as well, and for `DEPARTMENT` a branch in that department.

- [ ] **Step 1: Access tests.** Use the `batch`, `section`, `master`, `head` fixtures and `hod_fixtures.appoint`.

```python
def test_closed_semester_keeps_the_title_line_but_not_the_page(...):
    # another Section's student, semester.status = "COMPLETED"
    assert project in access.listed_projects(student)
    assert access.openable(student, [project]) == set()
    assert not access.may_save(student, project)

def test_a_bookmark_from_a_closed_semester_can_still_be_shortlisted(...):
    Bookmark.objects.create(user=menon, project=project)
    assert access.may_save(menon, project)

def test_hod_sees_only_their_branches_and_loses_them_on_handover(...):
    assert project in access.listed_projects(cse_hod)
    assert project not in access.listed_projects(ece_hod)
    remove_branches(cse_hod)
    assert not access.listed_projects(cse_hod).exists()

@pytest.mark.parametrize("sharing, students, seen_by", [
    ("PRIVATE", False, {"owner"}),
    ("INSTITUTION", False, {"owner", "admin", "head", "cse_staff", "ece_staff", "cse_hod", "ece_hod", "picked_staff"}),
    ("INSTITUTION", True, EVERYONE),
    ("DEPARTMENT", False, {"owner", "admin", "head", "cse_staff", "cse_hod"}),
    ("DEPARTMENT", True, {"owner", "admin", "head", "cse_staff", "cse_hod", "cse_student", "picked_student"}),
    ("PEOPLE", False, {"owner", "picked_staff"}),
    ("PEOPLE", True, {"owner", "picked_staff", "picked_student"}),
])
def test_who_sees_a_shortlist(...): ...
```

`EVERYONE` is all the named people. `picked_staff` is ECE staff and `picked_student` is a CSE student; both are in `ShortlistPerson` in every case.

- [ ] **Step 2: Page tests.** `test_every_role_has_saved_projects_in_the_sidebar` (all six in `NAV`), `test_signed_out_is_sent_to_sign_in`, `test_student_has_no_shortlists_tab_until_one_is_shared`, `test_empty_tabs_say_how_to_start`.
- [ ] **Step 3: Implement.** Sidebar item: label "Saved Projects", icon `bookmark`, `saved:bookmarks`. Place it after Project Titles where a role has that item, and after Project Reports for the HoD. Empty text: "No bookmarks yet. Use the bookmark button on any project."
- [ ] **Step 4: Run** `apps/saved apps/core apps/accounts/tests/test_hod_phase1.py apps/achievements/tests`, then `manage.py makemigrations --check --dry-run` with `config.settings.test`. Update existing tests that list the exact menu.

---

### Task 2: Bookmarks, notes and buttons

**Files:** Create `controls.py`, `templates/saved/_bookmarks.html`, `_controls.html` (project page), `_row_controls.html` (lists), `static/js/saved.js`, `tests/test_bookmarks.py`, `tests/test_controls.py`. Modify `templates/projects/detail.html`, `projects/list.html`, `reports/titles.html`, `dashboard/hod_section.html`, their views, `static/css/app.css`.

**Consumes:** Task 1's `access` functions and models.

**Produces:**

- `services.set_bookmark(user, project, on: bool) -> bool`, raising `ActionNotAllowed` when `may_save` is false.
- `services.save_note(user, project, text) -> Bookmark`.
- `controls.states(user, projects) -> dict[int, State]`; `State` has `bookmarked`, `has_note`, `following`, `may_follow`, `may_shortlist`, `in_shortlists: int`.
- POST `saved:bookmark` and `saved:note` at `/saved/<project pk>/bookmark/` and `/note/`. The bookmark form posts the wanted state, `on=1` or `on=0`, so a repeat is harmless. With `Accept: application/json` it answers `{"on": bool}`.

- [ ] **Step 1: Service and privacy tests**

```python
def test_bookmarking_twice_keeps_one_row_and_its_note(...):
    services.set_bookmark(kumar, project, True)
    services.save_note(kumar, project, "Possible patent")
    services.set_bookmark(kumar, project, True)
    assert Bookmark.objects.get().note == "Possible patent"

def test_hod_cannot_bookmark_outside_their_branches(...):
    with pytest.raises(ActionNotAllowed):
        services.set_bookmark(ece_hod, project, True)

def test_admin_never_sees_or_changes_another_persons_note(admin_client, ...):
    assert "Possible patent" not in admin_client.get(reverse("saved:bookmarks")).content.decode()
    assert admin_client.post(note_url, {"note": "x"}).status_code == 404
    assert Bookmark.objects.get().note == "Possible patent"

def test_note_text_is_not_in_the_audit_log(...): ...
def test_note_over_1000_characters_is_refused_and_kept_in_the_form(...): ...
def test_script_in_a_note_is_shown_as_text(...): ...
```

- [ ] **Step 2: Page and control tests.** `test_closed_project_is_a_title_without_a_link` (also shows year, semester and "closed"), `test_untitled_project_says_untitled_project`, `test_deleting_an_empty_batch_removes_its_bookmark`, `test_each_list_has_a_bookmark_button` (four pages), `test_titles_print_and_excel_are_unchanged`, `test_states_use_the_same_number_of_queries_for_5_and_30_projects`, `test_search_appears_after_30_bookmarks`.
- [ ] **Step 3: Implement.** Use `get_or_create` against the unique constraint. In `titles_report`, page `(row, project)` pairs for the HTML page only and keep `rows` as it is for exports. Do not nest forms: lists use one hidden form per action, filled by the button's `form`, `name` and `value`. `saved.js` posts with `fetch`, flips `aria-pressed` and the label, and submits the form normally if the request fails. Removing a bookmark that has a note asks: "Remove this bookmark and its note?"
- [ ] **Step 4: Run** `apps/saved apps/projects apps/reports apps/dashboard`.

---

### Task 3: Following and notices

**Files:** Create `following.py`, `templates/saved/_following.html`, `_categories.html`, `tests/test_following.py`, `tests/test_notices.py`. Modify `apps/projects/services.py`, `projects/deliverables.py`, `projects/problem.py`, `submissions/services.py`, `results/services.py`, `achievements/services.py`, `disputes/services.py`, `saved/apps.py`, and the control templates.

**Produces:**

- `following.CATEGORIES`: ordered `{key: (label, on_by_default)}` with keys `milestones`, `trl`, `achievements`, `completion` (on) and `hours`, `submissions`, `overdue`, `results`, `discussion` (off). Labels are the spec's.
- `following.wanted(follow, defaults: FollowDefaults | None) -> set[str]`.
- `services.set_follow(user, project, on) -> bool`, `services.save_defaults(user, keys)`, `services.save_categories(user, project, keys | None)`; `None` means use the defaults.
- `following.tell(categories, projects, title, link, *, actor=None, told=(), action="project.view", obj=None) -> None`. `categories` is one key or a tuple, and one match is enough. `title` and `link` are strings, or functions of the follower's matching projects.
- `following.send_overdue(now=None) -> int`, registered as "Overdue milestones told to followers".
- POST `saved:follow`, `saved:follow_settings`, `saved:follow_defaults`.

**`tell` works like this:** register `transaction.on_commit`; inside it, wrap everything in `try/except Exception` with `logger.exception`. Load follows for the projects with their defaults in one query each. Skip inactive people, the actor and anyone in `told`. Keep projects where the category is wanted and `can(user, action, obj or project)` passes. Send one `notify` per person, type `follow.<category>`. With no followers it costs one query.

**Where each event is reported**

| Category | Called from | Title | `action` |
| --- | --- | --- | --- |
| milestones | `approve_milestone`, `approve_milestones_up_to` | `{name}: M2 approved`, `{name}: M1–M3 approved` | `project.view` |
| milestones | `revoke_milestone` | `{name}: M2 approval withdrawn` | `project.view` |
| trl | `set_trl`, only when the level differs | `{name}: TRL 3 → 4` | `project.view` |
| milestones, trl | disputes `_resolve`, once, only when something changed | `{name}: Milestone and TRL agreed after a challenge` | `project.view` |
| achievements | achievements `verify`, when it has a project | `{name}: achievement verified` | `achievement.view`, with `obj` |
| completion | submissions `approve`, `mark_incomplete`, `reopen` | `{name}: project completed`, `marked Incomplete`, `reopened` | `project.view` |
| hours | `_notify_progress` | `{name}: new Project Hour`, `Project Hour updated` | `progress.view` |
| submissions | deliverables submit | `{name}: M2 submitted` | `project.view` |
| submissions | final `submit` | `{name}: final project submitted` | `progress.view` |
| results | results `release`, all the Section's projects in one call | `{review} results released for {name}`, or `for 5 projects you follow` | `progress.view` |
| discussion | discussion post | `{name}: new discussion message` | `discussion.view` |
| discussion | problem `decide` (approve) and `define`, when text changed | `{name}: problem definition updated` | `project.view` |

`{name}` is `following.name(project) -> str`: the title cut to 80 characters, then `(Batch 4, <offering>)`; without a title, `Untitled project (Batch 4, <offering>)`. Links go to the matching project tab; results for several projects link to `saved:following`. `told` is the exact recipient list the function already passes to `notify`.

`send_overdue` finds each open project's first pending milestone, as `_due_reminders` does. It reports it when the deadline has passed, nothing is awaiting a decision, and the deadline is later than `follow.created_at`. The key is `follow-overdue:{follow.pk}:{progress.pk}:{deadline}` through `remind_once`. Title: `{name}: M2 is overdue`. Followers who are Batch members or its Mentor are included, since nothing tells them today.

- [ ] **Step 1: Preference tests**

```python
def test_defaults_are_the_four_major_categories(...):
    assert following.wanted(follow, None) == {"milestones", "trl", "achievements", "completion"}

def test_project_setting_beats_defaults_until_reset(...):
    services.save_defaults(menon, ["trl"])
    assert following.wanted(follow, defaults) == {"trl"}
    services.save_categories(menon, project, [])      # nothing at all is a valid choice
    assert following.wanted(follow, defaults) == set()
    services.save_categories(menon, project, None)
    assert following.wanted(follow, defaults) == {"trl"}

def test_only_someone_who_can_open_the_project_can_follow(...): ...
def test_unknown_category_is_refused(...): ...
```

- [ ] **Step 2: Notice tests**, with `django_capture_on_commit_callbacks(execute=True)`. One parametrised test covers every table row: a follower with that category gets exactly one notice with the exact title, and one without it gets none. Then:

```python
def test_actor_and_people_already_told_get_no_second_notice(...): ...
def test_follower_with_two_roles_gets_one_notice(...): ...
def test_follower_who_lost_access_gets_nothing(...): ...
def test_section_mentor_is_not_told_about_discussion_they_cannot_read(...): ...
def test_notice_has_no_reason_comment_marks_or_message_text(...):
    assert notice.message == ""
def test_releasing_a_section_sends_one_notice_for_two_followed_projects(...): ...
def test_setting_the_same_trl_sends_nothing(...): ...
def test_error_while_telling_does_not_undo_the_approval(monkeypatch, ...):
    # notify raises: the milestone stays approved and the error is logged
def test_rolled_back_action_tells_nobody(...): ...
def test_overdue_is_sent_once_and_not_for_deadlines_before_the_follow(...): ...
def test_extended_deadline_can_be_reported_overdue_again(...): ...
def test_tell_uses_the_same_queries_for_2_and_40_unfollowed_projects(...): ...
```

- [ ] **Step 3: Implement**, importing `apps.saved.following` inside each calling function, as those services already do across apps.
- [ ] **Step 4: Following tab.** Defaults first in a closed `<details>`, then the projects, each "Default updates" or "Custom updates" with Change, "Use defaults" and Unfollow. Closed-semester rows say "Semester closed. No more updates." Page tests: `test_following_tab_shows_custom_and_default`, `test_another_persons_follow_cannot_be_changed`.
- [ ] **Step 5: Run** `apps/saved apps/projects apps/submissions apps/results apps/achievements apps/disputes apps/notifications`.

---

### Task 4: Shortlists

**Files:** Create `templates/saved/_shortlists.html`, `shortlist.html`, `shortlist_form.html`, `_add_to_shortlist.html`, `tests/test_shortlists.py`. Modify `services.py`, `views.py`, `urls.py`, `saved.js`, control templates.

**Produces:**

- `services.save_shortlist(owner, shortlist | None, *, name, sharing, department=None, students=False, people=()) -> Shortlist`
- `services.delete_shortlist(owner, shortlist)`
- `services.set_shortlists(owner, project, ids: set[int])`: the tick-box result for one project; only the owner's lists.
- `services.save_remark(owner, entry, text)`, `services.remove_entry(owner, entry)`
- URL names `saved:shortlist_new`, `shortlist`, `shortlist_edit`, `shortlist_delete`, `remark`, `entry_remove`, `add_to_shortlist`, `people_search`.
- Audit codes `shortlist.create`, `shortlist.share` (old and new sharing, department, students, number of people) and `shortlist.delete`.

- [ ] **Step 1: Ownership and sharing tests**

```python
@pytest.mark.parametrize("url", ["shortlist_edit", "shortlist_delete", "remark", "entry_remove"])
def test_nobody_but_the_creator_can_change_a_shortlist(url, admin_client, head_client, ...):
    # both can see it (INSTITUTION), both get 404, and nothing changes

def test_ticking_another_persons_shortlist_is_refused(...): ...
def test_student_cannot_create_a_shortlist(...): ...
def test_remarks_are_shown_to_students_when_shared_with_them(...): ...
def test_turning_students_off_hides_it_from_picked_students_too(...): ...
def test_hod_sees_a_count_instead_of_other_branches(...):
    assert "2 projects outside your branches" in page and "their remark" not in page
def test_closed_semester_project_stays_as_a_title_line_for_viewers(...): ...
def test_one_project_can_have_a_different_remark_in_each_shortlist(...): ...
def test_same_name_twice_is_a_form_error_not_a_crash(...): ...
def test_department_sharing_needs_a_department(...): ...
def test_script_in_a_name_or_remark_is_shown_as_text(...): ...
def test_shortlist_of_a_deactivated_creator_is_still_visible(...): ...
def test_people_search_returns_students_only_when_students_are_allowed(...): ...
```

- [ ] **Step 2: Implement.** Changing how it is shared drops people or department values that no longer apply. The department starts as `faculty.department`. People search needs two characters, returns ten active people by name or login ID, and is open only to people who may create shortlists. Without JavaScript the form takes login IDs, one per line, and names any it does not recognise.
- [ ] **Step 3: Copy beside the student switch:** "Students will see every remark in this shortlist, including ones you add later. A shortlisted Batch may read its own." Delete asks: "Delete this shortlist and its remarks? People you shared it with will no longer see it."
- [ ] **Step 4: Run** `apps/saved apps/audit apps/core`.

---

### Task 5: Whole-feature checks and documents

**Files:** Create `var/test_saved_visual.py` (ignored by git, like the others there). Modify the four `analysis/academic_project_management_*.md` documents: business rules, permission matrix, SRS and interface design.

- [ ] **Step 1:** Query-count tests for all three tabs and one shortlist at 5 and 30 rows.
- [ ] **Step 2:** Visual test in headless Chrome at 1440, 768, 390 and 320 px: each tab, the project page, the four lists, the shortlist form. Assert no sideways scrolling and 44 px buttons on phones. Look at every picture. Repeat bookmark, follow and add to shortlist with JavaScript off.
- [ ] **Step 3:** On a private copy of the demo database, on a free port, do the real actions as all six roles: bookmark and note; follow, approve a milestone and read the notice; share a shortlist with students and take it back; close a semester and confirm the title lines stay.
- [ ] **Step 4:** Back up and restore onto a throwaway PostgreSQL and confirm the new tables come back. This also proves the migration on PostgreSQL. Never use the live database.
- [ ] **Step 5:** Add the rules to the documents, with new BR numbers after the last one used.
- [ ] **Step 6:** Run the full suite in two parts, each with its own `--basetemp`. Expected: only the two known `test_mentor_reports_ignore_the_status_filter` failures. Lint with ruff.
- [ ] **Step 7:** Report the results, then ask before migrating and restarting the demo. Live is a separate question after that.
