# HoD landing-page results charts: design

Date: 19 Dec 2026. Agreed with the user in conversation, approved with "implement".

## Intent

Heads of Department report their Sections' semester results to higher authorities. The HoD landing page (Sections view) gains six cards between the view tabs and the Section tiles. Every figure is visible without a click, and every Section is part of every figure.

## Decided by the user

- **Place:** on the landing page, not a separate page. There are no pickers, filters or expanders.
- **Cards:** two rows of three on desktop, one per row on a phone.
  - Projects completed
  - Milestones completed. Completion only; whether it was on time is not shown.
  - Average marks
  - Target TRL reached
  - Achievements
  - Project types: one department pie
- **Banded cards:** five cards are banded, with fixed band limits in code that are the same every semester. Top to bottom, each one has:
  - the title, with the department figure on the right;
  - a full pie counting Sections per band, with the count printed on each slice;
  - a legend with band names only;
  - every Section's own figure, in its slice's colour.
- **Bands:**
  - Projects completed: all completed / not all.
  - Milestones completed: 90% or more / 75–89% / below 75%.
  - Average marks: 70 or more / 60–69 / below 60.
  - Target TRL reached: all projects / half or more / under half.
  - Achievements: 5 or more / 1–4 / none.
- **Left out:**
  - a heading (the top bar shows the semester);
  - unit labels;
  - counts in the legend;
  - a line naming weak Sections;
  - divider lines.
- **Semester:** the figures follow the semester chosen on the HoD page. A running semester shows figures so far, and they update as data grows.

## Approaches

- **Chosen: server-rendered SVG and CSS.**
  - Python computes the figures and the slice geometry, and the template draws inline SVG.
  - It needs no JavaScript and no new dependency, and prints as it looks.
  - It follows the light and dark themes through CSS tokens.
- **Rejected: a JavaScript chart library such as Chart.js.** It is a new dependency, it draws on the client, and it would need approval.
- **Rejected: CSS conic-gradient pies.** They give no slice labels or hover titles, and they are weaker for screen readers.

## Measures (my calls, within the agreed plan)

- **Scope:** the same as the Section tiles.
  - Sections: every Section of the chosen semester and branches, plus Prime Sections that have a permitted Batch.
  - Batch-level measures count only the permitted Batches.
  - Student-level measures count only the permitted students, using the existing branch intersection rule.
- **Projects completed:** projects with status Completed ÷ the Section's projects. The second band is named "Some not completed", because in a running semester the open projects are not "Incomplete".
- **Milestones completed:** approved `MilestoneProgress` rows of active definitions ÷ (projects × active definitions). Progress rows are created lazily, so the row count can't be the denominator.
- **Average marks:**
  - Only released marks count, the same rule as the HoD project page. A review counts for a Section once a `ResultRelease` exists for that pair, and only submitted evaluations are read.
  - Per student: the sum of scaled scores ÷ the sum of the scale maximums, over the released reviews, × 100.
  - Per Section: the mean of its students. Department: the mean of all counted students.
  - Scoring reuses `student_scores`, with the bulk loading that rankings use, so there are no per-evaluation queries.
- **Target TRL reached:**
  - The target is the expected TRL of the highest-numbered review that has one set and whose evaluation has opened.
  - A project reaches it when its current TRL is at or above the target.
- **Achievements:** verified achievements only. Department figure: distinct achievements. An achievement counts for a Section in either of two ways:
  - through one of the Section's projects (project achievements);
  - through one of its students, when dated within the semester, from activation to completion or today (personal achievements).
- **Project types:** `Project.project_type`. A blank type shows as "Type not set", in grey.
- **Rounding and gaps:**
  - Figures are rounded half-up to whole numbers, and bands use the rounded value.
  - A Section with nothing to count shows a grey dash, and the pie adds a grey "None yet" slice for such Sections.
  - A card with nothing to count at all shows "None yet".
- **Section figures:** one row per Year and branch, like the Section tiles. The chips wrap, and each carries its Section numeral. Fixed I–IV columns from the mockup can't hold live, where one Year and branch has up to 11 Sections.
- **Colours:**
  - Bands: blue #066fd1, amber #e8a317 and red #d63939. Project types: #066fd1, #f47230, #00b894, #f2a600 and #ee7fac. All are validated, light and dark.
  - Slice gaps use the surface token.
  - Chip and slice text is white on blue and red, and dark on amber and the type colours.

## Not in scope

- No permission, schema or dependency change.
- No change to the Excel export.
- No drill-down from a chart, and no change to the Mentors view.

## Testing

- **Tests:**
  - each measure, including that unreleased marks never count and that the Prime branch filter applies;
  - pie geometry;
  - empty states;
  - landing-page rendering;
  - a bounded query count.
- **Visual checks:** desktop and phone screenshots of the landing page on a copy of the demo database.
