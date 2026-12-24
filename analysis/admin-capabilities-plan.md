# Admin capabilities and corrections

**20 December 2026 · Agreed product plan · Implementation pending**

Give Admin a short route to existing academic tools and a way to correct a person or Batch without waiting for another approver. Keep existing Admin powers intact. New tools should let Admin unblock work while the assigned staff make academic decisions.

## What Admin cannot do today

This assessment covers a standalone APMS Admin in the local working tree on 20 December. An account with additional assignments may have other options. The [permission check](../backend/apps/core/permissions.py#L74) skips role and record scope for Admin. Workflow state, assignment checks inside services and checks on individual pages still apply. The separate [Django admin site](../backend/apps/core/admin.py#L5) is read-only.

| Area | Limit today | What already works |
| --- | --- | --- |
| People | Admin cannot correct a [roll number or branch](../backend/apps/academics/views.py#L270), an [employee ID](../backend/apps/academics/views.py#L396), or a mistaken [final status](../backend/apps/academics/services.py#L23). Import rejects existing IDs. | Change contact details, student placement, supported statuses and faculty roles. Reset passwords and assign the Head of Projects. |
| Head of Department (HoD) | Returning a faculty member to Active can leave the dedicated [HoD login disabled](../backend/apps/academics/services.py#L189). A duplicate appointment and [new branch assignments](../backend/apps/accounts/services.py#L312) are then both blocked. | Appoint an HoD, transfer branches between eligible accounts and reset passwords. |
| Batch formation | An unassigned Admin cannot create or confirm a Batch as its Mentor or reopen general formation once Review 1 starts. The dedicated [Leader and Move actions](../backend/apps/batches/policies.py#L153) require the Batch Mentor. | Before the lock, Admin can reopen formation. While formation is open the full edit form can change the roster and Leader, even when the board hides the link. |
| Mentor handover | Admin cannot [initiate a change for just one Batch](../backend/apps/batches/changes.py#L187). The request form can open, but submission requires the current Mentor. | Decide a Mentor's request or [replace a Mentor across all their Batches in a Section](../backend/apps/batches/services.py#L240). |
| Student moves | Admin cannot use the Mentor's transfer action or approve an incoming transfer for the receiving Mentor. Existing [moves](../backend/apps/batches/changes.py#L140) stay within one Section. Editing placement alone does not move the Batch membership. | Mentors can move students between their own Batches. Across Mentors the receiving Mentor decides. |
| Academic decisions | Admin alone cannot [review individual milestone deliverables](../backend/apps/projects/deliverables.py#L1035), [approve, return or mark a final submission Incomplete](../backend/apps/submissions/policies.py#L68), raise or settle a [Milestone or TRL dispute](../backend/apps/disputes/services.py#L135), or take an [HoD event decision](../backend/apps/achievements/policies.py#L125). | Admin can approve eligible milestones, manage dispute deadlines, cover an outside event without an active Mentor and [reopen a closed project with a reason](../backend/apps/submissions/services.py#L202) during its active semester. |
| Reviews | The first Section publication [locks scoring and rubrics](../backend/apps/reviews/policies.py#L18) for the whole review. Admin cannot assign a Batch's own Mentor as Reviewer or replace a Reviewer while their evaluation is submitted. | Manage sessions and [eligible Reviewer assignments](../backend/apps/reviews/scheduling.py#L224) after publication until review completion. |
| Evaluations and results | Admin cannot bypass session timing, directly change locked marks, [reopen after Section release](../backend/apps/evaluations/policies.py#L78), force or undo [result release](../backend/apps/results/services.py#L137), or edit a frozen ranking. | Admin can submit an open Mentor or Reviewer evaluation with an assigned evaluator, extend deadlines, reopen eligible submissions before release and release ready Sections. These powers stay. |
| Personal work | An Admin-only login cannot open the [Mentor's multi-Batch Project Hour screen](../backend/apps/projects/hour_views.py#L20), use the HoD's branch dashboard, edit another person's [Questions post](../backend/apps/questions/policies.py#L17) or accept an answer for them. | Correct attendance on eligible Project Hours with a reason, manage HoD appointments and moderate Questions. |
| Semester and system | Admin cannot bypass [semester closure checks](../backend/apps/years/services.py#L644), reopen a completed semester by unarchiving, edit audit entries, restore a backup in the app or grant Admin from All Users. | View history, search and export the audit log, and [create or download backups](../backend/apps/core/views.py#L53). |

The [permission matrix](academic_project_management_role_permission_matrix.md) describes broader overrides in several places. For example, §26 grants final approval and rules out reopening. The application enforces the opposite for a standalone Admin during an active semester. Keep this distinction when updating the rules during implementation.

## 1. Make existing tools easy to find

Keep the Admin dashboard. Add **Academic operations** as one sidebar entry. Group the 11 pages that opened successfully in a standalone Admin session and have no direct [Admin sidebar link](../backend/apps/core/navigation.py).

| Group | Destinations |
| --- | --- |
| Set up | Semester Setup, Mentors, Coordinators |
| Batches and projects | Batches, Projects |
| Reviews | Reviews & Rubrics, Sessions, Reviewers |
| Follow up | Results, Issues, Rankings |

Link each review to its evaluation progress. After an Admin submits marks, return to that review's progress with a success message. Currently [submission succeeds](../backend/apps/evaluations/views.py#L310) and redirects to the [personal worklist](../backend/apps/evaluations/views.py#L108), which returns 404 for Admin alone. Preserve the existing evaluator flow for Mentors and Reviewers.

Keep the Head's [overview](../backend/apps/dashboard/views.py) with the Head. Do not add a role switch or duplicate the Head dashboard. Changed on 23 December: Admin can open the Batches lists behind the Head's counts and remind Mentors, both from the [Admin dashboard](../docs/superpowers/specs/2026-12-23-admin-dashboard-full-design.md).

## 2. Give Admin one correction process

Start on the affected person or Batch. Show one preview with the current and proposed values, affected people, any pending requests that will expire and any reviews that will stay with the old Batch. Require a reason. **The Admin's confirmation applies the change immediately. No second approval is required.**

Recheck permissions, eligibility and the previewed state on the server before saving. Save related changes together. If another person changed the record or a session started during the preview, show the updated impact before retrying. A rejected or repeated submission must leave no partial change or duplicate notification.

Record the actual Admin, time, reason, affected records and before and after values in the [audit log](../backend/apps/audit/services.py). Notify affected people in the app after success. Keep private reasons and credentials out of notifications. Preserve previous decisions and audit entries.

### People and access

| Action | Agreed result |
| --- | --- |
| Correct a roll number or employee ID | Update the identifier and sign-in ID together on the same account. Reject duplicates and ambiguous matches. Keep passwords, roles, photos, linked academic records and the separate HoD login intact. Show which ID works at the next sign-in. |
| Correct an admission branch error | Allow an explicit correction of the original entry. Ordinary edits and promotion keep the branch fixed. Real changes of home branch are outside scope. If the current Batch would be invalid, include the compatible placement and Batch move in the same preview. Preserve earlier academic records. |
| Reverse a mistaken final status | Cover Passed Out and Discontinued for students, Retired and Left Institution for faculty. Verify identity and current student placement or faculty roles in the preview. Restore Active status and sign-in in one action. Do not automatically restore former duties or displace their current holders. |
| Restore an HoD login | For the same returning, active faculty member, verify the separate existing login and explicitly confirm current branches. Reuse the [branch handover checks](../backend/apps/accounts/services.py#L312). Never transfer credentials to a successor or create a duplicate login. |

### Batches

- **Change Mentor** for one Batch during the active semester, including after Review 1. Choose a different active Mentor assigned to the same Section. Exclude the Batch's Reviewers and check timetable clashes. Reuse [handover rules](../backend/apps/batches/changes.py#L207). Pending work and draft or reopened evaluations follow the new Mentor. Submitted evaluations retain the original evaluator. Leave other Batches alone.
- **Change Leader** directly to a current member. The new Leader immediately gains the existing proposal authority. Preserve pending proposals, formation status and confirmations.
- **Move student** directly within a Section, between Mentors or across Sections, including eligible Prime Sections. Use the same active academic year, semester and programme year. Both projects must be open. Keep at least two students in each Batch, one current membership per student and an active destination Mentor. Select a replacement in the same operation when the Leader moves.
- Update official Section, enrolment and membership together. Preserve the student's home branch except for an explicit admission correction. Recalculate current project, Mentor and HoD access, including Prime Batch visibility. Expire incompatible pending requests. Inform the student, affected Mentors and anyone whose duties change.

Existing Mentor requests and approvals remain unchanged. These new Admin actions do not reopen formation or unlock completed semesters.

## 3. Preserve marks when Admin moves a student

**The move takes effect immediately. Decide which Batch assesses the student separately for each review.** This rule applies only to Admin moves.

| At the time Admin confirms | Batch responsible for that review |
| --- | --- |
| Neither Batch's session has started | The destination Batch. Show its timetable. |
| Either Batch's first session has started, even if only the destination has finished | The original Batch. Keep its timetable, attendance, Mentor and Reviewer evaluation, assessed files and Section release. |
| Results already released | Keep the original marks and release. Show the student's own result from their current account. |

For example, a student moves from Section II to Section III after the Section II Mentor submits Review 1. The Section II Reviewer still marks that student for Review 1. Both scores appear together when Section II releases results. Review 2 follows Section III if neither session for it has started.

Use the [session start time](../backend/apps/reviews/scheduling.py#L483), including the exact start instant. Preserve the original responsibility through repeated moves, reopening an evaluation or later rescheduling. Keep one score per student per review in results, reports and rankings. Show the applicable timetable and released personal marks without granting general access to the former project's files, discussion or other students' results.

**Known residual risk.** In a local Mentor transfer between submissions, the old Batch retained the Mentor mark and the new Batch held the Reviewer mark. The student saw only the latter. In a second test after release, the original mark remained stored but the student's new Results tab had no row. Mentor-led transfers remain outside the new rule by agreement. Do not silently recalculate earlier results.

## Proposed delivery order and verification

1. **Navigation.** Add the entry and correct the submission return path. Test all 11 links, review progress and the success message with an Admin-only account on mobile and desktop.
2. **Corrections.** Add the shared preview, reason, audit and notification behaviour. Deliver account corrections, HoD recovery, single-Batch handover and Leader changes. Hold branch corrections that require a move until step 4. Check duplicate IDs, stale previews, concurrent changes, access after correction and rollback on failure.
3. **Review continuity before student moves.** Define how to retain each affected student's review assignment and original academic context. Today's [evaluation roster](../backend/apps/evaluations/models.py#L65) is captured [at submission](../backend/apps/evaluations/services.py#L239), too late for the agreed session rule. Verify [student results](../backend/apps/results/views.py#L45), [rankings](../backend/apps/rankings/services.py#L56), reports, notifications and HoD access before enabling moves. Bring any required schema or architecture changes for approval before implementation.
4. **Direct moves.** Test same and different Mentors, regular and Prime Sections, admission corrections, a moving Leader, minimum size, duplicate membership, pending transfers, repeated moves and two simultaneous edits. Cover immediately before and at session start, between evaluations, different Section release dates, after release and after closure. Check direct requests as well as mobile and desktop screens.
5. **Regression and documentation.** Verify existing Mentor approvals, Admin academic powers and locked records remain intact. Update the [business rules](academic_project_management_business_rules.md), permission matrix and [Batch decision](../docs/adr/0001-approve-mentor-batch-changes.md) alongside implementation, especially BR-14, BR-37–38, BR-71 and the separate Admin exceptions.

**Baseline evidence.** 181 existing tests passed against an in-memory database. Separate local checks reproduced the navigation, HoD recovery and result visibility issues above. These checks establish current behaviour. No deployed system was tested. Implementation is pending.
