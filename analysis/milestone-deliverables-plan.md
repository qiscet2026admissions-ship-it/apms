# APMS milestone deliverables

**Implementation plan · 14 December 2026**

The plan covers 31 product decisions and 34 decisions about how students and Mentors use the Academic Project Management System (APMS). It includes proposed screen layouts, implementation steps and tests. Application changes are pending.

[Student screen](#student-screen) · [Mentor inbox and review](#mentor-inbox-and-review) · [Interaction rules](#layout-and-interaction) · [Usability tests](#usability-tests) · [Delivery sequence](#delivery-sequence-and-acceptance-tests)

Each Batch shares one set of evidence per milestone and can revise it as often as needed. The Mentor can identify what changed, return individual items and approve the milestone. A Reviewer can then see exactly which version supported that decision. The Head of Projects can distinguish missing student work from work waiting on a Mentor.

**Example** — M2 requires a literature survey PDF and a design diagram. One student uploads the survey and a teammate adds the diagram and submits V1 on 14 December. The deadline is 15 December. The Mentor accepts the survey and requests a clearer diagram. The Batch replaces only the diagram in V2. Approval on 20 December leaves the Batch on time. With a seven-day interval, M3 is due on 27 December. V1, its feedback and the original diagram remain available in history.

## Confirmed decisions

### Requirements and student work

| ID | Agreed behavior |
| --- | --- |
| Q1 | Deliverables inform milestone approval. Formal reviews award marks. Keep the existing ranking contribution from approved milestones and award no separate marks for files or links. |
| Q2 | Each Batch shares one submission per project milestone. Any current member may contribute or submit. Record each contributor and the student who formally submitted each version. |
| Q3 | The Head defines common requirements per semester in **Semester Setup**. Mentors can add guidance for their own projects without changing the common requirements. |
| Q4 | Each item takes a file or a URL with an optional note. Examples include a problem statement PDF, a design diagram, a repository link and a prototype demo URL. |
| Q5 | Allow several required and optional items per milestone. Normal approval requires all mandatory evidence. Missing optional items never block approval. With no configured items, keep direct approval. See Q10 for exceptions. |
| Q6 | Show future requirements read-only. Open the first pending milestone for submissions and unlock the next one upon approval. |
| Q7 | Members can edit the shared draft, replace files and **Save Draft**. **Submit for Approval** freezes a version and notifies the assigned Mentor. |
| Q8 | **Changes requested** requires feedback. Allow unlimited corrections and resubmissions with complete history. The usual sequence is Pending → Draft → Submitted → Changes requested → Draft → Submitted → Approved. |
| Q9 | Accept late work and display **Late**. Show Mentor waiting time separately from student lateness. |

### Decisions, access and communication

| ID | Agreed behavior |
| --- | --- |
| Q10 | The assigned Mentor may **Approve with Exception** for one milestone, for example after observing a live demo. Require written justification, record the decision in the audit log and show it to the Head. |
| Q11 | Students work within their own Batch. Only the assigned Mentor reviews items, approves, returns or grants an exception. Assigned Reviewers read submitted versions and feedback during evaluation and challenges. The Head monitors all submissions and exceptions. Admin has full visibility and audit access. Q30 governs historical access. |
| Q12 | Extend existing dashboards. Show students requirements, missing items, corrections and deadlines. Show Mentors pending approvals, resubmissions and overdue work. Show the Head completion, missing submissions, delays and exceptions by Section. Put evidence beside the Reviewer's evaluation. |
| Q13 | Send in-app reminders to the Batch 3 days and 1 day before the deadline. Notify the Mentor upon submission or resubmission and the Batch upon return or approval. Remind the Mentor when a decision has been pending for more than 3 days and escalate to the Head after more than 7 days. Notify the Head of each exception. |
| Q14 | Keep all previous approvals valid. In active semesters the Head can configure remaining work. Preserve historical and archived records. |
| Q15 | **Approve through** stops at the first missing mandatory item. Apply Q27 to submitted evidence. Exceptions always require a separate decision and justification for each milestone. |
| Q16 | Offer **Select from Milestone Deliverables** alongside uploading in formal reviews and final submission. Reuse an approved file from the same project, keep its exact version and avoid duplicating file contents. |
| Q17 | Allow final submission once its usual prerequisites are met, even with pending milestones. To mark a project **Completed**, require approval of every milestone with mandatory items. Valid exceptions and prior approvals count. Preserve **Mark Incomplete** and the existing challenge rules. |

### Configuration, history and accountability

| ID | Agreed behavior |
| --- | --- |
| Q18 | For each ordered item the Head sets a name, instructions, File / URL / Either, allowed formats (such as PDF, PNG or JPG) or unrestricted, a maximum within server limits, required status and an optional downloadable template. |
| Q19 | Keep immutable V1, V2 and subsequent submissions. Record the submitter, time, files or URLs, notes, feedback and decisions for each. Corrections can replace individual items while retaining accepted evidence. |
| Q20 | Apply semester and Batch deadline extensions. Judge student timeliness by the first complete formal submission against its effective deadline. Track subsequent corrections separately. Saving a draft never establishes timeliness. |
| Q21 | Revoke only the latest approved milestone. Require a reason, notify the Batch, preserve the approval history, restore the deadline schedule and reopen corrections. Suspend later submissions and decisions until reapproval. Retain later work and any evidence already used in evaluations. |
| Q22 | An assigned Reviewer can cite the exact submitted evidence in a Milestone / Technology Readiness Level (TRL) challenge. Agreed changes to progress must respect evidence, exceptions, revocation and deadline rules. |
| Q23 | Lock the checklist structure for the semester milestone when the first Batch formally submits. Continue allowing deadline extensions and instruction clarifications. Preserve the requirements each version used. |
| Q24 | Provide a **Milestone Deliverables Report** with Excel export. Filter by academic year, semester, year of study, branch, Section, Mentor and milestone. Show submission and on-time percentages, pending approvals, average approval time, resubmissions, missing mandatory items and exception approvals. |

### Screens, storage and timing

| ID | Agreed behavior |
| --- | --- |
| Q25 | In **Project → Milestones**, expand the current milestone. Show the deadline, “1 of 2 required items ready”, item status, templates, **Upload**, **Add link**, **View**, **Replace**, notes, **Save Draft** and **Submit for Approval**. Expand earlier versions on demand. Keep future items read-only. |
| Q26 | Link **Pending Approvals** from the Mentor dashboard. Order oldest first, filter by Section and milestone, preview supported documents and highlight changed items. **Approve & Next** and **Return & Next** move to the next entry under the same filters. |
| Q27 | The Mentor marks each submitted item **Accepted** or **Correction required**. Require actionable feedback on each flagged item. Only flagged items need replacement. Carry accepted items forward and approve once the submitted set is accepted and all required items are present. |
| Q28 | Copy names, order, instructions, templates, submission types, file limits and mandatory settings across semesters and academic years. The destination is independently editable and starts without submissions, decisions or locks. |
| Q29 | Default to **20 MB per file**, configurable by the Head. Encourage links for large videos and repositories. Admin monitors storage by year and semester with configurable warning thresholds. Retain every formal version. Remove superseded draft uploads only when unreferenced. |
| Q30 | After semester closure or academic-year archiving, only the assigned Mentor, Head and Admin retain read-only access. Student and Reviewer access ends, including through old file links. Project closure already prevents edits before semester closure. |
| Q31 | If the first complete submission was timely and approval comes after the deadline, calculate the next due date from the actual approval date plus the configured milestone interval. Respect applicable extensions. |

## Student and Mentor experience

Q32–Q65 capture the simpler screens chosen during the interview. The diagrams use the M2 example above. Names, dates and queue counts illustrate the workflow.

### Shared navigation

| ID | Agreed behavior |
| --- | --- |
| Q32 | On first entry, open the current task in **Project → Milestones**. Keep other milestones one selection away. |
| Q33 | These screen changes are for students and assigned Mentors. Retain the Reviewer, Head and Admin workflows in Q1–Q31. |
| Q34 | Use the same project identity, milestone names, evidence order and status language for both roles. Show actions appropriate to the viewer and preserve the existing approval rules. |
| Q35 | Put the current milestone, effective deadline, required item count and next action together where the student first looks. |
| Q36 | Give Mentors a compact **Pending Approvals** inbox. **All Batches** shows only the Mentor's assigned Batches. |
| Q37 | Show whose turn it is. Keep uploads, previews, feedback and decisions on the same screen and preserve the user's place. |
| Q38 | Emphasise one primary action at a time. Remove duplicate status displays, decorative charts and routine popups. Keep secondary actions available. |

### Mentor inbox and review

The Mentor should recognise the project before opening a document. The first line of the review answers what the Batch is building. The previous feedback explains what to verify.

```text
Pending Approvals (3)            Section ▾   Milestone ▾   All Batches

Batch 07   Smart Campus Parking   M2    1 file revised    2 days   Review
Batch 03   Library Search         M3    New submission    1 day    Review
Batch 12   Campus Shuttle         M2    2 files revised   3 hours  Review
```

**Desktop review** · Batch 07 has replaced the diagram. The survey was already accepted.

```text
Batch 07  ·  Smart Campus Parking                         1 of 3
Help drivers find a free parking space using live sensor readings.
M2  ·  Literature and design     V2  ·  Submitted 18 Dec  ·  V1 on time
────────────────────────────────────────────────────────────────────────
Diagram.pdf · Revised     Survey.pdf · Accepted  │ Project details ▸
                                                │
          Previous feedback                     │ Design diagram
          “Show how a failed sensor             │ Show sensor failures.
           affects availability.”               │
                                                │ ○ Accepted
              [ Diagram preview ]               │ ○ Correction required
                                                │
          Zoom   Fullscreen   Download          │ [ Feedback           ]
────────────────────────────────────────────────────────────────────────
Return & Next                Skip for now                 Approve & Next
```

The action bar stays in view. In this example, **Approve & Next** becomes available when the Mentor accepts the diagram. **Return & Next** becomes available once each submitted item has an outcome and at least one needs correction. Each flagged item requires feedback.

| ID | Agreed behavior |
| --- | --- |
| Q39 | Keep Batch, project title and a short objective visible with the evidence. Refresh all three on every Batch change. |
| Q40 | Expand **Project details** in place for the abstract, scope, members, previous milestone submissions, Project Hour advice and current TRL. Collapse it initially. |
| Q41 | Put the previous correction request beside the exact revised item. Keep it visible while the Mentor checks the change. |
| Q42 | On desktop give about 70% of the review width to evidence and 30% to context and decisions. Stack the same information on phones. |

### Student screen

The student sees the correction request on V1. After the replacement finishes saving, the primary action changes to **Resubmit for Approval**. The Batch keeps the on-time status earned on 14 December, even when it resubmits on 18 December.

```text
Batch 07  ·  Smart Campus Parking
‹   M2 of 5  ·  Literature and design   ›      All milestones ▾

Due 15 Dec  ·  V1 on time               Changes requested
1 of 2 required items accepted          Your Batch needs to act

Design diagram
“Show how a failed sensor affects availability.”
Diagram.pdf  ·  Riya  ·  14 Dec         [Replace file]
Instructions   Template   Mentor guidance   Add note

▸ Accepted (1)  ·  Literature survey    View
▸ Version history                       Saved ✓
```

| ID | Agreed behavior |
| --- | --- |
| Q43 | On return, bring the first flagged item and its feedback into view. Highlight only work requiring attention. Keep accepted items collapsed and accessible. |
| Q44 | Offer instructions, templates, project-specific Mentor guidance and relevant Project Hour advice beside the upload or link control. |
| Q45 | Show each file or link's contributor and timestamp. Identify the student who submitted the version separately. |
| Q46 | Autosave files, links and notes. Show **Saving…**, **Saved ✓** or **Retry**. Keep **Save Draft** as a secondary action. Only an explicit submission freezes evidence and alerts the Mentor. |
| Q47 | Change the primary action with the state below. Never require students to upload an accepted item again. |

| Student state | Primary action | Result |
| --- | --- | --- |
| Required evidence missing | **Upload** or **Add link** | Open the first missing item. For Either, offer both choices. |
| All required evidence saved | **Submit for Approval** | Freeze the first complete version and show **Awaiting Mentor**. |
| Submitted | **View Submission** | Open the read-only version and show the wait separately from timeliness. |
| Changes requested | **Fix & Resubmit** | Focus the first flagged item with **Replace** or **Edit link**. After corrections save, require **Resubmit for Approval** to send the next version. |
| Approved | **Go to Next Milestone** | Open the next available milestone. At the end, show the approved record and history. |

### Continuous Mentor review

| ID | Agreed behavior |
| --- | --- |
| Q48 | Show Batch, project title, milestone, new submission or revised item count, and elapsed wait on each row. Order oldest first within the Section and milestone filters. |
| Q49 | Open a resubmission on the first changed item with previous feedback. Keep unchanged accepted items collapsed and available to inspect. |
| Q50 | **Skip for now** moves to the next pending review. Keep the skipped version pending with its original waiting time and offer it again at session end. |
| Q51 | Autosave unfinished feedback and item decisions privately for the assigned Mentor. Resume on the same submission version. Publish feedback to the Batch only after an explicit return or approval. |
| Q52 | Switch files with document tabs. Provide inline preview, zoom and fullscreen where supported. Preserve each item's feedback when switching. |

### Layout and interaction

| ID | Agreed behavior |
| --- | --- |
| Q53 | Use one compact navigation row with previous, milestone number and title, next and **All milestones**. Browsing ahead keeps future work read-only. |
| Q54 | Collapse unrelated navigation during review. Keep the Batch identity and review actions visible as the document scrolls. |
| Q55 | Expand details and version history on demand. Keep guidance near its item and correction feedback visible. |
| Q56 | Give routine actions a brief success message. Reserve confirmation for consequential changes such as revocation. Keep required reasons and the Q10 exception action separate. |
| Q57 | Use neutral surfaces, consistent type and few borders. Pair green with completion labels, amber with pending labels and red with correction or overdue labels. Always include text. |
| Q58 | On phones, use one column, touch-friendly controls, expandable previews and a persistent primary action. Keep the focused field and feedback visible above the action bar and keyboard. |

**Phone review** · Keep the same document, decision and context when the layout changes.

```text
Batch 07 · Smart Campus Parking
Find a space using live sensor readings.
M2 · V2              Project details ▸
Diagram.pdf · Revised     Survey.pdf
Previous feedback
“Show how a failed sensor affects
 availability.”
[ Expand preview ]      [ Fullscreen ]
Accepted  ○    Correction required  ○
[ Feedback                          ]
──────────────────────────────────────
Return & Next   Skip   Approve & Next
```

### Interruptions and recovery

| ID | Agreed behavior |
| --- | --- |
| Q59 | Save changes to different items independently. If two members edit the same item, preserve both contributions and identify the competing edit before either replaces the other. |
| Q60 | On disconnection, retain unsaved work where possible, identify what still needs saving and offer **Retry**. Prevent duplicate uploads, submissions and decisions after a lost response. |
| Q61 | Restore the last accessible milestone, selected document, unfinished feedback and queue filters automatically. Recheck access and version before showing saved work. |
| Q62 | When preview is unavailable, offer an authorised download or the submitted external link. Keep the current review position. |
| Q63 | Keep Batch and title visible. Clear the previous preview, feedback and controls before showing another Batch. Advance on approval or return only after the server confirms success. |
| Q64 | Summarise approved, returned and skipped submissions at session end. Offer **Review Skipped** and **Done**. |
| Q65 | Use the [usability tests](#usability-tests) to check speed, click counts, context and recovery on desktop and mobile. |

```text
Review session complete
8 approved  ·  3 returned  ·  2 skipped

[ Review Skipped (2) ]     [ Done ]
```

## Proposed implementation

The following design, edge cases and metric definitions are recommendations for implementing the decisions above.

**Proposed defaults** include direct approval when all items are optional and none have been submitted, retaining fixed dates when no interval exists, and reporting exceptions without evidence separately from the submission rate.

### Data model and migration

Keep [MilestoneProgress](../backend/apps/projects/models.py#L122) as the single source of Pending or Approved progress per project and milestone. Derive the draft and review labels from the records below. This preserves the ranking calculation, optional student note and existing progress bar. Display a separate student timeliness label and a Mentor waiting time in [project views](../backend/apps/projects/services.py#L266).

| Proposed records | Fields and constraints |
| --- | --- |
| Requirement and guidance | Attach ordered requirements to [MilestoneDefinition](../backend/apps/years/models.py#L81). Store the Q18 settings, protected template reference, stable item ID and configuration revision. Record the first formal submission time on the definition. Keep Mentor guidance on the project milestone. |
| Shared draft | One draft per progress record with a revision for the whole set and one per item. Store the contributor, time, note and file or URL. Keep one selected value per requirement and retain conflicting edits separately until resolved. Link unchanged items to accepted evidence. |
| Private Mentor draft | One record per assigned Mentor and submission version. Save provisional item decisions, feedback and the current item. Keep these separate from published feedback, approvals and reports. |
| Navigation and review session | Store the user's last milestone, document and queue filters within the relevant project or semester. Track decided and skipped submission versions for each review session. |
| Submission and items | Unique version number per progress record. Capture the actor, submission time, effective deadline, requirement snapshot including instructions and templates, and optional omissions. Each supplied item holds exactly one protected file reference or URL, its contributor and its note. |
| Item reviews and decisions | Append item outcomes and feedback against the reviewed version. Record approvals, returns, exceptions and revocations as dated events with the actual actor, affected items and reason. For an exception without a submission, preserve the requirements and missing items as they stood at approval. Preserve earlier events on reversal. |
| References | Link selected evidence to review versions, current and previous final files and challenge citations. Keep file references protected against deletion. Index current submissions by project and submission time for the queue. |

Use additive migrations. Start existing definitions with empty checklists. Keep approval timestamps, notes, rankings, clock history and closed projects intact. Do not manufacture submissions or recalculate past results. When configuring an active semester, preview affected pending Batches and identify prior approvals separately.

Extend [setup and saving](../backend/apps/years/services.py#L325) and [copying](../backend/apps/years/services.py#L82). Block deletion or reordering that would detach evidence, including after revocation. Before the first submission, preserve affected drafts, flag changed requirements and revalidate on the next save or submit. After the first submission, freeze identity, order, types, limits, required flags and templates across all Batches. Keep instruction revisions. Include drafts and history in [project cleanup checks](../backend/apps/projects/services.py#L66).

### Screen behavior and recovery

**Build context from existing data.** Read the [project title and objectives](../backend/apps/projects/models.py#L51). Show the first short objective, falling back to an excerpt of the abstract or description. If missing, show the Batch identifier and a short “Objective unavailable” label. Reuse the [member list](../backend/templates/projects/detail.html#L42) and [Project Hour advice](../backend/apps/projects/views.py#L155). Distinguish prior correction feedback from general guidance. Load the current version and its item decisions together. Keep the project header in view while [previewing or downloading](../backend/apps/files/views.py#L11). Use the [existing preview formats](../backend/apps/files/services.py#L91) for PDFs, PNG, JPEG, WebP and plain text. Provide a download for other files.

**Save a draft.** Give each item its own revision. Send only changed items. If two students edit the same revision, retain both file references or link and note values, show names and times and let them choose which contribution to keep. Protect both candidates from cleanup until resolved. A different item's successful save must survive the conflict. Keep the shared draft revision for the final submission check.

**Recover after interruptions.** Show **Saved** only after acknowledgement. Retain pending edits while the screen is open and retry with the same request identifier. If the browser loses an unsent file, explain which file needs reselection. Reconcile the server record before repeating a submission or decision. A repeated request must return the original result without sending a second notification. Do not advance the queue on a failed request.

**Restore the right view.** On first visit, show the current milestone or first changed item. On return, restore the accessible selection for the same version. A new correction or version takes priority over an older selection. Revalidate membership, assignment, project state and open challenges. If access changed, clear stale content and return to an authorised screen. If work is suspended, preserve it read-only until it reopens.

**Move between Batches.** Save private review edits before switching. If that save fails, keep the review open with **Retry**. Clear the old document and decisions, then load the next eligible submission under the current filters. Ignore delayed responses for the previous Batch. Bind decisions to the Batch, milestone and exact version displayed. An empty filtered inbox should say that no approvals match and offer to clear the filters. Recheck skipped entries before offering them again. Count each submission version once in the session summary and replace its skipped count if subsequently decided.

### Submission and approval workflow

1. **Save and submit.** Use the existing [semester then project lock order](../backend/apps/projects/services.py#L193), then lock progress and draft. Recheck membership, open state, current milestone and configuration revision. Check item revisions for edits. Before submitting, wait for outstanding saves, resolve conflicts and verify the whole draft revision. If a teammate changed the set, show the update for review before submission. Validate all mandatory items, freeze the next version and lock the structure atomically. A repeated click must create one version and one notification.
2. **Review.** Bind the form to the exact version and assigned Mentor. Compare files, links and notes with the previous version. On an explicit decision, commit the item outcomes, feedback and milestone decision together. A return opens a correction draft. Carry acceptance forward only for unchanged evidence. Require corrections for flagged items and allow the Batch to omit an optional item. On approval, verify all submitted items are accepted. Recheck eligibility before advancing the queue.
3. **Handle omissions.** Permit direct approval of optional-only milestones when nothing has been formally submitted. Never turn a draft into submitted evidence. An exception lists the unmet requirements, records the Mentor's reason and leaves missing files unavailable for reuse.
4. **Apply one approval check.** Call it from [single approval](../backend/apps/projects/services.py#L422), [Approve through](../backend/apps/projects/services.py#L451) and [challenge settlement](../backend/apps/disputes/services.py#L167). In bulk, approve only the consecutive eligible milestones. Return the approved range and the first blocker, such as “M3 needs an accepted design diagram.” Never grant a bulk exception.
5. **Revoke and resolve challenges.** Extend [revocation](../backend/apps/projects/services.py#L498) to preserve versions, reopen corrections and pause later queues and reminders. Resume them in order after reapproval. During a challenge, keep normal approval controls locked. Within the paired proposal process, allow only the Mentor to record item acceptance or an individual reason for an exception. Validate the entire proposed advance before settling. If blocked, keep the challenge open and show the missing evidence. For a rewind, record the challenge reason, reverse approvals newest first and restore each affected clock. Commit the agreed milestone and TRL together.

### Deadlines and notifications

Compare the first complete submission time with the stored effective deadline, including equality as on time. Preserve this comparison through corrections, extensions and revocation. Use the APMS local calendar for due dates. A submission awaiting review shows **Awaiting Mentor** with elapsed time. A late first submission also retains **Late**.

Extend the [clock restart](../backend/apps/projects/services.py#L337) so timely evidence qualifies even if approval is late. For offset schedules, use the actual approval date plus the difference between the later and approved milestone offsets, at local end of day. Keep [Batch extensions ahead of semester extensions](../backend/apps/projects/services.py#L105) and preserve explicit extended dates when recalculating. Save reversible [clock frames](../backend/apps/projects/services.py#L385).

**Mixed and older schedules.** In a bulk action, apply the existing timing test to each row, allowing a timely first submission to satisfy it. Restart from the last approved milestone in the action only if every approved row qualifies. Preserve existing behavior when all milestones lack evidence requirements. If a legacy schedule has no interval, keep its fixed dates and flag it to the Head.

Use the [scheduler](../backend/apps/core/scheduler.py) and [reminder service](../backend/apps/notifications/services.py#L42) for Q13. Key deadline reminders by Batch, milestone, effective due date and threshold. Send only while student action is due. Key decision reminders by submission version and threshold. Restart the wait on resubmission, pause while suspended and stop on a decision or closure. Resolve recipients from current assignments, preserving historical attribution. Update the [dashboard feed](../backend/apps/core/updates.py#L64) to avoid duplicate or misleading reminders.

### Access, storage and reuse

- Enforce Q11 and Q30 in services, screens, reports, exports and direct file requests. Use [project membership and assignment checks](../backend/apps/projects/policies.py#L29). Another Mentor in the Section cannot inspect evidence. Restrict shared student drafts to the Batch and Admin. Only the assigned Mentor can resume their own private review draft. Reassignment preserves published history and prevents the incoming Mentor from seeing the outgoing Mentor's private notes. Recheck the actual actor for decisions because [Admin bypasses role and scope checks](../backend/apps/core/permissions.py#L83).
- Register evidence and templates as protected semester file areas in [download policy](../backend/apps/files/policies.py#L6). Apply the same rules to preview and download, including the original uploader. Use [protected storage](../backend/apps/files/services.py#L42) and existing safe preview types. Validate type, file size and HTTP or HTTPS URLs on the server. A version preserves the URL string. External page content can change.
- Upload one draft file per request. After a successful replacement, [discard](../backend/apps/files/services.py#L80) only unreferenced draft files after commit. Count unique stored file records for usage, including templates and history. Verify backup and restore with reused files.
- In [formal reviews](../backend/apps/evaluations/models.py#L32) and [final uploads](../backend/apps/submissions/models.py#L44), list only currently approved files from that project. Validate destination permissions and checklist requirements. Store selection time and selector separately from original upload metadata. A later revocation removes the source from new selections. Retain existing selections and [evaluated versions](../backend/apps/evaluations/models.py#L120). Keep URLs visible as evidence in the milestone and challenge.
- Preserve [final submission prerequisites](../backend/apps/submissions/services.py#L31), including final review release or no reviews planned, and the required final checklist. During [completion](../backend/apps/submissions/services.py#L132), check all active mandatory definitions, even when a progress row has yet to be created. List blocking milestones alongside **Complete** in the [final tab](../backend/templates/submissions/project_tab_final.html#L61). Keep the shared dispute check for both closing actions. Apply the evidence check only to successful completion.

### Reporting defaults

Use a single filtered query for the [report](../backend/apps/reports/views.py) and [Excel export](../backend/apps/reports/excel.py). Give the Head and Admin the full report and Mentors their assigned Batches. For each Batch, a reached milestone is either already approved or the first pending milestone. List suspended later work separately. Include the numerator and denominator beside percentages. Display a dash for an empty denominator.

| Measure | Proposed calculation |
| --- | --- |
| Submission % | Count Batch milestones with a complete formal submission divided by reached Batch milestones with mandatory requirements. Exclude future work, prior approvals without a checklist and exceptions without a complete submission. Show excluded categories separately. |
| On-time submission % | Timely first complete submissions divided by all first complete submissions in the same group. Count each Batch milestone once. |
| Pending approvals | Count current submitted versions awaiting Mentor action. Show elapsed time and flag waits beyond 3 and 7 days. Show suspended work separately. |
| Average approval time | For each currently approved milestone with submitted evidence, sum time awaiting the Mentor across its versions. Average those totals, excluding student correction time, suspended time and open waits. |
| Resubmissions | Count formal versions after V1. Draft saves contribute zero. |
| Missing mandatory items | List each required item still absent from formal evidence for reached, unapproved milestones. Distinguish draft-only items and corrections requested. |
| Exception approvals | Count currently effective exceptions, with Batch, milestone, Mentor, reason and date. Retain revoked exceptions in audit history. |

**Report acceptance example.** Of ten Batches that reached M2, six submitted complete evidence, one received an exception without submitting and three have yet to submit. Five of the six submitted on time. Show 6/9 submitted (66.7%), 5/6 on time (83.3%) and one exception. If two of the six resubmitted once each, show two resubmissions and keep both percentages unchanged.

## Usability tests

These are Q65 acceptance targets for the future implementation. Run the same tasks on desktop and phone with a student and an assigned Mentor. Use the M2 example, at least two documents and a second pending Batch. Record elapsed time, clicks or taps and any wrong selection. Count only deliberate user actions after the stated starting point. Verify that the next Batch receives a fresh set of controls.

| Task | Starting point and success condition | Target |
| --- | --- | --- |
| Identify the next student action | Start when the returned milestone is visible. The student names the diagram and the required correction without help. | Within 5 seconds |
| Access current deliverables | Enter **Project → Milestones** for the first time. The current checklist is already open. | Immediately, zero extra actions |
| Open a pending review | Select the pending entry in the inbox. The correct project and first item requiring attention open together. | 1 click or tap |
| Switch documents | Select another document tab without losing feedback on the first item. | 1 click or tap |
| Approve and open the next Batch | Start with all required items present and all submitted items accepted. Activate **Approve & Next**. Verify the saved decision and the new Batch identity. | 1 click or tap |
| Check project context | Read the objective, expand details to check previous advice and return to the same evidence. | Stay on the review screen |
| Resume unfinished work | Leave after a successful draft save, reopen the workspace and verify the selected item, private feedback and filters. | Automatic, zero restore actions |

### Recovery and privacy checks

- Edit separate items simultaneously, then replace the same item from two sessions. Verify independent saves, both competing values and one explicit resolution before submission.
- Interrupt an upload, a private feedback save and a decision response. Retry each. Confirm a single stored result, a single notification for each formal action and no private feedback visible to students.
- Change Mentor assignment, revoke approval or close the semester while a review is open. Retry and reopen using the old link. Verify Q11, Q21 and Q30, including file access.
- Switch Batches while the previous preview is loading. Test an unsupported file and a URL. Verify the correct Batch, fallback action, preserved position and empty controls for a fresh review.
- On mobile, open the keyboard, expand the preview and rotate the phone. Verify the active field and primary action remain reachable. Check labels without relying on colour.
- Skip two of thirteen submissions, approve eight and return three. Verify the Q64 summary, unchanged wait times and the filtered list when **Review Skipped** is selected.

## Delivery sequence and acceptance tests

| Phase | Deliverable | Evidence that it works |
| --- | --- | --- |
| 1. Setup and compatibility | Migrations, Head editor, independent copy and structure lock. Update the [business rules](academic_project_management_business_rules.md#L381), [file restrictions](academic_project_management_business_rules.md#L1111), [SRS](academic_project_management_srs.md#L347), role matrix and data model together. | Migrate an active and an archived semester. Prior approvals and rankings remain unchanged. Copy and edit a template independently. Ensure a locked checklist permits clarifications and rejects structural edits. |
| 2. Student workflow | [Milestones tab](../backend/templates/projects/detail.html#L243), responsive student actions, shared autosave, correction guidance, validation, version history and protected files. | Two members contribute. Verify the five-second task, conflict resolution and retry. Reject future or cross-Batch writes, invalid types and oversized files. Accept a URL. Double submit creates just V1. A simultaneous setup edit cannot change the requirements captured in V1. |
| 3. Mentor workflow | Filtered inbox, responsive review with project context, private drafts, decisions, session summary, exceptions, revocation, deadlines and notifications. | Run the December example end to end. Confirm the reused survey, both diagrams, one resubmission and correct dates. Test a late V1, extensions, bulk stopping, reassignment, 3/1-day reminders, 3/7-day escalation and repeated scheduler runs. |
| 4. Reviews and closure | Evidence selection, challenge citations, paired settlement and completion checks. | A challenge cannot skip evidence. A rewind restores dates and pauses later work. A reused file survives revocation. Pending mandatory work allows final submission and blocks completion. Test **Mark Incomplete**, open challenges and projects without requirements. |
| 5. Oversight and rollout | Dashboards, Excel, storage warnings, historical permissions and backup verification. | Run the desktop and phone usability tests. Reconcile a known set of Batches across dashboards and export. Verify deduplicated storage totals. Deny direct links after closure to students and Reviewers. Restore a backup and open old versions as the assigned Mentor. |

Extend the [clock](../backend/apps/projects/tests/test_clock_restart.py), [challenge](../backend/apps/disputes/tests/test_disputes.py) and [final submission](../backend/apps/submissions/tests/test_final.py) regression suites. Run the [backend checks and PostgreSQL tests](../backend/Makefile#L20) for transaction behavior, then walk the student, Mentor, Reviewer, Head and Admin screens.

Release the supporting services and checks together before enabling configuration. Pilot one milestone in an active semester. Compare report counts, alerts and deadlines against the pilot records before expanding. If issues arise, pause new configuration, retain submissions and keep approval checks active so older actions cannot bypass the requirements.
