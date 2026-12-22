# Problem Definition page

**16 December 2026 · Design plan for Project → Problem · Implemented 16 December 2026, except Check similarity (waits for the similarity feature)**

Students write one shared project brief. The Batch Leader sends a complete version to the Mentor. The Mentor reads the proposal, edits it if necessary and makes one decision. Everyone with access to the approved definition can read it as a finished document.

## What the page looks like

Use the existing Project tabs and Batch navigation. Give the document a white surface, subtle dividers and comfortable reading width. Use APMS typography, indigo for Student controls and teal for Mentor controls. Pair every status colour with words. Make the project title the main heading and keep the Batch visible when the title wraps. Show the title once in reading mode.

### Batch Leader editing a returned proposal on a laptop

```text
III CSE A · Batch 07                              Returned for revision
Campus parking availability                              [Hide outline]
──────────────────────────────────────────────────────────────────────
Mentor feedback
Give the second objective a measurable target and a way to test it.
──────────────────────────────────────────────────────────────────────
Problem description                              │ 3 of 3 required
Drivers arrive without knowing which campus      │
parking areas have free spaces.                  │ ✓ Title
                                                 │ ✓ Description
Objectives                                       │ ✓ Objectives
1. Show available spaces by parking area.        │   Abstract
2. Reduce search time by 20% in a campus trial.  │   Scope
[+ Add objective]                                │
                                                 │ View approved
Abstract · Optional                         [+]  │ Version history
Scope · Optional                            [+]  │ Project profile
──────────────────────────────────────────────────────────────────────
Draft saved                 [Preview] [Check similarity] [Resubmit]
```

- **Write in place.** Use expanding text fields, clear focus outlines and a short hint with an example available on demand. For the description, ask “Who faces the problem, and what makes it difficult today?” Keep guidance out of the finished brief.
- **Put required content first.** Title, description and objectives count towards completion. Support adding objectives individually and preserve existing free-form text. Show populated optional sections in full. Let writers open empty Abstract and Scope sections when needed.
- **Make the outline useful.** Each section link moves focus to that section. Collapsing the sidebar gives the document more room. Keep feedback and save errors visible even when the sidebar is closed. Show contributors and timestamps in version history.
- **Keep actions within reach.** Use a sticky bottom bar with one primary action. Ordinary members see save status, Preview, Check similarity when available and a short line identifying the Leader who can submit. A missing field links directly to the input. Preserve all entered text after errors.

### Mentor reviewing a revision

```text
III CSE A · Batch 07                      [Previous] [Batch 07] [Next]
Campus parking availability                       Awaiting review
Submitted by Ravi · 16 Dec, 10:30                 [Compare versions]
──────────────────────────────────────────────────────────────────────
Objectives · Changed                             │ 1 section changed
1. Show available spaces by parking area.        │ Go to Objectives
2. Reduce search time                            │
   Added   by 20% in a campus trial.             │ Similar project ideas
                                                 │ View matches
                                                 │ Version history
──────────────────────────────────────────────────────────────────────
Overall feedback (optional)
[                                                                    ]
──────────────────────────────────────────────────────────────────────
[Edit proposal]                         [Return for revision] [Approve]
```

Show the first submission as a clean document. For a revision, highlight additions and removals inline and provide links to changed sections. Compare with the approved version by default. For a resubmission, compare with the last returned text when there is no approved version, and offer either comparison when both exist. Label both versions explicitly. A side-by-side comparison can use the sidebar space.

The Mentor can edit before approving. Show the exact final text before the decision and distinguish Mentor edits in history. Approval applies the whole document together. A return brings the submitted text and any overall feedback back to the Batch.

### On a phone

```text
III CSE A · Batch 07
Campus parking availability
Awaiting review
[Outline · 1 section changed ▾]

Objectives · Changed
1. Show available spaces by area.
2. Reduce search time
   Added   by 20% in a campus trial.

[Compare versions]   [Edit proposal]
[Similar project ideas ▾]
Overall feedback (optional)
[                                  ]
────────────────────────────────────
[Return for revision]     [Approve]
```

Use a single column. Put the expandable summary below the title and any returned feedback above the editor. Stack approved and proposed text within each changed section on narrow screens. Keep secondary controls in the document when space is tight. Ensure the keyboard and sticky actions leave the focused field visible.

## Who can do what

| Stage | Batch members | Current Batch Leader | Mentor |
| --- | --- | --- | --- |
| Draft | Write together, preview, inspect contributions and recover earlier work | Send to Mentor once required fields are complete and saved | Can define the problem directly under existing rules |
| Awaiting review | Read the submitted version | Withdraw and edit until a decision is recorded | Read, compare, edit before approval, approve or return the whole proposal |
| Returned | See feedback first and revise the shared draft | Resubmit the revised document | Review the next submission against the previous one |
| Approved | Read the brief or start a shared revision from it | Submit the revision | Read the brief or edit the approved definition directly |

The Leader also has every member action. Withdrawal ends the review, records who withdrew it and restores the submitted text as the editable draft. Leadership changes transfer submission and withdrawal authority immediately. If the Batch has no Leader, keep editing available and direct the Mentor to **Overview → Make leader**.

The approved text stays official during drafting, review, withdrawal and revision. Keep the approved view free of empty sections, writing hints and form fields. Respect current read-only access for closed projects and historical semesters. Keep Admin and Mentor access within existing project and semester checks.

## Integration decisions

- **Permissions.** Document the two Leader-only actions as a narrow exception to [BR-75](academic_project_management_business_rules.md#11-batch-leader-rules) and [SRS §12](academic_project_management_srs.md#12-batch-leader). Update the [permission matrix](academic_project_management_role_permission_matrix.md) and enforce the current membership, Leader and review rules on the server, including requests from older open pages.
- **History and autosave.** Save partial drafts after a pause and show Saving, Draft saved or Retry. Group related edits into useful history entries with author, time and changed sections. Let members preview and restore a version as a new draft revision. Preserve the original submissions, decisions and approved versions.
- **Concurrent work.** Save independent section edits together. If two people edit the same section, preserve both texts and let the writer reconcile them. Check the draft version before submission and the submission version before withdrawal or decision. If a Mentor changes the official definition during drafting, show the difference before submission.
- **Project profile.** I suggest keeping the optional profile in a collapsed panel with its own Save Profile action. Explain that profile edits take effect immediately. Open the panel automatically on validation errors.
- **Similar ideas.** Use the [planned similarity feature](project-idea-similarity-plan.md) when available. Any member can check privately. Show students only aggregate counts and percentages. Give Mentors permission-filtered matches. Use the submitted document for review and exclude shared drafts from other Batches’ results. Keep sending and deciding available during slow or failed checks.
- **Notifications.** Show one review item per submitted document on the Mentor dashboard and in startup updates. Link directly to the Problem tab. Clear it after withdrawal or decision. Notify the Batch once per decision and keep the overall feedback with the reviewed version.

## Delivery and verification

1. **Validate the layouts.** Walk through a first draft, a returned revision, a Mentor comparison and the approved reading view on laptop and phone. Check long titles, keyboard navigation, visible focus, zoom and touch targets. Verify users can reach the next relevant action with the outline closed.
2. **Prepare the workflow and existing records.** Reuse the Django projects service and policy layer. Plan storage for the shared draft, contributions, submitted snapshots and decisions. Count saved drafts as project work when checking whether a Batch can be removed. Preserve existing approved values and field history. For pending records, preview the document the existing bulk action would produce. Surface competing values for any repeated field for explicit resolution before approval.
3. **Connect the editor and review.** Reuse the current project route, Batch switcher, validation and notifications. Replace individual field decisions with one document decision throughout. Test Leader reassignment, direct requests by other members, duplicate clicks, concurrent saves, withdrawal racing approval, restoring a version and a failed save followed by retry.
4. **Verify the complete journey.** Two members contribute from separate devices. The Leader submits, withdraws and resubmits. The Mentor returns one comment. The Batch revises, the Leader resubmits and the Mentor edits and approves. Verify one pending item per submission, accurate attribution, a recoverable history and the same approved text on the Problem tab, Overview and reports.

## How to judge the improvement

Use the same sample project in the current and proposed layouts. Compare how long it takes a student to find and correct a missing objective and a Mentor to identify a single changed sentence in a long brief. Record scrolling, page changes and any retyping. Aim for one jump to the missing section, one decision for the submission and zero retyping after a validation error.
