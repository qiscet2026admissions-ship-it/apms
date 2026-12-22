# Head of Department

**15 December 2026 · Product scope confirmed · Phases 1–5 implemented, not yet deployed**

An HoD opens APMS, sees which Batches need attention across their branches, and finds the responsible Mentor's phone number or email. They can take the same information to a department meeting in print or Excel. The Head of Projects keeps institution-wide responsibility and all existing approval powers.

The interview confirmed the scope below (Q1–Q17). The implementation steps and acceptance tests are proposed work.

## Rules that change (17 December 2026)

The HoD pages were rebuilt around Sections: tiles by Year on the home page, a Section page with its Mentors, Batches and students, a Mentors tab, search, and a read-only project page ([design](../docs/superpowers/specs/2026-12-17-hod-sections-design.md)). Appointments, handovers, the access window and the attention reasons below are unchanged. Where this plan says otherwise, the table wins.

| 15 December rule | Now |
| --- | --- |
| Marks, rankings, free-text progress notes, discussions and submitted files stay outside HoD access | HoDs see the whole project page read-only: files, progress notes, discussions and **released** marks. Rankings stay hidden. |
| Restrict student rows to the HoD's branches | Still true on the Section page, search and exports. The project page of a shared Prime Batch shows all its members. |
| Excel and printable output for every HoD view | Excel and Print on the Section page; one Excel on the home. Mentors tab and project page have none. |
| Needs attention is the landing view | Sections tiles are the landing view; attention is a count per Section. |

**Results on the home page (19 December 2026).** Above the tiles, six cards report the semester picked in the bar over the same Sections and students as the tiles: Projects completed, Milestones completed, Average marks, Target TRL reached, Achievements and Project types ([design](../docs/superpowers/specs/2026-12-19-hod-landing-charts-design.md)). Each of the first five has a pie counting Sections in fixed bands, the department figure beside its title, and every Section's own figure below in its band's colour; Project types is one pie for the department. Average marks use released marks only: a review counts for a Section once its results are released there. A Prime Section counts only the HoD's own students for marks and achievements. A running semester shows its figures so far, and a card with nothing to count says None yet.

## Appointments and handovers

| Decision | Agreed behaviour |
| --- | --- |
| Authority (Q1, Q6) | HoDs monitor progress and contact Mentors outside APMS. They have no project editing, approval, assignment, scheduling, evaluation, result release or in-app reminder powers. |
| Appointing an HoD (Q10, Q11, Q14) | Admin or the Head of Projects selects an active faculty member, issues one dedicated HoD login and initial password, and assigns branches. The same person uses a separate login for Mentor or Reviewer duties. |
| Branches (Q2, Q3) | Select one or more branches explicitly, including across departments. Each branch can have at most one active HoD. A new branch starts unassigned. A faculty member's home department never grants access. |
| Duration (Q12, Q13) | Appointments continue until changed. An HoD can view and export active and completed semesters of the current academic year, including Semester I when it becomes read-only. Exclude semesters being set up, draft years and archives. |

Show the current HoD beside each branch before confirming a transfer. If CSE moves from one HoD to another during Semester II, the incoming HoD immediately sees CSE in both semesters of that year. The outgoing HoD loses CSE access, including through saved links and existing sessions, while keeping any other assigned branches. At year rollover the appointments persist and the previous year's records leave the HoD's view.

Keep the existing forced password change on first sign-in. The new password authority for the Head of Projects covers the initial password of a new HoD login only. Subsequent resets remain with Admin. Never transfer a former HoD's credentials to a successor.

## What the HoD sees

### Needs attention (Q5, Q15)

Open the active semester with **all assigned branches** selected. Show one row per affected Batch with its branch context, Section, Batch number, project title, reason, deadline or active waiting time, and current Mentor. Show all applicable reasons on the same row. Make the available phone number and email easy to use on a phone or computer. Show a clear message when contact details are missing.

| Reason | When it appears |
| --- | --- |
| Blocked | Immediately on an unresolved milestone or technology readiness level (TRL) issue, or a submission suspension. |
| Overdue student submission | As soon as required student work is overdue under the effective deadline and existing submission rules. |
| Overdue Mentor evaluation | As soon as a required Mentor evaluation is late under the existing review, session and reopening rules. A Reviewer's delay does not count against the Mentor. |
| Awaiting Mentor decision | At three active days of waiting. Exclude paused time and restart the wait for a resubmission. Keep the existing seven-day Head of Projects follow-up unchanged. |

Use the three-day threshold for the HoD list only. Existing reminders continue independently. A submission awaiting a Mentor decision must never appear as missing student work. A resolved reason drops off the list on refresh.

### Explore progress (Q5–Q9)

*Replaced on 17 December by the Section page and Mentors tab: see Rules that change.*

Keep **Branches** and **Mentors** one tap from the landing view. Allow an HoD to open any permitted Batch, including one with no outstanding issues. Keep the selected semester and branch filters when returning from a Batch.

| View | Visible and exportable information |
| --- | --- |
| Branches | Compare distinct Batches, progress and attention counts by branch. Open the matching Batches from a count. |
| Mentors | Responsible Mentor, available phone and email, assigned Batch count, pending decisions, overdue evaluations and last recorded project hour. Calculate workload from visible work only, even if the Mentor teaches elsewhere. |
| Batch | Project title, milestones, effective deadlines, blocker categories, TRL, last recorded project hour, review and evaluation completion status, and responsible Mentor with contact details. |
| Students | Names, roll numbers, branch and attendance for permitted students. Show attendance as present out of recorded project hours in the selected semester. Exclude withdrawn entries. Distinguish no records from zero attendance. |

Keep marks, rankings, free-text progress notes, discussions and submitted files outside HoD access. Show structured blocker reasons without exposing the underlying comments. Review status can show whether an evaluation is pending, overdue or submitted without disclosing scores.

## Shared Prime Batches (Q4, Q16)

An ordinary Section Offering has a branch. A Prime Section Offering can contain several branches and has no branch of its own. Determine a Prime Batch's participating branches from its members. A single matching member allows the HoD to see shared progress for **that Batch**. Always restrict student rows to the intersection of assigned and selected branches.

For example, Prime Batch 1 has two CSE students and one ECE student. Batch 2 in the same Section has only ECE students.

| Selection | Visible Batches | Visible students in Batch 1 |
| --- | --- | --- |
| CSE | 1 | Two CSE students |
| ECE | 1 and 2 | One ECE student |
| CSE and ECE | 1 and 2 | All three students |

In the combined view, CSE has one Batch and ECE has two, while the overall total is **two**. Count each Batch once per participating branch and once overall, including in the attention list and Mentor workload. Explain the overlap beside totals and in exports. Recalculate membership after student transfers. Never expose a different Batch just because it shares a Section or Mentor.

## Reports (Q9, Q12, Q16)

*Narrowed on 17 December: see Rules that change.*

Offer Excel and printable output, including browser Save as PDF, for every HoD view above. Include the academic year, semester and branch selection. Match the visible fields and filters, including Mentor contacts and permitted attendance. A CSE-only report excludes ECE student rows even when the requesting HoD also manages ECE.

Recheck access when generating each report. A handover stops future access to that branch. Copies already downloaded or printed remain with the recipient.

## Proposed implementation sequence

1. **Register the role and protect permissions.** Add a distinct HoD role in [core roles](../backend/apps/core/roles.py) and seed it without granting it to existing users. Keep the single Head of Projects rule. Enforce a dedicated login across role assignment paths. Review every use of `ALL_ROLES`, especially [rankings](../backend/apps/rankings/policies.py) and [project titles](../backend/apps/reports/apps.py), which currently grant broad access. Check direct URLs, search, updates, the assistant and downloads as well as menus.
2. **Manage appointments.** Link one HoD user to one existing [Faculty](../backend/apps/academics/models.py) record to avoid duplicating faculty. Store explicit branch assignments and enforce one current owner per branch in the database. Give Admin and the Head of Projects a dedicated appointment action in [accounts](../backend/apps/accounts/services.py). Save confirmed handovers atomically, detect concurrent changes and record the actor and old and new assignments. Exclude passwords from audit records. Deny HoD access without an active faculty member, enabled account and current assignment.
3. **Define the permitted records once.** Resolve the active academic year, eligible semesters, assigned branches, [Batch membership](../backend/apps/batches/models.py) and permitted students on the server. Apply this scope before aggregating, paginating, opening details or exporting. Reject out-of-scope identifiers and stale filters. Handle an empty assignment or no active year without falling back to institution-wide data.
4. **Build the HoD dashboard and read-only detail.** Reuse the [Batch status and evaluation rules](../backend/apps/dashboard/overview.py) with the permitted Batches and the [attendance calculation](../backend/apps/projects/services.py) with the permitted roster. Load related data in bulk. Keep completed semesters available through the selector without presenting historical work as current follow-up. When there is no active semester, offer any eligible completed semester.
5. **Add exports and verify.** Give HoDs a scoped export permission and reuse the [Excel and print renderer](../backend/apps/reports/excel.py). Generate rows from the same permitted data as the screens. Avoid granting the general report permission, which includes unreleased marks. Record export events with actor, time, report and scope. Update the business rules, permission matrix, domain model and requirements alongside implementation.

## Acceptance tests

| Scenario | Expected outcome |
| --- | --- |
| Provisioning | Admin and Head of Projects can each issue a new HoD account and initial password. First sign-in forces a change. Only Admin can reset a password. The person's teaching account and faculty headcount stay unchanged. |
| Competing assignments | Two simultaneous handovers cannot leave two HoDs for one branch. A stale confirmation cannot silently override a later handover. Removing the final branch leaves no HoD data access. |
| Year and semester changes | Test both semesters, Semester I becoming read-only, a midyear transfer, no active semester, no active year and rollover. Recheck an old link and an export request from a session opened before the transfer. |
| Branch isolation | Use the Prime example above, an unrelated branch and a Mentor working across branches. Check counts, names, attendance and contacts on screen and in both report formats. Repeat after a roster change and a Mentor reassignment. |
| Attention timing | Check just before and at three active days, pauses, resubmission, extended deadlines, a reopened evaluation and two reasons for the same Batch. Verify one row and the unchanged seven-day Head of Projects rule. |
| Permission boundaries | Try direct links, changed filter values, downloads and write requests. No unrelated records, marks, rankings, notes or files are exposed. No approval, edit or reminder succeeds. Existing roles retain their current permissions. |
| Desktop and mobile | From sign-in, identify the urgent Batch and reach the Mentor's contact details within two taps. Compare branches, filter, open attendance, return and export without losing context. Check long names, missing contacts, empty lists and print layout. |
| Performance and regression | Compare query counts for small and large cohorts to catch per-Batch queries. Run focused account, permission, dashboard, report and year tests, then the backend suite. Exercise concurrent handovers on PostgreSQL. |

Implementation approval is still required for the schema, permission changes and screens. No migration, account creation or deployment is part of this plan.
