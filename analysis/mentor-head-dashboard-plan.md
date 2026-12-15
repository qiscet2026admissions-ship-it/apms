# APMS Mentor and Head dashboard improvement plan

**15 December 2026 · Product decisions confirmed · Phases 1–4 built; phase 5 field testing pending**

Mentors should open APMS, see who needs them and start work immediately. The Head of Projects should see where the institution needs intervention and reach the responsible person within two clicks. Both workflows must work equally well on phones and computers.

[Success measures](#success-measures) · [Screen layouts](#screen-layouts) · [Counting rules](#counting-rules) · [Delivery and acceptance](#delivery-and-acceptance) · [Release checks](#release-checks)

The Q references trace the 16 decisions from the design interview. The layout, workflow and targets are agreed. Proposed defaults below describe how to handle cases such as overlapping reviews and concurrent reminders.

## Success measures

The interview identified four problems. Priorities are hard to spot, routine work takes too many clicks, screens have too much information and users switch pages repeatedly. Measure the following on the current and proposed dashboards with the same sample records (Q1, Q4, Q13).

| Task | Target on each device | Finish line |
| --- | --- | --- |
| Identify urgent work | Within 5 seconds | The user can name the highest-priority issue and the next action. |
| Open a pending task | 1 click | The relevant form, submission or decision opens directly from the visible task. |
| Find a struggling Batch | Within 2 clicks | The affected Batch and reason are visible. |
| Start a project hour | Within 2 clicks | The first editable Batch entry opens, including Section selection when needed. |
| Save and continue | 1 click | The entry saves and the next uncovered Batch opens. |
| Identify the responsible Mentor | Within 2 clicks | The Mentor's name appears beside the affected Batch. |

Count a tap as a click. Start from the loaded dashboard, with the user's role already selected. Measure the time to recognise the priority separately from page load time. Also record the full path for tasks below the first three. **Show all** adds one discovery click before the direct action. Record both clicks for these tasks so the test exposes the cost of keeping the first screen short.

## Screen layouts

### Shared behaviour

Keep a consistent order throughout the semester. Change the work that rises to the top as deadlines and academic events change (Q8, Q12, Q14–Q16).

- **Needs your attention** shows the total number of distinct open tasks and up to three rows. Each names the affected Section or Batch, reason, relevant date or waiting time and one clear action. **Show all** reveals the remaining work in the same order. Count two different decisions for one Batch separately.
- **Today** summarises relevant sessions, times and venues. Open the full schedule for details. A session and an evaluation can both appear when they serve different purposes. Offer the evaluation action once.
- **Progress** provides compact rows below the urgent work. On phones, stack the row contents with their labels. Keep actions and status words visible without swiping sideways, relying on colour or hovering.
- Hide empty groups. Collapse completed work. Keep **Updates** available on demand and remove its automatic sign-in and role-switch popup for these two roles. Leave announcements, resources, reports and full worklists in the existing navigation. Keep actionable items such as achievement verification in the task list.
- Return users to their role, filters, expanded list and scroll position. Refresh resolved work and counts. If a row disappears, focus the next available row. Discard stale selections after a permission, assignment or semester change.

### Mentor dashboard

| Position | Always visible when relevant | Opens on demand |
| --- | --- | --- |
| Header | Assigned Section context, Batch count and **Start project hour** or **Resume project hour** | Section chooser when the Mentor has several assignments |
| Priority work | Review a submission, evaluate, follow up, resolve an issue or complete a formation decision | The specific task, with all remaining tasks under **Show all** |
| Today | Published review sessions for the Mentor's work | Full schedule and existing review pages |
| My batches | Section, Batch number, project title, milestone progress, technology readiness level (TRL) and last project hour | Project details, records, history and the searchable **My Batches** list |

**Project hour workflow (Q2, Q5, Q6).** Open the first eligible Batch in the selected Section. Show previous advice and the current roster. Keep the existing defaults for completed work, pending work and attendance. The Mentor checks each student's attendance, records progress, adds issues and gives the next action. Keep optional milestone and review links available. **Save & next** records one entry and advances. A Batch selector allows meetings in any order. Show how many Batches have been covered and finish with a list of any remaining Batches.

Keep the existing validation. Completed and pending work are required. Next action is required unless everyone was absent. An all-absent entry records the missed meeting. Coverage means an entry was saved for this session, independent of attendance. Editing history and correcting attendance stay on the existing authorised screens.

### Head of Projects dashboard

| Position | Always visible when relevant | Opens on demand |
| --- | --- | --- |
| Institution overview | Active semester, Section and Batch totals, overdue student submissions, work awaiting Mentors and blocked Batches | Each count opens the matching Batches with Section, current Mentor and reason |
| Priority work | Decisions such as assigning missing Mentors, resolving scheduling gaps, setting issue deadlines and releasing eligible results | Existing setup, review, issue, evaluation progress or release screen |
| Today | Review sessions and immediate risks | Session list with venue filters and pagination |
| Progress | **Sections** by default, **Mentors** as an alternative view, year and branch filters | A selected Section's existing milestone and TRL register, review details and individual projects |

Support **Institution → Year → Branch → Section → Mentor → Batch** for exploration (Q3, Q7, Q9). The top counts take a direct route to the affected Batches. Keep them institution-wide and label the filters as applying to the progress list below. List each shared Prime Section once under its year, with a separate **Prime** filter. A Section without Batches can still need a Mentor or formation work.

In **Mentors**, show assigned Batch count, pending approvals, overdue evaluations and last recorded project hour. Let each count open its underlying records. A Mentor's most recent entry can conceal older gaps, so show each Batch's last entry in the detail list. Use **No entry recorded** when appropriate. Do not invent a meeting frequency, performance score or ranking.

### How priorities change

| Academic context | Mentor focus | Head focus |
| --- | --- | --- |
| Semester start | Form and confirm Batches, respond to transfers | Assign Mentors, resolve formation gaps and reassignment requests |
| Regular project work | Project hours, approvals, corrections and student follow-up | Delayed submissions, waiting decisions and open issues |
| Review preparation | Check required documents and scheduled sessions | Arrange reviewers and venues, clear publication blockers |
| Review day | Session details, attendance and eligible evaluations | Today's sessions, missing reviewers and marking progress |
| After a review | Complete or correct evaluations and address disputes | Late marks, issue deadlines and results ready for release |
| Semester end | Review final submissions and outstanding work | Resolve closure blockers and open Semester Closure |

**Proposed ordering for overlapping phases.** Rank blockers that prevent today's work first, then overdue actions, tasks due today and remaining work. Within a group, use the nearest deadline or longest active wait, then a stable Section and Batch order. Use actual session, publication and deadline records for each Section. One Section's review day must leave another Section's urgent work discoverable.

## Counting rules

Use one interpretation across dashboards, task lists, on-demand updates and reminder previews (Q6, Q9–Q11). Count distinct Batches for milestone summaries, individual decisions for task totals and assigned evaluations for marks. Label each unit. These counts answer different questions.

| Situation | Display and next action |
| --- | --- |
| A dispute or suspension prevents progress | **Blocked**. Explain the reason and link to the permitted resolution step. The Head can set a deadline or remind participants. The Mentor and Reviewer settle the issue. |
| A current formal submission awaits a decision | **Awaiting Mentor**. Open the exact submitted version. Exclude paused time from the waiting period. A passed milestone deadline alone does not make this a student delay. |
| The Mentor has returned work for correction | Keep **Changes requested** as the existing detail state until resubmission. Show this separately from missing first submissions. Retain the original submission's timeliness. |
| Required initial student work is missing after the applicable deadline | **Overdue**. Show what is missing and offer targeted follow-up. A saved draft alone never counts as a submission. |
| An open student action is approaching its deadline | **Due soon**. Show the effective date, including extensions. Use the existing Updates window of 48 hours as the proposed default. |
| No immediate action is due | **On track**. Keep progress visible without creating a task. |

**Proposed counting convention.** Use the first pending active milestone and the first applicable status above for each active Batch. For milestones with no required submission, preserve direct Mentor approval and never label a student file missing. When such a milestone is overdue, route it to the Mentor for a progress check. Later milestones marked **Behind** do not create extra overdue Batches. Show completed, closed and unformed work separately from active counts. Reconcile the total in the detail view, including corrections and progress checks, without adding more summary tiles.

**Example.** A Batch submits M3 on time. Four active days later the deadline has passed. The Mentor sees **Review M3** and the Head sees one Batch awaiting a Mentor. Student overdue stays at zero. If the decision is still pending at seven active days, the Head sees a follow-up task. Approval removes the pending decision. A return sends the next action to the Batch. A resubmission starts a new decision wait.

For evaluations, check the role, Section publication, actual session start and effective deadline, including extensions and reopened work. Offer **Evaluate** or **Continue** only while editing is allowed. An expired window shows the route to request more time or review the delay. Do not count a Reviewer's marks against a Mentor. After reassignment, open work follows the current Mentor and historical records keep the original author.

## Delivery and acceptance

The five phases follow the agreed order. The implementation choices below are recommendations. Preserve current permissions, academic rules, historical records and detail pages. Keep the existing Reviewer, Student and Admin experiences.

### 1. Simplify the two landing pages

Build a shared list of actions for the selected role and active semester. Give each action a stable identity based on its type and source record, including the submission version or evaluation role where applicable. Carry responsibility, reason, deadline, destination and urgency with it. Merge duplicates before sorting, counting or limiting the display. Apply the three-row rule only to Mentor and Head. Use the same underlying decisions in **Updates**. Read the full set of eligible tasks before applying either view's display limit.

Start with [dashboard services](../backend/apps/dashboard/services.py), [role routing](../backend/apps/dashboard/views.py), [Updates](../backend/apps/core/updates.py), [layout context](../backend/apps/core/context_processors.py) and [navigation](../backend/apps/core/navigation.py). The [faculty template](../backend/templates/dashboard/faculty.html) also serves Reviewers. Separate the Mentor rendering path before changing its layout.

**Acceptance**

- Five distinct tasks appearing in several sources produce a total of five, three initial rows and two additional rows under **Show all**. The highest-priority item stays first. With three or fewer, omit **Show all**.
- No automatic popup appears on sign-in or role switch for Mentor or Head. Manual **Updates** still opens. Opening it leaves announcement read state unchanged. Switching to Reviewer preserves that role's behaviour.
- A Mentor without Batches can still reach outstanding formation tasks. With no active semester, show the relevant setup or empty state and retain accessible menu entries. No empty panels or inaccessible actions appear.

### 2. Deliver the Mentor workflow

Link directly to [milestone review](../backend/apps/projects/deliverable_views.py), [evaluation forms](../backend/apps/evaluations/urls.py), problem and final submission tabs, [issues](../backend/apps/disputes/urls.py), formation and [Batch change requests](../backend/apps/batches/changes.py). Reuse the existing **Approve & Next**, **Return & Next** and evaluation navigation. Detailed decisions remain on their existing pages.

Extend the [project hour form](../backend/templates/projects/_progress_fields.html) and [project views](../backend/apps/projects/views.py) with a Section-scoped path to **Save & next**. Reuse [project services](../backend/apps/projects/services.py) for validation, attendance, advice, related milestones and notifications. Track coverage for the current run using saved entry IDs. Resume within the same signed-in session. Check eligibility again at save time and advance only after a successful save.

**Acceptance**

- One Section opens the first editable Batch immediately. Multiple Sections require at most one additional selection. Access is limited to the current Mentor's assigned Batches, including when another Mentor shares the Section.
- In a three-Batch session, visit Batches 1, 3 and 2. Show coverage after each save, allow a return to an existing entry and finish with three distinct entries. Repeating a save request cannot create duplicate attendance or notifications.
- Invalid entries stay on the same Batch with input preserved. A changed roster requires attendance review. An all-absent entry can omit the next action. A reassignment or closure blocks an unauthorised save.
- Completing a review removes the resolved task. Returning from a project restores the Section, expanded list and position. A dual-role faculty member sees only work for the selected role.

### 3. Deliver the Head overview and Mentor monitoring

Use the [cohort rules](../backend/apps/batches/services.py) for eligible Sections and Prime grouping. Compute totals from distinct Batch IDs. Group Mentor rows by current faculty identity and count separately within each filter. Use the [Head dashboard](../backend/templates/dashboard/head.html) for the overview and retain the existing selected-Section register behind its links. Preserve existing Section URLs, semester closure access, filtered sessions and result-release controls.

Load the overview in bulk. Fetch detailed milestone cells and reviewer records for the selected Section only. Use [deliverable decisions](../backend/apps/projects/deliverables.py), [evaluation deadlines](../backend/apps/evaluations/services.py) and [evaluation permissions](../backend/apps/evaluations/policies.py) to decide what is actionable. Align waiting labels with the reminder calculation, including paused time.

**Acceptance**

- A fixture with two branches sharing a Prime Section counts that Section once. A Section with multiple Mentors counts each Batch once. A Mentor assigned to two Sections has a single combined row under **All years** when both are in scope.
- Each filtered count equals the number of records it opens, including overdue evaluations. Each actionable Batch identifies the current Mentor or the missing assignment. A Section awaiting formation appears without inflating Batch totals.
- Check the M3 example above, a Batch extension, a reopened evaluation, a suspended submission, a returned item and a dispute. A completed evaluation retains its original evaluator after reassignment.
- Invalid or stale filters recover to an authorised view. Selecting a Section still exposes milestones, TRL, reviewer status, session details and links to the relevant projects.

### 4. Adapt priorities and target reminders

Apply the academic contexts above to the same task list. Retain scheduled in-app reminders. For milestone work, the Batch receives reminders three days and one day before the deadline when action is due. Remind the Mentor at three active days of waiting and escalate to the Head at seven. Keep the existing evaluation, final submission and dispute schedules.

Add a targeted **Remind** action. A Head selects one or several responsible Mentors. A Mentor selects one or several of their own Batches. Preview recipients, tasks and excluded duplicates before confirmation. Use [in-app notifications](../backend/apps/notifications/services.py). Keep [Section announcements](../backend/apps/announcements/services.py) separate because they reach both students and Mentors.

**Proposed 24-hour rule.** Track the last send per recipient and task, including the relevant version or review. Check both manual and scheduled reminders. Apply a rolling 24-hour window across senders. A new version, different recipient or distinct task has its own history. Keep scheduled threshold checks and escalation to the Head independent of a Mentor reminder. Recheck ownership, task state and delivery history together when sending. Persist the result so retries, concurrent requests and clearing the inbox cannot bypass the limit. The existing [Reminder record](../backend/apps/notifications/models.py) tracks a once-only key. Extend the delivery history for rolling checks if needed.

**Acceptance**

- Moving from a regular day to a review day promotes the relevant work without changing the navigation. Future or cancelled sessions never create an editable evaluation.
- Preview sends nothing. Confirming a selection reaches only eligible recipients and reports sent, skipped and no-longer-pending items. A resolved or reassigned task is rechecked before delivery. A reminder leaves the underlying work open.
- Two simultaneous sends to the same recipient for the same task deliver once. Another attempt at 23 hours 59 minutes is skipped. At 24 hours it is eligible if still pending. Exercise manual and scheduled sends in both orders. An escalation to a different recipient still proceeds.

### 5. Validate and roll out

Run the success measures with representative Mentors and Heads on a phone and computer. Use a regular day, a busy review day and a quiet day. Include several Sections, a shared Prime Section, a Mentor who also reviews, more than three urgent actions and a semester transition. Record actual times, clicks and any incorrect choices before and after the change. All measurements are pending.

**Acceptance**

- Check narrow phones from 320 px, desktop widths, keyboard navigation, readable status labels, touch targets, long names and empty states. The main workflow fits without horizontal scrolling.
- Preserve the existing Mentor query budget in [Mentor dashboard tests](../backend/apps/dashboard/tests/test_mentor_dashboard.py). Compare query counts on small and large fixtures for both roles. Prevent a new query per Batch, Section or Mentor. Retain the [120-session scenario](../backend/apps/dashboard/tests/test_tickets.py).
- Update tests that assume six visible tasks, one Section on first load, a Mentor resource card or automatic Updates for all roles. Keep checks for permissions, direct links, scoped resources, announcement state, reassignment and academic rules.

## Release checks

Use the [dashboard tests](../backend/apps/dashboard/tests), [Updates tests](../backend/apps/core/tests/test_updates.py), [project hour tests](../backend/apps/projects/tests/test_progress.py), [deliverable tests](../backend/apps/projects/tests/test_deliverable_review_fixes.py), [Batch changes](../backend/apps/batches/tests/test_batch_changes.py), [evaluation tests](../backend/apps/evaluations/tests) and [notification tests](../backend/apps/notifications/tests) as starting points. Add regression cases beside the responsible service.

1. Capture current timings and counts before implementation. Compare the new summaries with the matching inbox, register and report under the same filters.
2. Pilot with one regular Section and one Prime Section, including a Mentor with multiple assignments. Test reminders on controlled accounts before enabling them for the pilot.
3. Resolve incorrect counts, recipient errors and blocked workflows. Record any missed usability targets. Update the Mentor playbook and Head guidance with the final screens.
4. Expand after the pilot checks pass. Keep the previous landing views available during rollout and make targeted reminders independently reversible. A rollback must retain saved progress, decisions, marks and delivery history.

## Implementation status

**15 December 2026.** Phases 1–4 are built and covered by tests. The phase 5 sessions with Mentors and Heads have not been run, so every measurement is still pending.

| Phase | Where | Tests |
| --- | --- | --- |
| 1. Shared task list, three rows and **Show all**, no automatic Updates for Mentor or Head | `core/updates.py` (`tasks`, `urgency`), `dashboard/services.py` (`mentor_home`, `_task_rows`), `templates/dashboard/mentor.html`, `_tasks.html`, `static/js/dashboard-state.js` | `dashboard/tests/test_plan_tasks.py`, `core/tests/test_updates.py` |
| 2. **Start project hour**, **Save & next** and coverage | `projects/hours.py`, `projects/hour_views.py`, `templates/projects/hours.html`, `ProgressLog.client_token` (migration 0011) | `projects/tests/test_hour_run.py` |
| 3. Institution overview, one status per Batch, filtered Batch lists, **Mentors** view, **Prime** filter, follow-up at seven days | `dashboard/overview.py`, `dashboard/views.py` (`head_batches`), `_overview.html`, `_mentor_monitor.html` | `dashboard/tests/test_overview.py` |
| 4. Review-day priority, **Remind** with preview, shared 24-hour rule | `notifications/reminders.py`, `ReminderHistory` (migration 0003), `dashboard/remind.py`, `projects/deliverables.py` (scheduled reminders) | `dashboard/tests/test_remind.py` |
| 5. Rollout switches | `APMS_MENTOR_DASHBOARD_V2` restores the previous Mentor page; `APMS_TARGETED_REMINDERS` turns **Remind** off | `test_remind.py` |

Choices made during the build:

- **Mentor task wording.** A submission waiting for the Mentor opens its review page as **Review M*n***. A milestone that is due or overdue with nothing submitted becomes **Follow up M*n*** on the milestones tab. The two share one task identity, so they count once.
- **Head task wording.** Each Section or decision is its own row, such as **Finalise Batches**, **Publish Review *n* schedule** or **Release Review *n* results**. These rows replace the combined lines, such as "2 Sections block…". Overview counts carry the totals.
- **Removed from the Mentor dashboard.** The evaluation card, Achievements card and Resources card are gone. Evaluations and achievement verification appear as tasks. Resources stays in the menu.
- **Mentors view.** The last project hour is the newest entry the Mentor wrote on their Batches in scope.
