# Head of Department pages, Sections first

**17 December 2026 · Design agreed in interview, awaiting approval · Replaces the page layout of the 15 December HoD plan**

An HoD opens APMS and sees their department as Sections, one small tile each, with a red number wherever Batches need attention. A tile opens the Section: its Mentors with phone and email, their Batches, and each Batch's students with attendance. From a Batch, the HoD can open the full project page, read-only. A Mentors tab shows the same Sections from each Mentor's side. Everything else the current HoD pages show is cut.

Builds on [the 15 December plan](../../../analysis/head-of-department-plan.md) (appointments, scope, attention rules), which stays in force except where **Rules that change** says otherwise.

## Why

The user wants HoD pages that are simple and follow how an HoD thinks about the department: **1. the Sections of their branches, 2. the Batches and individual students in a Section, 3. the Mentors.**

The current pages don't scale to a real department. They have five tabs, every one titled "Dashboard", and no Section level. Live data for Semester II 2026–27:

| Branch | Sections | Batches | Students |
| --- | --- | --- | --- |
| CSE | 25 (II Year 11, III Year 8, IV Year 6) | 289 | about 1,770 |
| ECE | 16 | 181 | about 1,060 |
| Most others | 1 per Year | 2–37 per Year | — |

So today a CSE HoD gets 289 Batches in one list and 1,770 students in one table, and an HoD of a one-Section branch gets a Branches table with a single row. A Section has 1–4 Mentors (usually 2), each with about 6 Batches of about 6 students. Most of the 37 Mentors work in 5–6 Sections across 3–5 branches. No HoD is appointed on live yet, so the pages can change without disrupting anyone.

## Goals

- The whole department fits on one screen, phone included, and shows where the problems are.
- From sign-in, reach any Batch's students and its Mentor's phone in two taps.
- Find any student, Batch or Mentor in the HoD's branches by search.
- Full read-only access to a Batch's project.

## Non-goals

- Any action for HoDs: approving, editing, posting, reminding, scheduling. HoDs gain viewing rights only.
- Changes to appointments, handovers or the attention rules (15 December plan).
- Database changes. None are needed.

## Anti-goals: what would make this a failure even if it works

- Rows that carry many facts. The user saw Section rows with counts, attention, milestone, attendance and Mentors as a table, a list and cards, and judged them "more complex with hods cannot be productive". The home page carries one signal per Section.
- Any data outside the HoD's branches leaking through a page, file, search result or export.
- Buttons on the read-only project page that look usable to an HoD.

## Approaches

| Approach | Trade-off | Outcome |
| --- | --- | --- |
| 1. Rebuild in place, in three steps checked on the demo | Smaller looks, caught early; three demo checks | Recommended, not chosen |
| **2. Rebuild in place, all at once** | Fastest to finish; one demo check at the end, so a wrong look is found late | **Chosen by the user** |
| 3. Give HoDs the Head of Projects' pages filtered to their branches | Least new code, but brings back the dense M1–M18 grid and Head-only buttons (Send alert, Remind) to hide | Ruled out |

Within the chosen approach, the project page is **the existing page with HoD viewing rights added**, not a separate read-only copy. A copy would drift from the real page every time a tab changes. The page already shows each action only when `can()` allows it (the `may` flags in `apps/projects/views.py`), and HoDs hold no action permissions.

## What HoDs get

### Pages

| Page | Where | Replaces |
| --- | --- | --- |
| **Sections** (home) | Dashboard, first tab | Needs attention, Batches, Branches, Students tabs |
| **Section page** | A tile | The HoD Batch page (`dashboard/hod_batch.html`) |
| **Project page** | "Open project ›" on an opened Batch | — (new access) |
| **Mentors** | Dashboard, second tab | Today's Mentors tab |
| **Search** | Top bar | — (new) |

The page title stays "Dashboard" with the tabs **Sections · Mentors**. The semester picker shows only when the HoD can choose between semesters (for example, Semester I read-only and Semester II active). The branch tick-boxes go.

### Sections home

```
Dashboard
34 Sections · 25 Batches need attention
[Sections]  Mentors                                  Semester II ▾
II Year
  CSE   [I 3] [II] [III 1] [IV] [V 2] [VI] [VII] [VIII 2] [IX] [X 4] [XI 1]
  CSDS  [I] [II 1] [III]
III Year
  CSE   [I] [II 4] [III] [IV 1] [V] [VI] [VII 2] [VIII]
Red number: Batches needing attention
```

- **Grouping:** Year, then branch, then Section (user's choice). Years run II → III → IV. Sections run I, II … XI in numeric order (`Section.Meta.ordering` is by code, which puts IX before V, and `academics.models.ROMAN` stops at X).
- **One-branch HoD:** no branch label; each Year is one line of tiles.
- **Tile:** the Section's numeral. When Batches need attention, the tile is tinted red and carries their count. The count is distinct Batches with at least one attention reason. Tapping a tile opens the Section page. Each tile has an accessible name such as "Section X, 4 Batches need attention". Phone tap targets are at least 44 px.
- **Attention reasons:** unchanged from 15 December: blocked, overdue student submission, overdue Mentor evaluation, and awaiting a Mentor decision for 3 or more active days (`dashboard/hod.py`).
- **Meta line:** Sections shown, and distinct Batches needing attention.
- **Prime Sections:** a "Prime" line under their Year, shown only when one of its Batches has a student from the HoD's branches, and counting only those Batches.
- **Completed semester:** tiles show no red counts, because historical work is not current follow-up (15 December rule).
- **Export:** one **Excel** button: every permitted Batch, one row each, using today's Batch columns (Year, Branch, Section, Batch, Project title, Status, Needs attention because, Deadline, Waiting, Mentor, Mentor phone, Mentor email).

### Section page

```
‹ Dashboard
II Year · CSE · Section I                                   Excel  Print
12 Batches · 74 students · 3 need attention
┌ Dr. K. Rao · 6 Batches · +91 98480 11223 · k.rao@college.example
│ ▸ Batch 2  Crop Disease Detection from Leaf Images
│            [Blocked] Unresolved milestone issue
│ ▾ Batch 4  Bus Tracking App for College Transport
│            [Overdue student submission] M3 Proof-of-Concept Development · due 12 Dec
│     Roll number  Name                  Attendance
│     24CS041      E. Mahesh  Leader       19 of 20
│     24CS046      C. Venkatesh            12 of 20   (red: below 75%)
│     Open project ›
│ ▸ Batch 1  Smart Attendance using Face Recognition
│            On track · M3
└ Mrs. P. Lakshmi · 6 Batches · phone · email
  ▸ Batch 7 …
```

- **Title and meta:** the Section's full name, then its Batches, permitted students, and Batches needing attention (left out when none). The Section belongs to one semester, so the page has no semester picker. "‹ Dashboard" returns to the home with the same semester selected.
- **Mentor headings:** name, Batch count here, phone and email as `tel:` and `mailto:` links, "No phone or email recorded" when missing. Mentors with Batches needing attention come first, then by name. Batches without an active Mentor gather under **No Mentor assigned** at the end.
- **Batch row:** number, project title ("No title yet" when empty), then either every attention reason with its detail and deadline or wait (as `_hod_reasons.html` does today), or the Batch's state and current milestone, e.g. "On track · M3". Under each Mentor, Batches needing attention come first (blocked, overdue, late evaluation, awaiting; then earliest deadline), then the rest by number.
- **Opening a Batch:** in place, without leaving the page (a `<details>` element; no `:has()` in CSS). It shows the Batch's permitted students: roll number, name, a Leader tag, and attendance as "present of recorded" project hours this semester. Withdrawn entries are excluded, and "No records" is shown when nothing is recorded. Attendance below 75% is red. Below the students is **Open project ›**.
- **Opening from search:** a request for a particular Batch (for example `?batch=<id>`) renders that Batch open and scrolls to it.
- **Exports:** **Excel** and **Print**: one row per permitted student, columns Mentor, Mentor phone, Batch, Project title, Status or Needs attention because, Roll number, Name, Leader, Attendance. The print layout groups rows by Mentor and Batch. The scope line and Prime note go on top, as today.
- **No Batches yet:** the page says so. Enrolled students not yet in a Batch are not listed, as today.
- **Completed semester:** Batch rows show the Batch's final state, without attention reasons.
- **No project yet:** a Batch without a project record shows no "Open project ›".

### Project page, read-only

- **Who:** an HoD may open the project of any Batch their scope permits, in any eligible semester of the current academic year (active or completed, as 15 December). This includes a shared Prime Batch with at least one of their students. A Batch is never permitted only because it shares a Section or Mentor with one that is.
- **What:** every tab exactly as the Head of Projects sees it, minus any action:
  - Overview, Problem, Milestones (with submitted files), TRL
  - Reviews, including released marks. The Results tab lists only released reviews (`results.services.released_reviews`), so unreleased marks stay hidden.
  - Final Submission, Achievements
  - Progress (project-hour notes and attendance), Discussion
- **Shared Prime Batch:** the project page shows the whole Batch, including members from other branches. The Section page, search and exports still list only the HoD's own students.
- **Files:** the HoD may open files that belong to a permitted project: submitted milestone files and their templates, review files, final submissions, achievement proofs, and the photos of the project's students.
- **Navigation:** the page's links back lead to the HoD's Section page, not to the project finder (which HoDs can't open). The left menu keeps Dashboard marked.
- **Rankings:** stay unavailable to HoDs.

### Mentors tab

```
Dashboard
24 Mentors · 25 Batches need attention
Sections  [Mentors]                                  Semester II ▾
Mr. A. Kiran      +91 90000 41122  a.kiran@college.example   [II CSE V 1] [II CSE X 4] [III CSE III]
Mr. S. Iqbal      +91 90000 52233  s.iqbal@college.example   [II CSE II] [II CSE VIII 2] [III CSE II 2]
```

- **Rows:** one per Mentor with an active assignment on at least one permitted Batch in the selected semester: name, phone, email. A Mentor assigned to a Section but holding none of its Batches doesn't appear, here or on the Section page.
- **Tiles:** one per Section where that Mentor mentors permitted Batches. Each tile is red with that Mentor's count of Batches needing attention there.
- **Tile labels:** Year numeral, branch code and Section numeral ("II CSE X"). One-branch HoDs get no branch code ("II · X").
- **Order:** Mentors with the most Batches needing attention first, then by name.
- **Tapping a tile:** opens that Section page at the Mentor's heading.
- **Counts:** only the HoD's own Sections count (15 December rule). Pending decisions, overdue evaluations and last project hour are no longer separate numbers here; they surface as attention reasons on the Batches.
- **Exports:** none on this tab.

### Search

- **Where:** the top-bar box that other staff roles have. It's hidden for HoDs today (`templates/includes/header.html`) and posts to `projects:list`, which refuses HoDs. HoDs get their own scoped results page.
- **Finds:** within the HoD's permitted scope in the selected semester (the active one by default; a search started from an HoD page carries that page's semester):
  - students, by roll number or name. Only the HoD's own students, as on the Section page.
  - Batches, by number or project title
  - Mentors, by name or employee ID
- **Results:** a student or Batch opens its Section page with that Batch open. A Mentor opens the Mentors tab at their row.

### What goes

- **Templates:** `dashboard/hod_batches.html`, `hod_branches.html`, `hod_students.html`, `hod_batch.html`, and the Needs attention list on `hod.html`.
- **Routes:** `hod/batches/`, `hod/batches/<pk>/`, `hod/branches/`, `hod/students/`.
- **Other:** the branch tick-boxes and the "Show" filter.
- **Old links:** these return 404. Nobody holds HoD bookmarks yet.

## Rules that change

| 15 December rule | Now |
| --- | --- |
| Marks, rankings, free-text progress notes, discussions and submitted files stay outside HoD access | HoDs see the whole project page read-only: files, progress notes, discussions and **released** marks. Rankings stay hidden. |
| Restrict student rows to the HoD's branches | Still true on the Section page, search and exports. The project page of a shared Prime Batch shows all its members. |
| Excel and printable output for every HoD view | Excel and Print on the Section page; one Excel on the home. Mentors tab and project page have none. |
| Needs attention is the landing view | Sections tiles are the landing view; attention is a count per Section. |

Update the business rules, permission matrix, role permission matrix, SRS and `analysis/head-of-department-plan.md` with these changes alongside the code.

## Calls Claude made (the user saw them played back and said "looks right")

- Years II → IV; Sections in numeric order; no branch label for a one-branch HoD.
- Prime Sections as their own line, counting only Batches with the HoD's students.
- Attendance below 75% in red.
- Mentor order on the Section page and Mentors tab (attention first, then name); Batch order inside a Mentor (attention first, then number).
- "No Mentor assigned" group.
- A shared Prime Batch's project page shows the whole Batch.
- Rankings stay hidden.
- No red counts in a completed semester.
- Home Excel keeps today's Batch columns, a superset of the list played back.

Settled by Claude after reading the document as its builder (not yet seen by the user):

- The Section page has no semester picker; its back link keeps the semester.
- No red reasons in a completed semester's Section page.
- "Open project ›" is hidden when a Batch has no project record.
- Mentors without a permitted Batch don't appear.
- A search started from an HoD page carries that page's semester.
- The demo HoD covers CSE and ECE.

## Left to the builder

- **Permissions:** how to grant HoDs `project.view`, `progress.view` and `discussion.view` (role lists in `apps/projects/policies.py` use `roles.NON_HOD_ROLES`).
  - The scope check must go through `apps/batches/hod_scope.py` across all eligible semesters, not just the selected one.
  - `historical_access` currently allows only Mentor, Head and Admin into closed semesters; it needs the HoD case.
  - The six file rules (`milestone-files`, `milestone-templates`, `review-files`, `final-submissions`, `achievement-proofs`, `profile-photos`) each gain an HoD branch with the same scope check.
- **Read-only proof:** audit every project-page template and tab view for buttons or forms shown by role rather than by `can()` (for example `templates/projects/detail.html` line 121). Check that every POST handler refuses an HoD.
- **Reuse:** `dashboard/hod.py` (`batches`, `attention`, `counts`, `attendance`, `student_rows`), the export renderer, and the `hod.export` audit entry. Write the new Section and Mentor-tile functions there, loading in bulk; query counts must not grow per Section or per Batch.
- **Search:** URL and template names, and the exact matching rules (prefix or contains, case-insensitive).
- **Roman numerals:** a sort helper that handles numerals beyond X.
- **Styling:** follow the app's conventions:
  - `page_meta` for totals, `page_actions` for Excel and Print
  - the HoD role theme
  - no decorative icons, gradients or helper sentences (the user's "AI slop" rules)
  - 44 px tap targets on phones
- **Demo:** add an HoD login for **CSE and ECE** to the demo builder (Claude's call, so the Year-then-branch grouping the user chose is visible; screenshots cover the one-branch look).
  - It must be a dedicated account linked to a faculty member and appointed through the existing appointment service.
  - Give the demo enough CSE Sections across II, III and IV Year, with some Batches needing attention, that the tiles look real. Today the default demo builds only IV Year CSE and ECE Sections I–III.
  - Update `demo.txt` and `docs/demo-walkthrough.md` with the login.

## Verification

- **Tests:**
  - Replace `apps/dashboard/tests/test_hod_phase4.py` and `test_hod_phase5.py`; keep the phase 1–3 tests.
  - Cover the home tiles and counts, Section page scope (an out-of-scope Section or Batch is refused), and the Prime Batch cases from the 15 December plan.
  - Cover the project page:
    - in scope, out of scope, completed semester this year, previous year
    - every file kind
    - released versus unreleased marks
    - no action buttons, and POSTs refused
  - Cover search scope, export rows, and query counts.
- **Commands:** run with `.venv/Scripts/python.exe -X utf8 -m pytest apps tests -p no:cacheprovider` from `backend`, plus ruff.
- **Screenshots:** desktop and phone (1366×657, 1920×937, 390×844) of the home, a Section page with a Batch open, the project page as an HoD, the Mentors tab and search. Update the gitignored `var/test_hod_visual.py`.
- **Demo:** rebuild the demo (stop, back up `var/demo.sqlite3`, `create_demo_data --reset`, start), with the user's approval to restart it. The user checks everything on the demo once (approach 2) before any release.
