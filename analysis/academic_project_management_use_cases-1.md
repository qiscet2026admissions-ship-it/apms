# Academic Project Management System
## Use Case Specification

---

# 1. Purpose

This document defines the principal use cases of the Academic Project Management System.

Each use case specifies:

- Actor
- Preconditions
- Trigger
- Main flow
- Alternate/exception flows
- Validation rules
- Postconditions

These use cases form the bridge between the Software Requirements Specification and the database/UI design.

---

# 2. Actors

| Actor | Description |
|---|---|
| Admin | Super User with full access |
| Head of Projects | Controls academic project administration |
| Mentor | Supervises Batches and evaluates projects |
| Reviewer | Independently evaluates assigned Batches |
| Student | Participates in Batch project activities |
| System | Performs validations, calculations and automatic actions |

---

# UC-01 — Create Academic Year

### Primary Actor
Head of Projects

### Supporting Actor
Admin

### Preconditions

1. User is authenticated as Head of Projects.
2. No other academic year can remain active when a new one is activated.
3. The previous academic year must be archived before the new academic year can be created for activation.

### Trigger

Head selects **Create Academic Year**.

### Main Flow

1. Head enters the academic year, for example `2026–27`.
2. System creates the academic year.
3. Head chooses whether to copy configuration from the previous academic year.
4. If copying is selected, system displays available items:
   - milestone configuration
   - review templates
   - rubrics
   - review-document checklists
   - final-submission checklist
   - TRL configuration
5. Head selects required items.
6. System creates independent copies.
7. Head reviews the new configuration.
8. System performs the configuration-readiness check.
9. Missing requirements are displayed.
10. Head completes the required configuration.
11. System allows activation when all mandatory conditions pass.
12. Head activates the academic year.
13. System marks it as the only active academic year.

### Alternate Flow

If configuration is incomplete:

1. System blocks activation.
2. System displays missing configuration items.
3. Head completes them and retries.

### Validation Rules

- Only one academic year can be active.
- Previous academic year must be archived.
- Copied configuration must not modify archived source data.

### Postcondition

A new active academic year exists and Semester I project management can begin.

---

# UC-02 — Assign Mentors to a Section

### Primary Actor
Head of Projects

### Preconditions

1. Academic year is active.
2. Semester is active.
3. Eligible faculty accounts are Active.
4. Students exist for the selected Year, Branch and Section.

### Trigger

Head opens **Mentor Allocation**.

### Main Flow

1. Head selects:
   - Academic Year
   - Semester
   - Year
   - Branch
   - Section
2. System displays eligible faculty.
3. Head selects one or more Mentors.
4. System checks for applicable scheduling conflicts.
5. Head confirms the allocation.
6. System assigns selected Mentors to the Section.
7. Assigned Mentors receive access to the complete Section student list.

### Alternate Flow

Head may assign the same Mentor to another Section.

### Validation Rules

- Faculty must have Active status.
- Multiple Mentors may be assigned to one Section.
- One Mentor may serve multiple Sections.

### Postcondition

The Section has the Mentor(s) required for Batch formation.

---

# UC-03 — Form Batches

### Primary Actor
Mentor

### Preconditions

1. Mentor has been assigned to the Section.
2. Semester Batch formation is open.
3. Student status is Active.
4. Students have the same:
   - Year
   - Semester
   - Branch
   - Section

### Trigger

Mentor opens **Batch Formation**.

### Main Flow

1. System displays all eligible students in the Section.
2. System identifies students already allocated to another Mentor's Batch.
3. Mentor selects between 2 and 6 available students.
4. Mentor enters a Batch number.
5. System checks Batch-number uniqueness within the Section.
6. Mentor creates the Batch.
7. Selected students become unavailable for another Batch.
8. Mentor selects one student as Batch Leader.
9. Mentor repeats the process for additional Batches.
10. System continuously displays unassigned students.
11. Mentors in the same Section may view each other's Batch membership and problem information.

### Validation Rules

- Minimum Batch size = 2.
- Maximum Batch size = 6.
- One student can belong to only one Batch in a semester.
- Batch number must be unique within the Section.
- Mentor can manage only their own Batches.

### Postcondition

One or more valid Batches exist.

---

# UC-04 — Finalise Batch Formation

### Primary Actors
All Mentors assigned to the Section

### Preconditions

1. All eligible students in the Section have been assigned to exactly one Batch.
2. Every Batch satisfies the size rule.
3. Every Batch has a unique number within the Section.

### Trigger

Mentors choose **Finalise Batches**.

### Main Flow

1. System performs Batch validation.
2. First Mentor confirms.
3. System waits for remaining assigned Mentor confirmations.
4. Every Mentor confirms.
5. System locks Section Batch formation.
6. System marks Batch formation as Finalised.

### Alternate Flow — Reopen Before First Review

1. Both/all Section Mentors agree to reopen.
2. System reopens Batch formation.
3. Each Mentor may modify only their own Batches.
4. All validation rules apply again.
5. All Mentors reconfirm finalisation.

### Exception

Once the first formal review begins:

- Batch composition becomes permanently locked for the semester.

### Postcondition

Stable semester Batch structure is established.

---

# UC-05 — Define Project Problem

### Primary Actors
Mentor, Students

### Preconditions

1. Batch has been finalised.
2. Project is active.

### Trigger

Batch begins problem-selection activity.

### Main Flow

1. Students/Mentor prepare:
   - problem title
   - problem description
   - objectives
2. Mentor reviews the problem.
3. Mentor approves the problem.
4. System stores the approved problem definition.
5. Problem Selection milestone may be approved according to milestone configuration.

### Change Flow

1. Students propose a revised:
   - title
   - objective
   - scope
2. Existing approved version remains active.
3. Mentor reviews the proposal.
4. Mentor approves or rejects it.
5. If approved, new version becomes active.
6. System retains the project-definition change history.

### Validation Rule

Problem duplication within the same review venue is checked operationally by Mentors.

### Postcondition

The Batch has an approved project problem.

---

# UC-06 — Configure and Manage Milestones

### Primary Actor
Head of Projects

### Operational Actor
Mentor

### Preconditions

Semester configuration is open.

### Configuration Flow

1. Head specifies:
   - number of milestones
   - milestone names
   - order
   - deadlines
2. System validates sequential order.
3. Head saves milestone configuration.
4. Configuration becomes applicable to the semester.

### Mentor Progress Flow

1. Mentor opens a Batch.
2. System displays the currently unlocked milestone.
3. Mentor reviews project progress.
4. Mentor marks milestone **Approved**.
5. System records approval.
6. System unlocks the next milestone.

### Revoke Flow

1. Mentor determines previously approved work is insufficient.
2. Mentor changes the milestone back to **Pending**.
3. Subsequent progression is restricted appropriately.

### Automatic Overdue Flow

If the applicable deadline passes before approval:

1. System displays milestone as **Overdue**.
2. Mentor may still approve it later.

### Validation Rules

- Milestones are sequential.
- Later milestones cannot be approved before earlier ones.
- Students cannot directly control milestone status.

### Postcondition

Milestone progress reflects Mentor-approved project progress.

---

# UC-07 — Update TRL

### Primary Actor
Mentor

### Preconditions

Project is active and no relevant lock prevents modification.

### Trigger

Mentor opens the TRL control.

### Main Flow

1. System displays TRL 1–9.
2. Mentor selects the current TRL.
3. System saves the selected value.
4. TRL progress bar updates.

### Allowed Actions

Mentor may:

- increase TRL
- decrease TRL
- skip TRL levels

### Validation Rules

- Valid range is TRL 1–9.
- TRL is independent of milestone progression.
- Only current TRL needs to be displayed normally.

### Postcondition

Batch has an updated current TRL.

---

# UC-08 — Enter Project-Hour Progress

### Primary Actor
Mentor

### Supporting Actor
Student

### Preconditions

Project is active.

### Trigger

Mentor conducts a project-hour session.

### Main Flow

1. Mentor selects the Batch.
2. Mentor enters:
   - work completed
   - pending work
   - issues/blockers
   - next action
3. Mentor saves the entry.
4. System stores the project-hour record.
5. Students can view the entry.

### Comment Flow

1. Student or Mentor posts a comment.
2. System stores it under the progress entry.
3. Comment owner may later edit or delete their own comment.
4. Reviewer and Head may view comments but cannot reply.

### Edit Flow

Mentor may edit a previous project-hour progress entry.

Only the latest version must be retained.

### Completion Restriction

After project completion:

- no new progress entries may be created;
- existing progress entries may still be edited until academic-year archiving.

### Postcondition

Current project-hour progress is documented.

---

# UC-09 — Configure Formal Review

### Primary Actor
Head of Projects

### Preconditions

Academic year and semester are active.

### Trigger

Head chooses **Create Review**.

### Main Flow

1. Head creates Review 1, Review 2, Review 3, etc.
2. Head configures:
   - rubric
   - Mentor/Reviewer scoring model
   - mandatory review documents
   - evaluation deadline
   - optional expected TRL target
3. Head creates review sessions.
4. Each session receives:
   - Section
   - date
   - time
   - venue
5. Head assigns Reviewer(s).
6. System performs conflict validation.
7. Head reviews readiness.
8. System verifies required configuration.
9. Head publishes the review.
10. System publishes schedule and rubric together.
11. Students, Mentors and Reviewers receive in-app notifications.

### Validation Rules

- One session belongs to one Section.
- Standard session duration = 120 minutes.
- Multiple Batches may belong to the same session.
- Mentor/Reviewer/venue scheduling conflicts shall be blocked.
- Mentor cannot be Reviewer for their own Batch.

### Postcondition

Formal review is published and ready for evaluation.

---

# UC-10 — Submit Review Documents

### Primary Actor
Student

### Preconditions

Review exists for the Batch.

### Main Flow

1. Student opens review submissions.
2. System displays required documents.
3. Student uploads available documents.
4. System records:
   - file
   - uploader
   - timestamp
   - version
5. Student may replace files.
6. Previous review-file versions are retained.

### Missing Document Flow

If mandatory documents are missing:

1. System displays a warning.
2. Evaluation is still permitted.

### Postcondition

Review submission material is available to authorised evaluators.

---

# UC-11 — Mentor Evaluation

### Primary Actor
Mentor

### Preconditions

1. Mentor is assigned to the Batch.
2. Review is open for evaluation.

### Main Flow

1. Mentor opens the Batch evaluation.
2. System displays appropriate rubric.
3. Mentor enters group-level marks.
4. System applies group marks to Batch students.
5. Mentor enters individual marks for each present student.
6. For absent students, individual criteria are marked **AB**.
7. Mentor may enter optional overall remarks.
8. Entries are auto-saved as draft.
9. System calculates totals automatically.
10. System validates missing required criteria.
11. Mentor submits the evaluation.
12. Evaluation becomes locked.

### Visibility

Mentor may view the Reviewer's submitted evaluation.

### Validation Rules

- Marks must be whole numbers.
- Marks cannot exceed criterion maximum.
- Negative marks are prohibited.
- Applicable criteria require marks.
- AB is permitted only for absent student's individual criteria.

### Postcondition

Mentor evaluation is submitted.

---

# UC-12 — Reviewer Evaluation

### Primary Actor
Reviewer

### Preconditions

1. Reviewer is assigned to the Batch.
2. Review is open.

### Main Flow

1. Reviewer opens assigned Batch.
2. Reviewer views permitted project information.
3. Reviewer opens Reviewer rubric.
4. Reviewer enters:
   - group marks
   - individual marks
   - AB where applicable
   - optional remarks
5. System auto-saves draft.
6. System validates marks.
7. Reviewer submits evaluation.
8. Evaluation becomes locked.

### Visibility Restriction

Reviewer shall not see Mentor marks before or after Reviewer submission under normal role access.

### Postcondition

Reviewer evaluation is submitted.

---

# UC-13 — Reopen Submitted Evaluation

### Primary Actor
Head of Projects

### Supporting Actor
Mentor or Reviewer

### Preconditions

Evaluation has already been submitted.

### Trigger

Correction is required.

### Main Flow

1. Head identifies evaluation.
2. Head grants reopen permission.
3. System changes evaluation to editable state.
4. Concerned evaluator edits marks.
5. System validates revised evaluation.
6. Evaluator resubmits.
7. System locks it again.
8. Important changes are recorded in audit data.

### Constraint

Head normally does not directly modify evaluator marks.

Admin retains Super User access.

### Postcondition

Corrected evaluation replaces the previous submitted state.

---

# UC-14 — Raise and Resolve Milestone/TRL Challenge

### Primary Actor
Reviewer

### Supporting Actors
Mentor, Head of Projects

### Preconditions

Reviewer is assigned to the Batch.

### Trigger

Reviewer believes current Milestone and/or TRL is inappropriate.

### Main Flow

1. Reviewer selects **Raise Milestone/TRL Issue**.
2. Reviewer enters:
   - proposed Milestone value
   - proposed TRL value
3. System creates status **Unresolved**.
4. Dashboard displays Unresolved for the Batch.
5. System sets:
   - Milestone ranking contribution = 0
   - TRL ranking contribution = 0
6. Mentor receives notification.
7. Mentor reviews Reviewer values.

### Resolution Path A — Mentor Accepts

1. Mentor selects **Accept Reviewer Values**.
2. System marks issue Resolved.
3. Reviewer values become the agreed values.
4. Values are locked for that review.
5. Ranking contributions are restored.

### Resolution Path B — Mentor Counter-Proposes

1. Mentor enters a different Milestone + TRL pair.
2. Reviewer views Mentor's values.
3. Reviewer may:
   - accept; or
   - revise their own values.
4. Process continues until both value pairs match.
5. System automatically marks issue Resolved.

### Escalation

If issue remains unresolved:

1. Head sees the issue.
2. Head sets a resolution deadline.
3. Mentor and Reviewer receive notification.
4. System sends reminder one day before deadline.
5. Head may extend the deadline.

### Blocking Effects

While unresolved:

- Milestone contribution = 0
- TRL contribution = 0
- affected Section result release is blocked
- final project completion is blocked
- final ranking freeze is blocked
- academic-year archiving is blocked

### Student Visibility

Students see:

- **Unresolved** while open
- final agreed values after resolution

Students do not see live Mentor/Reviewer proposals.

### Postcondition

Milestone and TRL are mutually agreed and locked for the relevant review.

---

# UC-15 — Release Section Results

### Primary Actor
Head of Projects

### Preconditions

For the Section:

1. Required Mentor evaluations are submitted.
2. Required Reviewer evaluations are submitted.
3. No blocking Milestone/TRL dispute remains.

### Main Flow

1. Head opens review result management.
2. System displays completion status by Section.
3. Head selects a ready Section.
4. System performs release validation.
5. Head confirms result release.
6. System publishes results for that Section.
7. Students receive result-release notification.
8. Students can view:
   - Mentor marks
   - Reviewer marks
   - rubric-wise breakup
   - overall remarks where available
9. Review rankings update.

### Alternate Flow

Other Sections may remain unreleased.

Released Sections contribute to the current semester ranking immediately.

### Postcondition

The selected Section's review result becomes visible to students.

---

# UC-16 — Calculate Review and Final Rankings

### Primary Actor
System

### Configuration Actor
Head of Projects

### Preconditions

Relevant results have been released.

### Review Ranking Flow

1. System includes students/Batches from released Sections.
2. Review scores are calculated using configured Mentor/Reviewer rules.
3. Student ranks are generated.
4. Batch averages are calculated.
5. Batch ranks are generated.
6. Rankings update whenever another Section releases results.

### Final Ranking Formula

The system calculates:

**Final Ranking Score = Review Marks Component + TRL Component + Milestone Progress Component**

The Head configures the three component weightages.

Validation:

**Total weightage = 100%**

### TRL Contribution

TRL shall use progressive linear scoring:

**TRL 1 < TRL 2 < … < TRL 9**

### Milestone Contribution

Milestone Progress depends on milestone completion.

### Student Tie Rule

1. Compare rounded final ranking score.
2. If tied, compare individual-component marks.
3. If still tied, assign same rank.

### Batch Ranking

Batch score is based on average student score.

For an absent student, available group-only total still contributes to Batch average.

Tie rule:

1. Compare Batch score.
2. If tied, compare group-level rubric marks.
3. If still tied, assign same rank.

### Ranking Method

Dense ranking:

**1, 1, 2, 3**

### Postcondition

Current Student and Batch rankings are available.

---

# UC-17 — Final Project Submission

### Primary Actor
Student

### Approval Actor
Mentor

### Preconditions

1. Final configured review result has been released.
2. Project is eligible for final submission.
3. No blocking unresolved Milestone/TRL issue exists.

### Main Flow

1. Student opens Final Submission.
2. System shows final-submission checklist.
3. Student uploads required final material.
4. System records submission.
5. If after deadline, system marks submission Late.
6. Mentor reviews final submission.

### Return for Correction

1. Mentor returns submission for correction.
2. Mentor provides comments.
3. Student updates latest submission.
4. Student resubmits.
5. Older final-submission versions need not be retained.

### Approval

1. Mentor approves final submission.
2. System completes final milestone.
3. System marks project **Completed**.
4. System locks:
   - final files
   - milestones
   - TRL
   - problem definition
5. System freezes Student and Batch final rankings.

### Postcondition

Semester project is completed.

---

# UC-18 — Complete Semester I and Activate Semester II

### Primary Actor
Head of Projects

### Preconditions

System checks Semester I:

- all Batches completed
- all review results released
- no unresolved Milestone/TRL issues

### Main Flow

1. Head chooses Semester II activation.
2. System performs Semester I completion check.
3. If successful, Semester I becomes read-only.
4. Head begins Semester II setup.
5. Eligible students are carried forward normally.
6. Admin may apply permitted eligibility changes.
7. Mentor allocations normally carry forward but may be adjusted.
8. Review patterns and venues may be reused if desired.
9. Fresh Semester II Batch formation is performed.
10. New independent Project 2 begins.
11. Semester II TRL starts from TRL 1.
12. Semester II milestone progress begins from its configured first milestone.

### Failure Flow

If Semester I is incomplete:

1. System blocks Semester II activation.
2. Completion-check failure is shown.

### Postcondition

Semester II becomes the active semester.

---

# UC-19 — Archive Academic Year

### Primary Actor
Head of Projects

### Supporting Actor
System

### Preconditions

1. Semester I completed.
2. Semester II completed.
3. All review results released.
4. All projects completed.
5. No unresolved Milestone/TRL issues remain.

### Main Flow

1. Head selects **Archive Academic Year**.
2. System validates archive conditions.
3. Head confirms.
4. System archives the academic year.
5. All academic project records become read-only.
6. Normal student/faculty access follows archived-access restrictions.
7. Admin and Head retain authorised archive access.

### Unarchive Flow

1. Head selects archived academic year.
2. Head chooses **Unarchive**.
3. System restores appropriate access according to role rules.

### Postcondition

Academic year is preserved as historical read-only data.

---

# UC-20 — Manage Users

### Primary Actor
Admin

### Main Functions

Admin can:

- create individual users
- bulk import users through Excel/CSV
- update permitted user information
- reset passwords
- assign roles
- assign/change Head of Projects
- change account status
- manage Departments
- manage Branches
- manage Sections
- manage Year/Semester information
- promote students
- deactivate accounts
- reactivate eligible accounts
- access audit information
- perform Super User actions

### Important Rules

- Accounts are deactivated rather than deleted.
- Roll Number identifies students.
- Employee ID identifies faculty.
- Only Active students can join new Batches.
- Only Active faculty can receive new assignments.

### Postcondition

System user and organisational data remain current.

---

# UC-21 — Publish Announcement

### Primary Actor
Head of Projects

### Preconditions

Head is authenticated.

### Main Flow

1. Head creates announcement.
2. Head selects target:
   - all users
   - Branch
   - Section
   - Mentor group
   - Reviewer group
3. Head enters announcement content.
4. Optional files are attached.
5. Head publishes.
6. Target users receive an unread announcement indicator.

### Maintenance

Head may edit or delete announcements.

### User Behaviour

Announcements are read-only.

Opening an announcement clears its unread state.

### Postcondition

Academic notice is delivered to the selected audience.

---

# UC-22 — Search and Navigate Project Records

### Primary Actors
All authorised users

### Main Navigation Hierarchy

**Academic Year → Semester → Year → Branch → Section → Batch**

### Head/Admin

May search across broad authorised project data.

### Mentor

Can manage own Batches and view permitted information from other Batches within the same Section.

### Reviewer

Restricted to assigned review Batches.

### Student

Restricted to own Batch/project context.

### Search Fields

May include:

- Roll Number
- Student Name
- Batch Number
- Mentor
- Reviewer
- Problem title

### Postcondition

User reaches authorised project information efficiently.

---

# UC-23 — Export Reports

### Primary Actors
Head of Projects, Admin

### Main Flow

1. User selects required data/report.
2. User applies filters.
3. User chooses:
   - Excel
   - PDF
4. System generates the export.
5. User downloads the generated file.

### Exportable Information May Include

- review results
- rankings
- project records
- milestone information
- progress information
- consolidated academic data

### Postcondition

Required academic/project data is available outside the system in a structured format.

---

# 3. Use Case Dependency Summary

```text
Create Academic Year
        ↓
Assign Mentors
        ↓
Form Batches
        ↓
Finalise Batches
        ↓
Define Problem
        ↓
Milestones + TRL + Project-Hour Progress
        ↓
Configure Review
        ↓
Upload Review Documents
        ↓
Mentor Evaluation + Reviewer Evaluation
        ↓
Milestone/TRL Resolution (if required)
        ↓
Release Section Results
        ↓
Review Ranking
        ↓
Further Reviews
        ↓
Final Submission
        ↓
Mentor Approval
        ↓
Final Ranking Freeze
        ↓
Semester Completion
        ↓
Semester II / Next Project
        ↓
Academic-Year Archive
```

---

# 4. Critical State Transitions

## Batch

```text
Forming
  ↓
Finalised
  ↓
Locked after first review
```

## Milestone

```text
Pending
  ↓
Approved

Deadline exceeded before approval → Overdue

Approved → Pending
when Mentor revokes approval
```

## Evaluation

```text
Draft
  ↓
Submitted
  ↓
Locked

Locked
  ↓ Head permission
Reopened
  ↓
Resubmitted
  ↓
Locked
```

## Milestone/TRL Challenge

```text
Reviewer raises issue
        ↓
Unresolved
        ↓
Mentor + Reviewer agree
        ↓
Resolved
        ↓
Locked for that review
```

## Project

```text
Active
  ↓
Final Submission
  ↓
Mentor Approved
  ↓
Completed
  ↓
Read-only
```

## Academic Year

```text
Configuration
  ↓
Active
  ↓
Semester I Complete
  ↓
Semester II Active
  ↓
Semester II Complete
  ↓
Archived
```

---

# 5. Design Readiness

The requirements and use cases are now sufficiently defined to start the **domain model and database design**.

The next design artefact should identify the core entities and relationships, including:

**AcademicYear, SemesterProject, Department, Branch, Section, User, Student, Faculty, MentorAssignment, Batch, BatchMember, Project, Milestone, TRL, ProgressLog, Review, ReviewSession, ReviewerAssignment, Rubric, RubricCriterion, Evaluation, EvaluationScore, Submission, MilestoneTRLChallenge, Ranking, Notification, Announcement and AuditLog.**
