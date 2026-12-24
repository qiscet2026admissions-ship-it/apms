# The Section page: one Batches view

**22 December 2026 · Approved and built**

## Why

A Section had four tabs. Mentors, Batches and Students showed the same people three ways, and every tab also built the others' hidden content. The user asked for a compact list-and-detail layout, then for the tabs to be merged into the Batches tab.

## Approaches

| Approach | Trade-off | Outcome |
| --- | --- | --- |
| **One Batches view, Requests kept apart** | No on-screen list of every student; search and Export cover it. | **Chosen** |
| All four tabs in one list | Request history would sit in a side panel. | Rejected |
| Four tabs, each loading alone | Keeps the repetition. | Rejected |

## Design

- **List:** student search, Unassigned with its count, then a tile per Batch under its Mentor's name, the viewer's own first. A tile shows the number on the status colour, the title and the status in words. A Mentor's heading carries Confirmed, Pending or Reopen requested, and Remind. Students who are not eligible and have no Batch get their own tile.
- **Panel:** the open Batch, its status band, students and actions. Admin moves a student from their row.
- **Band button:** Review for the Batch's Mentor when a submission waits. Remind for the Mentor when the students' work is overdue, due soon or returned, and for the Head when the Mentor's review is waiting. Remind opens the existing preview page.
- **Address:** `?batch=` names the open Batch and `?student=` a search. The former `view=mentors` and `view=students` open this page.
- Every panel is on the page. `batch-panes.js` switches and searches; without it the links and the search load the page.
- Phones show the list first, then the Batch full width. Printing includes every Batch.
- **Requests:** Current and Past are separate lists (`?show=past`), each with one value to a cell, only the columns its rows use, and twenty requests a page. Current puts the viewer's own decisions first. On phones each request is a block of labelled fields. The Change requests page uses the same grids with Year, Branch and Section.

## Non-goals

Permissions, approval rules and the database. Making Batches by size, moving several students together and keyboard shortcuts were offered and left out.
