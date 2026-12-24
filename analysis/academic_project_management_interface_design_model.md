# Academic Project Management System
## Interface Design Model

---

# 1. Purpose

The Interface Design Model defines how users interact with the Academic Project Management System.

It covers:

- navigation structure
- role-specific dashboards
- screen hierarchy
- forms
- tables
- filters
- actions
- validation messages
- status indicators
- responsive behaviour
- access-based visibility

The interface must remain simple enough for routine college use while still supporting the full academic project workflow.

---

# 2. Interface Design Principles

The system should follow these principles:

1. Show only actions allowed for the logged-in role.
2. Keep the current academic context visible.
3. Avoid exposing internal database terminology.
4. Prefer simple tables, cards, tabs and forms.
5. Clearly distinguish editable, read-only and locked information.
6. Show blocking conditions before the user attempts a major action.
7. Use consistent status labels across all screens.
8. Keep navigation shallow.
9. Support desktop, tablet and mobile browsers.
10. Make important academic actions require explicit confirmation.

---

# 3. Global Interface Layout

From 992 px wide, the menu is a strip at the left of every page. Each button is an area. An area with one page opens that page; an area with more opens a panel with its pages beside the button.

```text
┌──────────┬──────────────────────────────────────────────────┐
│   Seal   │ 2026–27 | Semester I      Search   Notifications │
│   APMS   ├──────────────────────────────────────────────────┤
│          │                                                  │
│   Home   │                                                  │
│  Batches │                                                  │
│  Reviews ├──────────┬──────────┬──────────┐                 │
│ [People] │ Students │ Faculty  │ Heads of │  Main Content   │
│   Setup  │          │          │ Dept     │                 │
│  Reports ├──────────┼──────────┼──────────┤                 │
│  Notices │ All      │ Student  │ Import   │                 │
│  System  │ Users    │ Photos   │ Users    │                 │
│          ├──────────┴──────────┴──────────┘                 │
│   Help   │                                                  │
└──────────┴──────────────────────────────────────────────────┘
```

- The strip is a deep shade of the role's colour, with gold details on the icons.
- Where the reader is shows as an enamel pin: the area's icon in white, gold and the role's colour, with its name in bold. While a panel is open, the pin sits on that area, and the current page has its own pin in its panel.
- One panel is open at a time. The same button, Esc, a click on the page or moving on with Tab closes it.
- The menu shows no counts.
- The Mentor's review screen hides the menu to give the document the screen; its Menu button brings it back.

---

# 4. Mobile Layout

Below 992 px, the menu is a bar at the bottom of the screen with up to five buttons. With more than five areas, the bar shows the first four and More, which lists the others.

```text
┌───────────────────────────────┐
│          Seal  APMS           │
├───────────────────────────────┤
│ 2026–27 | Sem I       🔔  👤  │
├───────────────────────────────┤
│                               │
│ Main Content                  │
│                               │
├───────────────────────────────┤
│ Home Batches Reviews People … │
└───────────────────────────────┘
```

An area's pages rise from the bar as a sheet over the dimmed page. A tap on the page closes it.

A page's own bar at the bottom, such as Save or Send, stands on the menu bar.

Tables should either:

- scroll horizontally, or
- convert into stacked cards for small screens.

---

# 5. Global Context Selector

The primary context selector should follow:

**Academic Year → Semester → Year → Branch → Section → Batch**

Example:

```text
Academic Year: 2026–27
Semester:      Semester I
Year:          IV Year
Branch:        CSE
Section:       II
Batch:         4
```

Not every user needs every selector.

### Admin / Head

May use the complete hierarchy.

### Mentor

Normally sees only assigned Years/Branches/Sections.

### Reviewer

Normally sees only assigned Batches/Reviews.

### Student

Normally sees only their own current Batch context.

---

# 6. Login Screen

### Fields

```text
Login ID
Password
```

### Actions

- Login

No public self-registration.

Forgotten passwords are handled through Admin.

### First Login

If `must_change_password = true`:

```text
Current Password
New Password
Confirm Password
```

User cannot continue to the system until password is changed.

---

# 7. Common Header

Every authenticated page should include:

```text
College / System Name
Current Academic Context
Notification Icon
Announcement Indicator
User Name
Role
Profile Menu
Logout
```

If a faculty member has both Mentor and Reviewer roles, both roles may be indicated.

Example:

```text
Dr. A. Kumar
Mentor | Reviewer
```

---

# 8. Common Status Badges

Recommended status presentation:

```text
Active
Pending
Approved
Overdue
Draft
Published
Locked
Completed
Returned
Submitted
Resubmitted
Unresolved
Resolved
Released
Late
Cancelled
```

Status badges should use consistent visual styling throughout the system.

Text labels must always accompany colour so status is not communicated by colour alone.

---

# 9. Admin Dashboard

One long page that scrolls. It leads with work that is stuck, then shows the rest by how often it is used. Each item takes little space.

A number opens a list that holds the same number. The same count is not shown twice. A block without data is left out. On a phone the blocks keep their order, one under the other.

### Heading

```text
Active Students
Active Faculty
Sections
Batches
Project Titles
People Signed In within 7 Days
Last Backup
```

### Waiting for Admin or the Head

One row per problem, only while it exists, with the button that clears it. Red stops someone's work. Amber waits without stopping it.

```text
No Head of Projects, No Active Semester, Missing Semester Set-up
Sections with Incomplete Set-up
Students without a Batch
Sections to Prepare for a Review, and What They Lack
Batches without All Their Marks after the Deadline
Results Ready to Release
Unresolved Milestone or TRL Issues without a Date or Past It
Student Records a Mentor Asked Admin to Check
Batch Change Requests
Requests to Reopen Batches
Achievements to Verify
Branches without an HoD
Years without a Coordinator
New Feedback Reports
No Backup for 7 Days
```

### Stuck, and Nobody Reported It

APMS finds these itself.

```text
People Who Could Not Sign In
Faculty Who Have Never Signed In
Batches That Cannot Send a Project Title
Batches Waiting for Their Mentor's Decision
Project Titles Waiting for a Mentor
Batches That Sent Nothing by the Deadline
Sections Whose Mentors Have Not Finalised Their Batches
Students in No Batch of a Finalised Section
Page Errors in the Last 3 Days
Automatic Jobs Stopped
Little Disk Space Left
```

### The Other Blocks, in This Order

```text
People: Find a Person, Add Student, Add Faculty, Import, Who Has Signed In
Recent Changes: the Last 8 Changes to People's Records
HoDs and Coordinators: Name, Phone, Last Sign-in, and a Link to Fill an Empty Post
Missing from Records: Phone, Email, Photo, Year or Section
Sections: One Tile per Section; Titles, Milestone and Sign-ins per Branch
Mentors: What Waits for Each and since When, Remind, Replace
Projects and Achievements, by Type
Milestones: Approved, Waiting and Late, by Year
Reviews: Sections Scheduled, Sessions, Marks, Results
Coming Up: the Next Six Dates
Project Hours: the Last 7 Days and the Last 6 Weeks
```

### Main Navigation

See section 54.

---

# 10. Head of Projects Dashboard

This is the main academic-control dashboard.

### Context Header

```text
Academic Year: 2026–27
Active Semester: Semester I
```

### Summary Cards

```text
Sections
Batches
Students
Mentors
Reviewers
Completed Projects
Pending Evaluations
Unresolved Issues
```

### Progress Area

Two independent progress indicators:

```text
Milestone Progress
TRL Progress
```

### Attention Required

Show items such as:

```text
3 Sections awaiting Batch finalisation
5 Reviewer assignments missing
4 Evaluations pending
2 Milestone/TRL issues unresolved
1 Section ready for result release
```

### Quick Actions

```text
Configure Semester
Assign Mentors
Configure Reviews
Assign Reviewers
Manage Rubrics
Release Results
View Rankings
Publish Announcement
```

---

# 11. Mentor Dashboard

### Summary

```text
Assigned Sections
Own Batches
Pending Milestone Actions
Upcoming Reviews
Pending Evaluations
Returned Final Submissions
Unresolved TRL Issues
```

### Batch Cards

Each Batch card may display:

```text
Batch 4
Problem Title
5 Students
Batch Leader
Current Milestone
Milestone Progress
Current TRL
TRL Progress
Next Review
Status
```

### Main Actions

```text
Open Batch
Update Milestone
Update TRL
Add Progress Log
Evaluate Review
Review Final Submission
```

Mentors assigned to the same Section may view other Batches in read-only mode where permitted.

---

# 12. Reviewer Dashboard

### Summary

```text
Assigned Reviews
Assigned Batches
Upcoming Sessions
Pending Evaluations
Submitted Evaluations
Unresolved Milestone/TRL Issues
```

### Assignment Table

| Review | Section | Batch | Mentor | Date | Venue | Status |
|---|---|---|---|---|---|---|

### Main Actions

```text
Open Batch
View Project Files
View Progress Logs
Evaluate
Raise Milestone/TRL Issue
View Existing Issue
```

Mentor marks must not be shown to Reviewer.

---

# 13. Student Dashboard

### Header

```text
Batch 4
IV Year | Semester I | CSE | Section II
Mentor: Dr. A. Kumar
```

### Main Cards

```text
Current Milestone
Milestone Progress
Current TRL
TRL Progress
Next Review
Latest Progress Entry
Final Submission Status
Current Rank
```

### Main Sections

```text
Project
Batch Members
Milestones
Progress
Reviews
Submissions
Results
Rankings
Discussion
```

### Student Restrictions

Student should not see:

- other Batch private records
- unreleased marks
- Mentor/Reviewer dispute proposals
- administrative configuration
- ranking formula

---

# 14. Academic Year Management Screen

### List View

| Academic Year | Status | Semester I | Semester II | Created By | Actions |
|---|---|---|---|---|---|

### Actions

```text
Create Academic Year
Open
Configure
Activate
Archive
Unarchive
```

Only valid actions should be enabled according to current state.

---

# 15. Create Academic Year Screen

### Fields

```text
Academic Year Name
Start Year
End Year
```

### Optional Copy Section

```text
Copy from Previous Academic Year

☐ Milestones
☐ Review Templates
☐ Rubrics
☐ Review Document Checklists
☐ Final Submission Checklist
☐ TRL Configuration
```

### Footer Actions

```text
Save Draft
Run Readiness Check
Activate
```

---

# 16. Semester Configuration Screen

Use a tabbed layout:

```text
[General]
[Milestones]
[Reviews]
[TRL]
[Final Submission]
[Ranking]
```

### General Tab

```text
Semester
Project Number
Status
```

### Milestones Tab

Table:

| Order | Milestone | Deadline | Active | Action |
|---|---|---|---|---|

Actions:

```text
Add Milestone
Move Up
Move Down
Edit
Deactivate
```

### Reviews Tab

| Review | Rubric | Sessions | Reviewers | Deadline | Status |
|---|---|---|---|---|---|

### TRL Tab

Show TRL 1–9 descriptions and optional expected review targets.

### Final Submission Tab

Configure:

```text
Submission Deadline
Checklist Items
```

### Ranking Tab

```text
Review Marks Weight:      __ %
TRL Weight:               __ %
Milestone Progress:       __ %
Total:                    100 %
```

Prevent save if total ≠ 100%.

---

# 17. Mentor Assignment Screen

Filters:

```text
Academic Year
Semester
Year
Branch
Section
```

### Layout

Left side:

```text
Available Active Faculty
```

Right side:

```text
Assigned Mentors
```

Actions:

```text
Assign
Remove
Replace
```

If removing a Mentor with active Batches/duties, display a dependency warning.

---

# 18. Batch Formation Screen

This is a critical interface.

Recommended three-column layout:

```text
┌────────────────────┬─────────────────────┬─────────────────────┐
│ Available Students │ My Batches          │ Other Mentor Batches│
├────────────────────┼─────────────────────┼─────────────────────┤
│ Roll No            │ Batch 1             │ Batch 3             │
│ Student Name       │ Student A           │ Student G           │
│                    │ Student B           │ Student H           │
│                    │                     │ Read Only            │
└────────────────────┴─────────────────────┴─────────────────────┘
```

### Create Batch

Fields:

```text
Batch Number
Select Students
Batch Leader
```

### Validation Display

Example:

```text
Batch must contain 2–6 students.
Student 22CS041 already belongs to Batch 3.
Batch Number 4 already exists in Section II.
```

### Finalisation Panel

```text
Eligible Students: 60
Assigned: 60
Unassigned: 0

Mentor Confirmations:
Dr. A — Confirmed
Dr. B — Pending
```

Button:

```text
Confirm Batch Formation
```

---

# 19. Batch Project Dashboard

This is the central project screen.

### Header

```text
2026–27 | Semester I | IV Year | CSE | Section II | Batch 4
```

### Main Information

```text
Problem Title
Mentor
Reviewer
Batch Leader
Batch Members
Project Status
```

### Progress Cards

```text
Milestone: 4 of 8
████████░░ 50%

TRL: 5 of 9
██████░░░░ 56%
```

### Issue Indicator

If applicable:

```text
Milestone / TRL Status: UNRESOLVED
```

### Tabs

```text
Overview
Problem
Milestones
TRL
Progress
Reviews
Files
Discussion
Results
Final Submission
```

---

# 20. Problem Definition Screen

### Current Approved Information

```text
Problem Title
Problem Description
Objectives
Scope
```

### Student Action

```text
Propose Change
```

### Proposed Change Form

```text
Field to Change
Current Value
Proposed Value
```

### Mentor View

Shows:

```text
Existing Approved Value
Student Proposed Value

[Approve]
[Reject]
```

---

# 21. Milestone Screen

### Progress Header

```text
Milestone Progress: 4 / 8
```

### Milestone Timeline

```text
M1 ✓ Problem Selection
M2 ✓ Literature Survey
M3 ✓ System Design
M4 ● Proof of Concept
M5 ○ Full Implementation
M6 ○ Testing
M7 ○ Documentation
M8 ○ Final Submission
```

Legend:

```text
✓ Approved
● Current
○ Locked/Pending
! Overdue
```

### Mentor Controls

For current milestone:

```text
Student Note
Deadline
Status

[Approve Milestone]
```

For previously approved milestone:

```text
[Revoke Approval]
```

---

# 22. TRL Screen

Display:

```text
Current TRL: 5
```

Visual scale:

```text
1 ─ 2 ─ 3 ─ 4 ─ [5] ─ 6 ─ 7 ─ 8 ─ 9
```

Mentor may select any level 1–9.

Reviewer sees current value and may choose:

```text
Raise Milestone/TRL Issue
```

Student sees current TRL but cannot edit.

---

# 23. Project-Hour Progress Screen

### Progress Log List

Each entry:

```text
Date
Mentor
Work Completed
Pending Work
Issues / Blockers
Next Action
Comments
```

### Mentor Action

```text
Add Progress Entry
Edit Entry
```

### Student/Mentor Comments

```text
Add Comment
Edit Own Comment
Delete Own Comment
```

Reviewer/Head:

```text
View Only
```

---

# 24. Project Discussion Screen

Chat/thread-style presentation.

Each message shows:

```text
Author
Role
Date
Time
Message
```

No edit/delete controls after posting.

After project completion:

```text
Discussion Closed — Read Only
```

---

# 25. Review Management Screen

Head sees a list:

| Review | Status | Sections Ready | Pending Setup | Evaluation Deadline |
|---|---|---|---|---|

Actions:

```text
Configure
Clone Previous Review
Publish
Reopen Evaluation
Release Results
```

---

# 26. Review Configuration Screen

Tabs:

```text
[Rubric]
[Documents]
[Sessions]
[Reviewers]
[Deadline]
[Readiness]
```

### Readiness Tab

Display checklist:

```text
✓ Rubric configured
✓ Required documents configured
✓ Date/time configured
✓ Venue assigned
✗ Reviewer missing for Batch 7
✓ Mentor assignments valid
✓ No schedule conflicts
```

Publication button remains disabled until all mandatory checks pass.

---

# 27. Review Session Scheduler

Recommended calendar/table hybrid.

Table:

| Section | Date | Start | End | Venue | Batches | Reviewer Status |
|---|---|---|---|---|---|---|

When selecting time/venue, system should detect conflicts immediately.

Example warning:

```text
Cannot schedule.

Reviewer Dr. B already has a session from 10:00–12:00.
```

---

# 28. Reviewer Assignment Screen

Filters:

```text
Review
Year
Branch
Section
Mentor
```

Table:

| Batch | Mentor | Reviewer | Conflict | Action |
|---|---|---|---|---|

Actions:

```text
Assign Reviewer
Bulk Assign by Mentor
Copy Previous Review Assignments
Override
```

If selected Reviewer equals Mentor:

```text
Reviewer cannot be the Mentor of the same Batch.
```

---

# 29. Rubric Builder

### Header

```text
Review 1 Rubric
Evaluator: Common / Mentor / Reviewer
```

### Criteria Table

| Order | Criterion | Type | Max Marks | Action |
|---|---|---|---|---|

Criterion Type:

```text
Group
Individual
```

Actions:

```text
Add Criterion
Edit
Reorder
Delete
Preview
```

### Rubric Preview

Head can preview the same appearance evaluators will see.

---

# 30. Review Document Checklist Screen

Table:

| Order | Document | Required |
|---|---|---|

Actions:

```text
Add
Edit
Remove
Reorder
```

---

# 31. Student Review Submission Screen

### Header

```text
Review 2
Submission Checklist
```

### File Table

| Requirement | Status | Current File | Uploaded At | Action |
|---|---|---|---|---|

Actions:

```text
Upload
Replace
Download
```

Missing required item:

```text
⚠ Required file missing
```

But evaluation is not blocked.

---

# 32. Evaluation Screen

This is one of the most important interfaces.

### Header

```text
Review 2
Batch 4
Mentor Evaluation
```

### Group Criteria

| Criterion | Max | Score |
|---|---:|---:|

### Student Tabs / Rows

```text
Student 1
Student 2
Student 3
...
```

For each:

| Individual Criterion | Max | Score |
|---|---:|---:|

Attendance control:

```text
Present
AB
```

If AB selected:

- individual score fields become disabled
- group marks remain applicable

### Footer

```text
Overall Remark

Draft Saved ✓

[Save Draft]
[Submit Evaluation]
```

Before submission:

```text
3 required marks are missing.
```

---

# 33. Submitted Evaluation Screen

After submission:

```text
Status: LOCKED
Submitted At: ...
```

Fields become read-only.

If Head reopens:

```text
Status: REOPENED
```

Editing becomes available again only to the original/current evaluator.

---

# 34. Milestone–TRL Challenge Screen

### Reviewer View

Current Mentor values:

```text
Current Milestone: M4
Current TRL: 5
```

Reviewer proposal:

```text
Proposed Milestone: [dropdown]
Proposed TRL: [1–9]
```

Action:

```text
Raise Issue
```

---

# 35. Unresolved Challenge Screen

### Mentor / Reviewer View

```text
Status: UNRESOLVED

Mentor Proposal:
Milestone M4
TRL 5

Reviewer Proposal:
Milestone M3
TRL 4
```

Actions depend on role:

```text
Accept Other Proposal
Submit Counter-Proposal
```

### Head View

Shows:

```text
Batch
Mentor
Reviewer
Current proposals
Deadline
Days remaining
```

Actions:

```text
Set Deadline
Extend Deadline
Send Reminder
```

Head has no button to directly set the final Milestone or TRL.

### Student View

Only:

```text
Milestone / TRL Review Status: UNRESOLVED
```

No proposal details.

---

# 36. Result Release Screen

Head selects:

```text
Review
Year
Branch
Section
```

### Section Readiness Table

| Section | Mentor Eval | Reviewer Eval | Unresolved Issues | Ready |
|---|---|---|---|---|

Example:

```text
Section I   Complete   Complete   0   READY
Section II  Complete   Pending    0   BLOCKED
Section III Complete   Complete   1   BLOCKED
```

For Ready Section:

```text
[Release Result]
```

Blocked Section shows exact cause.

---

# 37. Student Result Screen

After release:

```text
Review 2 Result
```

Show:

### Mentor Evaluation

| Criterion | Marks |
|---|---:|

### Reviewer Evaluation

| Criterion | Marks |
|---|---:|

### Total / Calculated Review Score

Also:

```text
Download PDF
```

Before release:

```text
Result not yet released.
```

---

# 38. Ranking Screen

Top controls:

```text
Student | Batch

Review 1 | Review 2 | ... | Final

Year
Branch
Section
Search
```

### Student Ranking Table

| Rank | Roll No | Student | Batch | Branch | Section | Score |
|---:|---|---|---:|---|---|---:|

### Batch Ranking Table

| Rank | Batch | Problem | Mentor | TRL | Milestone | Score |
|---:|---:|---|---|---:|---|---:|

### Top 3

Display as summary cards above the full ranking.

### Important

Filtering by Branch/Section must not recompute rank.

The displayed rank remains the overall semester rank.

---

# 39. Final Submission Screen

### Student View

```text
Final Submission Deadline
Submission Status
On Time / Late
```

Checklist:

| Requirement | File | Status | Action |
|---|---|---|---|

Actions:

```text
Upload
Replace
Submit
```

### Mentor View

Shows submitted files.

Actions:

```text
Return for Correction
Approve Final Submission
```

If returned:

```text
Correction Comment
```

After approval:

```text
PROJECT COMPLETED
Final files are locked.
```

---

# 40. Semester Transition Screen

Head sees a completion checklist.

```text
Semester I Completion

✓ All Batches completed
✓ All Review results released
✗ 1 unresolved Milestone/TRL issue
```

Button:

```text
Activate Semester II
```

Disabled until all conditions are satisfied.

When ready:

```text
✓ Semester I complete
✓ Semester I will become read-only

[Activate Semester II]
```

---

# 41. Academic-Year Archive Screen

Checklist:

```text
✓ Semester I completed
✓ Semester II completed
✓ All Projects completed
✓ All Results released
✓ No unresolved Milestone/TRL issues
```

If all pass:

```text
[Archive Academic Year]
```

Confirmation dialog:

```text
Archive Academic Year 2026–27?

Academic project records will become read-only.

Cancel | Archive
```

---

# 42. Notifications Interface

Notification panel:

```text
Review 2 Published
5 min ago

Evaluation Reopened
1 hour ago

Section II Result Released
Yesterday
```

Opening notification marks it read.

Actions:

```text
Open
Clear
```

Header badge:

```text
🔔 5
```

---

# 43. Announcement Interface

### Head View

```text
Create Announcement
```

Fields:

```text
Title
Message
Target Audience
Attachment
```

Target:

```text
All Users
Branch
Section
Mentors
Reviewers
```

### User View

Announcements appear as read-only cards.

---

# 44. Global Search Interface

Search bar:

```text
Search student, Roll No, Batch, Mentor, Reviewer, Problem Title...
```

Results must respect permissions.

Example:

```text
Students
Batches
Projects
Faculty
```

No inaccessible record should appear in results.

---

# 45. Reports Interface

Head/Admin:

```text
Report Type
Academic Year
Semester
Year
Branch
Section
Review
```

Output:

```text
Preview
Export Excel
Export PDF
```

---

# 46. Audit Log Interface

Admin-only.

Filters:

```text
Date
User
Action
Entity Type
```

Table:

| Date/Time | User | Action | Entity | Record |
|---|---|---|---|---|

Example:

```text
04-Oct-2026 10:32
Head of Projects
REOPEN_EVALUATION
Review 2 / Batch 4
```

---

# 47. Validation Message Design

Validation messages should explain:

1. what failed
2. why it failed
3. what the user must do

Bad:

```text
Invalid operation.
```

Good:

```text
Batch cannot be finalised because 3 eligible students are still unassigned.
```

Another example:

```text
Section II results cannot be released because Reviewer evaluation for Batch 6 is pending.
```

---

# 48. Confirmation Dialogs

Use confirmation for high-impact actions:

```text
Activate Academic Year
Finalise Batch Formation
Publish Review
Submit Evaluation
Reopen Evaluation
Release Result
Approve Final Submission
Activate Semester II
Archive Academic Year
Deactivate Faculty
```

Example:

```text
Submit Evaluation?

After submission, marks will be locked unless the Head of Projects reopens the evaluation.

Cancel | Submit
```

---

# 49. Read-Only Design

Read-only records should not simply disable random controls.

Use a clear banner:

```text
Semester I is completed.
This record is read-only.
```

or:

```text
Academic Year 2025–26 is archived.
Editing is disabled.
```

---

# 50. Empty-State Design

Example:

```text
No Batches have been created yet.

Use "Create Batch" to begin Batch formation.
```

Reviewer:

```text
No Reviews are currently assigned to you.
```

Student:

```text
Review results have not yet been released.
```

---

# 51. Error-State Design

For application/server errors:

```text
Unable to complete this action.

Your data has not been changed.
Please try again or contact the system administrator.
```

Do not expose:

- SQL errors
- internal stack traces
- file-system paths
- database IDs unnecessarily

---

# 52. Access-Denied Screen

```text
Access Denied

You do not have permission to access this record.
```

Provide:

```text
Return to Dashboard
```

---

# 53. Dashboard Information Priority

Information should be shown in this order:

1. Blocking issues
2. Pending actions
3. Upcoming deadlines/reviews
4. Current progress
5. Recent results
6. Rankings
7. General information

This prevents users from missing academic actions that require immediate attention.

---

# 54. Navigation Model by Role

Each row is a button on the menu, with the pages it opens. An area with one page opens it directly.

## Admin

| Area | Pages |
| --- | --- |
| Home | Dashboard |
| Batches | Batches, Projects, Issues, Mentors, Coordinators |
| Reviews | Reviews & Rubrics, Sessions, Reviewers, Results, Rankings |
| People | Students, Faculty, Heads of Department, All Users, Student Photos, Import Users |
| Setup | Academic Years, Semester Setup, Academic Master Data, Promote Students |
| Reports | Reports, Project Reports, Project Titles, Achievements, Saved Projects |
| Notices | Announcements, Questions, Resources |
| System | Audit Log, Backups, Emergency lockdown, Ask Settings, Project rooms |
| Help | Help, Feedback |

## Head of Projects

| Area | Pages |
| --- | --- |
| Home | Dashboard |
| Batches | Batches, Issues, Mentors, Coordinators, Heads of Department |
| Reviews | Reviews & Rubrics, Sessions, Reviewers, Results, Rankings |
| Setup | Academic Year, Semester Setup |
| Reports | Reports, Project Reports, Project Titles, Achievements, Saved Projects |
| Notices | Announcements, Questions, Resources, Project rooms |
| Help | Help, Feedback |

## Head of Department

| Area | Pages |
| --- | --- |
| Home | Dashboard |
| Reports | Project Reports |
| Events | Register events |
| Saved | Saved Projects |
| Notices | Announcements |
| Search | Search |
| Help | Help, Feedback |

## Mentor

| Area | Pages |
| --- | --- |
| Home | Dashboard |
| Batches | My Batches, Form Batches, Pending approvals, Deliverables, Issues, Reset student password |
| Reviews | Evaluations, Reviews; for a Year Coordinator also Sessions and Reviewers |
| Projects | Project Titles, Project Reports, Rankings, Achievements, Saved Projects |
| Notices | Announcements, Questions, Resources, Project rooms |
| Help | Help, Feedback |

## Reviewer

| Area | Pages |
| --- | --- |
| Home | Dashboard |
| Reviews | Evaluations, Assigned Reviews, Assigned Batches, Issues |
| Projects | Project Titles, Project Reports, Rankings, Saved Projects |
| Notices | Announcements, Questions |
| Help | Help, Feedback |

## Student

| Area | Pages |
| --- | --- |
| Home | Dashboard |
| My Project | My Project |
| Projects | Project Titles, Saved Projects, Rankings, Achievements |
| Notices | Announcements, Questions, Resources |
| Help | Help, Feedback |

Feedback and Emergency lockdown appear only where they are switched on.

---

# 55. Interface Permission Principle

The UI must not rely only on hiding buttons.

Every protected action requires:

```text
UI permission check
+
Backend permission check
+
Current-state validation
+
Business-rule validation
```

Example:

```text
Mentor sees "Approve Milestone"
        ↓
Backend verifies:
- user is Batch Mentor
- Project is Active
- milestone is current
- previous milestone approved
- project not locked
        ↓
Approve
```

---

# 56. Responsive Design Requirements

The interface shall support:

```text
Desktop
Laptop
Tablet
Mobile
```

Recommended approach:

### Desktop

- menu strip at the left (section 3)
- full tables
- multi-column dashboards

### Tablet

- menu strip from 992 px, menu bar at the bottom below that
- reduced dashboard columns

### Mobile

- menu bar at the bottom (section 4)
- stacked cards
- horizontal table scrolling
- large touch targets
- simplified filters

---

# 57. Accessibility

At minimum:

- labels for all form fields
- keyboard-accessible controls
- readable contrast
- status text in addition to colours
- confirmation messages
- visible form errors
- sensible focus order

---

# 58. Interface Components to Reuse

Create reusable UI components for:

```text
AcademicContextSelector
StatusBadge
ProgressBar
TRLIndicator
MilestoneTimeline
BatchCard
StudentTable
ReviewCard
RubricTable
EvaluationForm
FileUpload
ReadinessChecklist
IssueBanner
RankingTable
NotificationPanel
ConfirmationDialog
PermissionDenied
EmptyState
```

This improves consistency and reduces duplicate frontend code.

---

# 59. Critical Interfaces

The interfaces requiring the most careful implementation are:

1. Batch Formation
2. Batch Project Dashboard
3. Milestone Management
4. Review Configuration
5. Review Scheduler
6. Rubric Evaluation
7. Milestone–TRL Challenge
8. Section Result Release
9. Ranking
10. Final Submission
11. Semester Transition

These screens carry the majority of the system's business rules.

---

# 60. Interface Design Status

The interface structure is now sufficiently defined to begin wireframing and frontend architecture.

The next useful design artefact should be the **Role and Permission Matrix** or the **System Architecture Design**.

For implementation order, the Role and Permission Matrix should be completed first because every interface action depends on access control.

---

# 61. Saved Projects

```text
Saved Projects
  Bookmarks    title line, note, Edit note, Remove
  Following    title line, kinds of update, Change updates, Unfollow
  Shortlists   mine, then Shared with me
```

The project page shows Bookmark, Follow and Add to shortlist; on a phone they fold into one Save menu. A list row shows a bookmark button and a menu with the other two; on a phone these sit under the title. All of them work without JavaScript.
