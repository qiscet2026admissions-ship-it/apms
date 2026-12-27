# Reports for the Principal and the Chairman

Agreed on 27 December 2026. Rule: BR-347.

**Asked for:** "make reports as data grids in saas style. clean categories like finished and prototype". That means: take the categories away. A first version with Finished products, Prototypes, Ideas, Achievements and seven comparisons in a list on the left misread it and was replaced the same day.

**Decided by the user:** projects are shown without categories, and the comparisons go too. Asked whether idea, prototype and finished product should also go from the other pages of both roles, the answer was "yes".

**The page**

- One grid of every project, the full width of the page: Project, Branch, Year, Section, Batch, Mentor, TRL, TRL updated, Milestones, Achievements, Batch Rank, Status.
- A click on a heading sorts, a second one turns the order round. What is not known comes last both ways. It opens with the highest TRL first.
- Headings and titles stay in sight while the grid scrolls in its box. 50 rows to a page.
- Search by title or Mentor. Filters: semester when there is more than one, branch, Year, field.
- A project opened from the grid has Previous and Next of the grid and leads back to it.
- No Excel and no print, as decided on 25 December.

**How it is built**

- `apps/reports/leader_reports.py` lays out the rows of `build_profile`. `report_view` hands over to it when the current role is one of `roles.LEADERS`.
- The Principal's ten old addresses open the grid. The Chairman has `/reports/project/` alone, through `ChairmanPagesMiddleware.OPEN`, and the rule `report.project_common`, not `hod.view`.

**My call:** "TRL updated" replaces the note "Default" under a TRL nobody has changed.
