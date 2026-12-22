# Reviewer and Mentor evaluation screen

**16 December 2026 · Design agreed · Implementation pending**

Help faculty enter, check and submit one Batch’s marks on a laptop without losing their place. Use the same compact marksheet for Reviewers and Mentors. Faculty can work by student, by criterion or on the group first. Keep the existing worklist, dashboards and Head’s progress screen outside this change.

## Agreed layout

The example shows two rows from a Reviewer’s draft with the evidence panel closed. The preview shortens labels for space. Use the configured criterion names and maximum marks on screen.

```text
Review 2 · CSE A · Reviewer · In progress            Prev   [Batch 4]   Next
Project title   Open project                 Due 18 Dec   [Remarks & progress]

Individual evaluation · 40%
Student         AB    Knowledge   Analysis   Contribution   Presentation   Status
                         /5         /10          /10             /5
Anu   22CS001   □        4           8            8               5        Waiting for group marks
Ravi  22CS002   □        5           7            8              [ ]       1 mark left

Group evaluation · 60%      Applies once to the whole Batch
Performance       Monitoring & evaluation       Documentation      Presentation
  [4] /5                  [8] /10                  [ ] /10            [5] /5

Overall remarks (optional)

Draft saved · 2 marks left                                    [Go to next blank]
```

- **Keep the Batch identifiable.** Group the review, Section, Batch, role, deadline and evaluation state into a compact header. Keep project access and the existing Batch controls. Show the correction deadline when reopened.
- **Make comparisons easy.** Aim to show all six students together on a laptop with the panel closed. Give each one a small photo or the existing placeholder, name, roll number, absent (AB) control, aligned inputs and a rightmost status or score. Keep photo zoom and authorised photo actions available. A short scroll to group marks is acceptable.
- **Keep context while typing.** Highlight the active row and criterion heading and give the focused box a distinct outline. Keep labels and maxima readable. Use the existing role colours sparingly and spell out errors and states. Avoid squeezing long names or clipping marks.
- **Keep completion visible.** Use a slim bar for save status, unfinished marks and the next action. Retain optional remarks and the existing submission confirmation on this screen.

## Moving around the marksheet

| Action | Result |
| --- | --- |
| Enter in a mark field | Move across to the next editable mark. Never submit. |
| ↑ or ↓ in an individual mark | Stay on the same criterion and move to the previous or next eligible student. Skip AB rows. |
| Tab or Shift+Tab | Follow normal keyboard order, including attendance, remarks and other controls. |
| Go to next blank | Focus the next required empty field and bring its student and criterion into view. Skip disabled fields. |

Keep both sections directly accessible. Shortcuts apply only inside mark fields. Show a short keyboard hint near the grid. Keep the focus indicator clear of the completion bar.

## Checking marks and submitting

Show the first applicable state in the student’s row. Update it after typing, clearing a mark, toggling AB and reopening a draft.

| Condition | Example shown |
| --- | --- |
| A required value is invalid | **Check mark** with the allowed range next to the field |
| Individual marks are incomplete | **1 mark left** |
| Individual marks are complete or waived, but group marks are incomplete | **Waiting for group marks** |
| Every applicable mark is valid | **Reviewer 5/6** or the configured Mentor score |

For example, Anu earns 25/30 individually. The Reviewer sees **Waiting for group marks** beside her name. When the group earns 25/30, the row shows **Reviewer 5/6** under the standard Review 2 rubric.

Count each shared group field once. A zero is a mark. AB removes the individual requirement and retains the group contribution. Preserve existing weights, scaling, rounding, configurable rubrics and Reviewer-only reviews.

Keep **Saving**, **Draft saved** and **Not saved** separate from completeness. A failed save stays visible even when every field is filled. Direct faculty to invalid fields before submission. Once all required marks are valid, offer **Submit Evaluation** in the same bar. Retain server validation, confirmation, locking and the existing next-Batch destination. In read-only states, explain the status and keep evidence accessible.

## Remarks and progress

Start closed. Open in one click and let faculty pin or hide the panel. Keep a pinned panel across Batches. Load each Batch’s own permitted content. Put earlier submitted remarks first, followed by milestones, technology readiness level (TRL), recent progress and blockers. Keep files available through the current viewer. Missing documents remain advisory.

| Reviewer | Mentor |
| --- | --- |
| Show earlier Reviewer remarks, permitted project-hour attendance and the existing milestone or TRL challenge action when eligible. Keep Mentor marks and evaluation remarks private. | Show earlier Reviewer and Mentor remarks, the existing project update link and the informational **AB at review** label. The Mentor decides AB independently. Show current Reviewer scores and remarks only after submission and when authorised. |

On phones and at high zoom, keep labelled student cards and use an expandable evidence section. Preserve touch access, logical focus order and a clear view of the active input above the keyboard.

## Delivery and acceptance

1. **Layout.** Adapt the [shared form](../backend/templates/evaluations/form.html) and [existing styles](../backend/static/css/app.css). Check both roles with long names and labels, missing photos, the panel open and closed, and two to six students.
2. **Entry and verification.** Add scoped keyboard handling, row states and the completion bar. Keep [scoring and submission](../backend/apps/evaluations/services.py) and [access rules](../backend/apps/evaluations/policies.py) intact. Opening the form must leave an untouched evaluation unstarted.
3. **Compare the same tasks before and after.** Record time, scrolling, mouse use and corrections for both roles. On a laptop, enter all 28 standard marks for six present students by keyboard, change direction mid-entry, find a skipped mark in one action and submit from the same sheet. Repeat with one AB student and expect 24 required marks.
4. **Check edge cases.** Run the [evaluation tests](../backend/apps/evaluations/tests/) and exercise desktop and mobile workflows. Cover zero, invalid marks, group-only rubrics, toggling AB, failed saves, reopened work, locked submissions, assessed file versions, role privacy and switching Batches with the panel pinned.

**Proposed defaults to verify.** Use 1366 × 768 as the first laptop check and 390 × 844 as the first phone check. At the end of a row, Enter advances to the next editable mark in reading order. At the final mark, keep focus there. Remember the pin for the current user and role in the current browser tab. Store only the preference.
