# Project reports

**21 December 2026 · Report catalogue agreed · Implemented**

Mentors need a short list of projects to follow up on and a table they can take to a meeting. Give both uses equal priority. Start with Mentors, then reuse the same figures for Reviewers, the Head of Projects, Admin and Heads of Department (HoDs).

The plan covers ten reports, their filters and exports. Existing dashboards, reminders, academic workflows, scoring and unrelated reports stay as they are.

## Agreed catalogue

| Report | Mentor | Reviewer | Head | Admin | HoD |
|---|:---:|:---:|:---:|:---:|:---:|
| 1. Project Profile | ✓ | ✓ | ✓ | ✓ | ✓ |
| 2. Technology Readiness | ✓ | ✓ | ✓ | ✓ | ✓ |
| 3. Achievements | ✓ | ✓ | ✓ | ✓ | ✓ |
| 4. Branch-wise Performance | — | — | ✓ | ✓ | ✓ |
| 5. Year-wise Performance | — | — | ✓ | ✓ | ✓ |
| 6. Section-wise Performance | — | — | ✓ | ✓ | ✓ |
| 7. Mentor-wise Performance | — | — | ✓ | ✓ | ✓ |
| 8. Domain-wise Analysis | — | — | ✓ | ✓ | ✓ |
| 9. Technology-wise Analysis | — | — | ✓ | ✓ | ✓ |
| 10. Project Type Analysis | — | — | ✓ | ✓ | ✓ |
| **Total** | **3** | **3** | **10** | **10** | **10** |

### Who can see which projects

| Role | Permitted projects |
|---|---|
| Mentor | Open on **My Batches**. Allow **My Sections** to include other Mentors’ projects in the Sections they mentor. In closed semesters show only their own assigned Batches. |
| Reviewer | Projects assigned to that Reviewer in the permitted semester. A project assigned in multiple reviews appears once. |
| Head of Projects and Admin | All institution projects in the selected semester, including permitted archives. |
| HoD | Assigned and selected branches only, in active or completed semesters of the active academic year. Apply the existing HoD rules to shared Prime projects and student data. |

All five roles can view their reports on screen, download Excel and use Print / Save as PDF. **All five can see and export Batch Rank in Project Profile**, including Reviewers and HoDs, for the projects in their scope.

This is a permission change for the new reports. Keep access to general exports, the standalone Rankings page, ranking formulas, individual marks and other report types unchanged. A user switching between Mentor and Reviewer sees only the selected role's project set. Students receive no new access.

## Three common reports

**1. Project Profile** gives one compact row per project. Year means year of study. Put the academic year and semester in the heading. The example below uses illustrative data. Milestones and Status are recommended additions to the requested columns.

| Year | Branch | Section | Mentor Name | Batch No. | Project Title | Milestones | Achievements | TRL | Batch Rank | Status |
|---|---|---|---|---:|---|---:|---:|---:|---:|---|
| IV | CSE | II | Dr. Rao | 4 | Smart Irrigation | 6/8 | 3 | 5 | 12 | Active |

Achievements is the total of the four verified counts below. Batch Rank is the overall semester position. A project ranked 12th stays 12th when the Mentor filters to a Section with five projects.

**2. Technology Readiness** lists projects grouped by their current technology readiness level (TRL 1–9). Identify each by Year, Branch, Section, Mentor, Batch No. and Project Title. Show the number of projects in each group. Leave out review targets, historical comparisons, document checks and final submission readiness.

**3. Achievements** uses the same project identifiers and four count columns for Papers, Patents, Competitions and Other. Include projects with zero achievements. Count each verified achievement linked to the project once, even when several students share it. Omit individual achievement titles, student names, personal achievements and unverified entries.

## Four performance reports

Use one row per Branch, Year of Study, Section or Mentor respectively. Distinguish Sections with the same name by Year and Branch. Group Mentors by their identity so people with the same name remain separate.

The twelve measures are agreed. The calculation details below are proposed defaults, based on existing APMS records.

| Measure | Calculation within the filtered group |
|---|---|
| Total projects | Count distinct projects. |
| Completed projects | Count projects with status Completed. |
| Completion percentage | Completed projects divided by total projects. |
| Incomplete projects | Count only those marked Incomplete. Active and Final Submission remain separate from Incomplete. |
| Milestone completion | Divide approved active milestones by all applicable active milestones across the projects. Include milestones whose progress rows have yet to be created. |
| Average TRL | Average the stored current levels, once per project. |
| Average released marks | For each permitted student, divide the sum of scaled marks by the sum of their applicable maximums across released reviews. Average the resulting student percentages. |
| Papers | Count distinct verified project papers. |
| Patents | Count distinct verified project patents. |
| Competition achievements | Count distinct verified project competition records. |
| Other achievements | Count distinct verified project records classified as Other. |
| Projects with achievements | Divide projects with at least one verified achievement by total projects and show a percentage. |

Show a dash when a percentage or average has no denominator. Keep genuine zeroes. Only submitted evaluations released for that review and Section contribute marks. Follow the recorded review roster after student transfers and apply the selected branch scope to student marks.

## Three analysis reports

Group by Domain, Technology or Project Type. Show the group name and **Projects, Share, Completed, Average TRL and Achievements**. Share is the distinct projects in that group divided by all distinct projects matching the filters. Completed and Achievements are counts.

For example, if 60 of 100 projects use Python and 50 use React, including 10 that use both, the shares are 60% and 50%. Explain the overlap beside the figures and in exports. Count a technology once per project. As a default, trim spaces, ignore differences in case and show missing values under **Not set**.

## Shared filters and totals

- Support Academic Year, Semester, Year of Study, Branch, Section, Mentor Name, Batch Number, Project Title search, Project Type, Domain, TRL, Project Status and Achievements (all, with or without). Collapse advanced filters by default.
- Apply permissions first, then filters, then grouping. Keep the same selection when changing reports. Include the report name, period, scope and applied filters in both export formats. Export every matching row across pages.
- **Prime Sections** count a project once in each participating branch and once overall. A CSE/ECE project contributes one to CSE, one to ECE and one to the overall total. Show only permitted branch labels. Recalculate membership after transfers.
- Recompute totals from distinct underlying records. Adding overlapping rows or averaging group percentages can distort the result.

## Proposed delivery sequence

1. **Mentor first.** Add access to the three common reports with shared filters, the two Mentor scopes and matching Excel and print output. Keep the existing Project Titles report available. Its wider audience makes it unsuitable for exposing Batch Rank.
2. **Complete common access.** Add Reviewer, Head, Admin and HoD scopes. Check access on each request, including filter choices, direct links, print and Excel. Recheck after role changes, reassignment and branch handovers. Preserve HoD export auditing.
3. **Add the seven analytical reports.** Reuse the permitted project set and calculations. Verify all four performance groupings and all three analysis groupings against the same sample projects.

### Implementation notes

- Use the existing [project access rules](../backend/apps/projects/finder.py), [semester visibility](../backend/apps/years/access.py) and [HoD branch scope](../backend/apps/batches/hod_scope.py). Apply the selected role explicitly. Keep the [general export permission](../backend/apps/reports/apps.py) restricted to the Head and Admin.
- Use the [ranking service](../backend/apps/rankings/services.py) once for the semester's overall Batch ranking, including its tie and snapshot rules. Match by Batch ID. Return only permitted rows. Keep unranked projects visible with a reason such as **Awaiting release** or **Unranked**. Leave [standalone ranking permissions](../backend/apps/rankings/policies.py) intact.
- Reuse the [HoD results calculations](../backend/apps/dashboard/hod_results.py) for released marks and milestone denominators. The HoD dashboard also counts personal achievements. These reports deliberately count only verified project records, so the two achievement totals may differ.
- Use the stored current TRL consistently across the reports. APMS starts projects at TRL 1. If the level has never been updated, identify it as the default in the readiness report. Preserve the original value.
- Reuse [Excel and print output](../backend/apps/reports/excel.py) and bulk queries. Update [business rules](academic_project_management_business_rules.md) BR-248, BR-305–306 and BR-323, the [permission matrix](academic_project_management_role_permission_matrix.md) and [requirements](academic_project_management_srs.md) alongside the scoped permission changes.

## Release checks

| Check | Expected result |
|---|---|
| Access | A Mentor and Reviewer each see three reports. The other three roles each see ten. Direct URLs and exports reject unauthorised scope. Switching roles or losing an assignment removes the old access. |
| Profile and rank | A filtered, tied or frozen rank agrees with Rankings. An unreleased or ineligible project stays visible without a fabricated rank. A HoD can export that field only for permitted projects and gains no access to the standalone ranking list. |
| Count reconciliation | A paper shared by three students counts once. A project with no verified records has four zeroes. Profile totals match Achievements. TRL group counts reconcile with the filtered project count. |
| Overlapping groups | A shared Prime project and a project using multiple technologies each contribute once to the overall total. A single-branch HoD gets no other branch's student marks or identifiers. |
| Academic cases | Exercise partial release, a student transfer, a Mentor handover, missing milestone rows, zero eligible marks, an empty semester and a closed semester. |
| Output and performance | Compare screen, Excel and print on the same filters across multiple pages. Check long titles, mobile and desktop layouts, wide print tables, safe spreadsheet text and query counts for small and large cohorts. |
