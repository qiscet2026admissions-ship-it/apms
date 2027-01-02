# Academic Project Management System
## Business Rules Catalogue

---

# 1. Purpose

This document defines the fixed business rules that govern the Academic Project Management System.

These rules are intended to remove ambiguity during database design, UI design, implementation, validation and testing.

---

# 2. Academic Year and Semester Rules

### BR-01 — Single Active Academic Year
Only one academic year may be active at a time.

### BR-02 — Two Project Semesters
Every academic year shall contain exactly two sequential project semesters:

- Semester I → Project 1
- Semester II → Project 2

### BR-03 — Semester Activation
A draft academic year may start in either semester after the selected semester passes its readiness checks. Starting in Semester II makes an unstarted Semester I read-only. A year that starts in Semester I moves to Semester II after Semester I is fully completed.

### BR-04 — Independent Semester Projects
Semester I Project and Semester II Project shall be treated as independent projects.

### BR-05 — No Project Continuation Assumption
Semester II Project shall not be treated as a continuation of Semester I Project.

### BR-06 — Semester I Read-Only After Completion
Once Semester I is completed and Semester II becomes active, Semester I records shall remain read-only.

### BR-07 — Academic Year Creation Dependency
A new academic year shall not be activated until the previous academic year is archived.

### BR-08 — Draft Academic Year
A new academic year may exist in Draft state before activation.

### BR-09 — Draft Visibility
Draft academic years shall be visible only to the Head of Projects and Admin.

### BR-10 — Activation Readiness Check
Academic-year activation shall be blocked until mandatory configuration requirements are complete.

---

# 3. Academic Structure Rules

### BR-11 — Academic Identity Structure
The academic identity hierarchy shall be:

**Academic Year → Semester → Year → Branch → Section**

### BR-12 — Year Terminology
The term **Year** shall be used in requirements, screens, labels and documentation.

### BR-13 — Section Naming
Sections shall be represented using uppercase Roman numerals, such as:

**I, II, III, IV**

### BR-14 — Student Branch
A student's Branch shall remain fixed after creation. Ordinary edits and promotion do not change it. Admin may correct an admission error explicitly: the preview shows the current and proposed Branch, and any Batch move the current Batch would need. The home Branch is not otherwise changed.

### BR-15 — Editable Student Academic Placement
Admin may modify a student's Year, Semester and Section when required.

### BR-16 — Faculty Department
Each faculty member shall have a Department.

### BR-17 — Cross-Department Academic Assignment
Faculty may mentor or review Batches belonging to another Department.

---

# 4. User and Role Rules

### BR-18 — Admin Super User
Admin shall be the Super User and may access and manage all system modules and records.

### BR-19 — Single Active Head of Projects
Only one active Head of Projects shall exist at a time.

### BR-20 — Head Assignment
Admin shall assign or replace the Head of Projects.

### BR-21 — Multiple Faculty Roles
A faculty member may simultaneously hold Mentor and Reviewer roles.

### BR-22 — Combined Faculty Dashboard
A faculty member holding both Mentor and Reviewer roles shall use one combined dashboard.

### BR-23 — Self-Review Prohibited
A faculty member shall not review a Batch for which they are the Mentor.

### BR-24 — Role-Based Access
Normal system access shall be governed by role-based permissions.

---

# 5. Authentication and Account Rules

### BR-25 — Student Login ID
Students shall log in using Roll Number.

### BR-26 — Faculty/Admin Login ID
Faculty and Admin shall log in using Employee ID.

### BR-27 — Default Password
Admin shall assign the initial default password.

### BR-28 — First Login Password Change
Users shall be forced to change the default password after first login.

### BR-29 — Password Reset
Admin can reset any account password. A Mentor can reset a student password while the student belongs to one of that Mentor's Batches in the active semester of the active academic year. The Mentor finds the student by the full Roll Number, ignoring case and spaces. Every reset is audited and requires a password change at the account holder's next sign-in.

### BR-30 — Identifier Protection
Users shall not be allowed to edit their own Roll Number or Employee ID.

### BR-31 — Inactivity Logout
The system shall automatically log out a user after 15 minutes of inactivity.

### BR-32 — Multiple Sessions
Multiple simultaneous login sessions shall be allowed.

### BR-33 — Account Deletion
User accounts shall be deactivated rather than permanently deleted.

---

# 6. Student Status Rules

### BR-34 — Student Status Values
Student status shall support:

- Active
- Detained
- Discontinued
- Passed Out
- Inactive

### BR-35 — Batch Eligibility
Only Active students shall be eligible for new Batch formation.

### BR-36 — Detained Students
Detained students shall not be promoted or allocated to a new Batch until reactivated as Active.

### BR-37 — Discontinued Students
Discontinued students shall remain disabled while historical records are preserved. Admin may reverse a mistaken Discontinued status. The student becomes Active and can sign in. Former Batch duties are not restored.

### BR-38 — Passed Out Students
Passed Out students shall remain disabled and shall not be reactivated through the ordinary status form. Admin may reverse a mistaken Passed Out status in the same way as a mistaken Discontinued status.

### BR-39 — Inactive Students
Inactive students may be reactivated.

### BR-40 — Inactive Student Reactivation
On reactivation, Roll Number and Branch shall be retained, while Year, Semester and Section shall be assigned afresh.

---

# 7. Faculty Status Rules

### BR-41 — Faculty Status Values
Faculty status shall support:

- Active
- Inactive
- Retired
- Left Institution

Admin may reverse a mistaken Retired or Left Institution status. The faculty member becomes Active and can sign in. Former duties are not restored. The Head of Department login stays disabled until Admin restores that same login.

### BR-42 — Faculty Assignment Eligibility
Only Active faculty shall be eligible for new Mentor or Reviewer assignments.

### BR-43 — Faculty Deactivation Restriction
A faculty member shall not be deactivated while active Mentor or Reviewer duties remain assigned.

### BR-44 — Reassignment Before Deactivation
Affected active duties shall be reassigned before faculty deactivation.

### BR-45 — Assignment Inheritance
A newly assigned Mentor or Reviewer shall inherit the project/review context required to perform the new role.

---

# 8. Student Promotion Rules

### BR-46 — Promotion Support
Admin shall support both individual and bulk student promotion.

### BR-47 — Promotion Scope
Bulk promotion may be carried out by Branch or Section.

### BR-48 — Promotion Advancement
Promotion shall advance Semester and, where applicable, Year.

### BR-49 — Promotion Exclusion
Admin may exclude detained or otherwise non-promoted students.

### BR-50 — Section Change on Promotion
Section may remain unchanged or may be reassigned during promotion.

### BR-51 — Branch Preservation
Branch shall remain fixed during promotion.

### BR-52 — Final Semester Completion
Students beyond the final semester shall be marked Passed Out rather than promoted further.

---

# 9. Mentor Assignment Rules

### BR-53 — Mentor Assignment Scope
Mentors shall be assigned at:

**Year + Semester + Branch + Section**

### BR-54 — Multiple Mentors per Section
A Section may have more than one Mentor.

### BR-55 — Mentor Across Sections
A Mentor may handle Batches belonging to multiple Sections, provided review schedule conflicts do not occur.

### BR-56 — Semester II Carry-Forward
Semester II shall normally retain the same Section-level Mentor assignments from Semester I, although the Head may modify them before Batch formation.

---

# 10. Batch Formation Rules

### BR-57 — Terminology
The term **Batch** shall be used instead of Group.

### BR-58 — Batch Size
Each Batch shall contain at least 2 students.

### BR-59 — Batch Academic Uniformity
All students in one Batch shall belong to the same:

- Year
- Semester
- Branch
- Section

### BR-60 — Single Batch Membership
A student shall belong to only one Batch in a semester.

### BR-61 — Shared Section Student View
Mentors assigned to the same Section may view the entire eligible Section student list during Batch formation.

### BR-62 — Mentor Batch Ownership
Each Mentor shall create and edit only their own Batches.

### BR-63 — Student Allocation Lock
Once a student is placed in one Batch, the student shall become unavailable for allocation to another Batch.

### BR-64 — Unassigned Student Visibility
The system shall show students who are still unassigned. A student who moves to another Section in the same semester is shown only in the new Section. Detained and discontinued students stay in their Section, listed as not eligible with the reason.

### BR-65 — Section Completion Requirement
Batch formation for a Section shall not be finalised until every eligible student is assigned exactly once.

### BR-66 — Batch Number Uniqueness
Batch numbers shall be unique within the Section.

### BR-67 — Section Mentor Visibility
Mentors assigned to the same Section may view other Mentors' Batch numbers, members and project information in read-only mode.

### BR-68 — Batch Finalisation Confirmation
All Mentors assigned to the Section shall confirm Batch formation before finalisation.

### BR-69 — Reopening Before First Review
Finalised Batch formation may be reopened before Review 1 only through agreement of the Section Mentors.

### BR-70 — Permanent Batch Lock
After the first formal review begins, Batch composition shall remain permanently locked for that semester. Admin may still change one Batch's Mentor, name a Leader, or move a student. Those corrections do not reopen formation or unlock a completed semester.

Once formation is finalised or locked, the Batch's Mentor may ask to remove a student (Detained, Discontinued, placed in the wrong Batch, or another stated reason) or to add an Active student of the Section who has no Batch. The Head or Admin approves or declines the request until the semester closes. The Head and Admin may also add or remove a student themselves, with a reason and at once, before or after finalisation. A Batch keeps at least two students, removing the Leader names a new one, and a student with review marks in the Batch cannot be removed. Removal does not change the student's college record.

After formation, a Mentor may also ask for a student who is in another Batch of the Section. The student's current Mentor, the Head or Admin decides; between one Mentor's own Batches, or when the Head or Admin does it, the move applies at once. If the student's record keeps them out, the Mentor may report it to Admin.

### BR-71 — Cross-Mentor Transfer
During the running semester, a Mentor can request a transfer to another Mentor’s Batch in the same Section Offering. The receiving Mentor must approve it; the Head or Admin may approve or decline it in their place. Finalising formation keeps pending requests. Mentors in that Section Offering can add eligible students from its unassigned pool.

The Mentor who asked may withdraw a transfer or reassignment request until it is decided. That Mentor, the Head and Admin may remind the person who decides it, at most once in 24 hours. The decider is notified when a request arrives, and the Mentor who asked is notified of the decision.

Admin may move a student immediately, including to another Mentor and to another Section of the same programme year and semester, without a second approval. Both projects must be open. Each Batch keeps at least two students. A move of the Leader names the replacement in the same action. Mentor requests and approvals are unchanged.

After any move, by a Mentor, the Head or Admin, each review is assessed by one Batch. If neither Batch's session has started, the destination Batch assesses it. If either session has started, the original Batch keeps that review, its timetable, marks and release, including after a later move, a reopened evaluation or a rescheduled session. The student and any new Leader are notified when the move applies.

### BR-72 — Fresh Semester II Batches
Semester II shall use fresh Batch formation.

### BR-73 — Batch Number Reuse
Batch numbering may restart in Semester II according to the normal Section-level rule.

---

# 11. Batch Leader Rules

### BR-74 — Batch Leader Selection
The Mentor shall select one Batch Leader. During the running semester Admin may name a current member as Leader directly. Confirmations and formation status stay as they are.

### BR-75 — Batch Leader Permissions
Batch Leader status shall not provide additional system permissions, with one exception: only the Batch Leader sends the Batch's problem definition to the Mentor and withdraws it before the Mentor decides (BR-325). A change of Leader moves this authority at once.

---

# 12. Project Identity Rules

### BR-76 — Project Identity
Each semester project shall be identifiable using:

**Academic Year + Year + Semester + Branch + Section + Batch Number**

### BR-77 — Internal Project ID
The system may maintain a separate internal unique Project ID.

---

# 13. Problem Statement Rules

### BR-78 — Problem Approval
The Mentor shall define or approve the Batch problem statement.

### BR-79 — Minimum Initial Problem Fields
The initial problem definition shall include at least:

- Problem title
- Problem description
- Objectives

### BR-80 — Student Change Proposal
Students propose the problem definition, and any change to it, as one shared draft of the whole document: title, description, objectives, abstract and scope (BR-324).

### BR-81 — Mentor Approval of Project Changes
Proposed changes shall become official only after Mentor approval. The Mentor approves or returns the whole document at once (BR-326).

### BR-82 — Existing Value Remains Active
Until a proposed change is approved, the current approved value shall remain active.

### BR-83 — Project Definition History
Project-definition changes shall retain appropriate history: saved draft changes with author and time, every version sent, withdrawn, returned or approved, and the Mentor's own edits. Restoring an earlier version adds a new draft revision; nothing is deleted.

### BR-84 — Problem Uniqueness Responsibility
Problem-statement uniqueness within the same review venue shall be managed operationally by Mentors rather than automatically enforced by the system.

---

# 14. Milestone Rules

### BR-85 — Semester-Specific Milestones
Milestone count, names, order and deadlines shall be configurable separately for each semester.

### BR-86 — Sequential Milestones
Milestones shall progress sequentially.

### BR-87 — Milestone Dependency
A later milestone shall not be approved before the previous milestone is approved.

### BR-88 — Mentor-Controlled Milestones
Only the Mentor shall control normal milestone status.

### BR-89 — Milestone Status
Milestone workflow shall use:

- Pending
- Approved
- Overdue

### BR-90 — Overdue Calculation
A milestone shall be shown as Overdue when its deadline passes before approval.

### BR-91 — Late Approval
An overdue milestone may still be approved by the Mentor.

### BR-92 — Revoke Approval
The Mentor may return an Approved milestone to Pending.

### BR-93 — Next Milestone Unlock
Approval of the current milestone shall automatically unlock the next milestone.

### BR-94 — Deadline Only
Milestones require a deadline but do not require a start date.

### BR-95 — Milestone Deliverables
A milestone may have no deliverables, in which case the Mentor approves it directly. When the Head configures deliverables, each item is a file, a link, or either, and may be required or optional. Missing optional items never block approval. One shared submission belongs to the Batch. Any member may contribute. The formal submitter is recorded separately. The first formal submission locks that milestone's checklist structure for the semester. Instruction clarifications and deadline extensions remain allowed.

### BR-96 — Optional Student Note
Students may add an optional milestone completion note.

### BR-97 — Deadline Extension
The Head of Projects may apply a global milestone extension or Batch-specific extension.

### BR-98 — Milestone Ranking Equality
Milestones shall contribute equally to the milestone-progress component unless a later configuration explicitly changes this rule.

---

# 15. TRL Rules

### BR-99 — TRL Scale
Every project shall use Technology Readiness Level from TRL 1 to TRL 9.

### BR-100 — Mentor TRL Control
The Mentor shall control the current TRL.

### BR-101 — TRL Flexibility
The Mentor may increase, decrease or skip TRL levels.

### BR-102 — TRL Independence
TRL progression shall be independent of milestone progression.

### BR-103 — Current TRL
Only the current TRL is required for normal display.

### BR-104 — TRL Progress Bar
TRL shall be displayed as a 1–9 progress bar.

### BR-105 — Semester II TRL Reset
Semester II shall begin at TRL 1.

---

# 16. Project-Hour Progress Rules

### BR-106 — Batch-Level Progress
Project-hour progress shall be recorded at Batch level.

### BR-107 — Required Progress Fields
A project-hour progress entry shall contain:

- Work completed
- Pending work
- Issues/blockers
- Next action

Record the Mentor’s guidance and agreed next step under Next action. Leave it blank only if every student was absent.

### BR-108 — Meeting Evidence
A Project Hour entry records the meeting and attendance. The Mentor can log a missed meeting with everyone marked absent.

### BR-109 — Progress Editing
The assigned Mentor may edit their own progress entry. After reassignment, the incoming Mentor records corrections to earlier advice in the next Project Hour.

### BR-110 — Progress Versioning
Only the latest version of an edited progress entry is required.

### BR-111 — Progress Comments
Students and Mentor may comment on project-hour entries.

### BR-112 — Progress Comment Editing
Users may edit or delete their own project-hour comments.

### BR-113 — Head/Reviewer Comment Access
Head and assigned Reviewer may view progress comments but shall not reply.

### BR-114 — Post-Completion Progress
After project completion, no new progress entry may be added.

### BR-115 — Existing Progress Edit After Completion
Mentors can edit entries until the semester closes. Before the academic year is archived, Admins can correct attendance or withdraw a wrong-Batch entry. Record the reason in the audit log.

### BR-116 — No Ranking Contribution
Project-hour logs shall not contribute to ranking.

---

# 17. Project Discussion Rules

### BR-117 — Discussion Participants
Only Batch students and Mentor may participate in project discussion.

### BR-118 — Discussion Immutability
Project discussion comments shall not be edited or deleted once posted.

### BR-119 — Discussion Metadata
Each discussion comment shall record author, date and time.

### BR-120 — Completion Lock
Project discussion becomes read-only after project completion.

---

# 18. Review Configuration Rules

### BR-121 — Configurable Review Count
The number of reviews shall be configurable separately for each semester.

### BR-122 — Review Naming
Reviews shall be automatically named:

**Review 1, Review 2, Review 3, ...**

### BR-123 — Review Components
Each review shall include:

- Schedule
- Venue
- Reviewer assignment
- Rubric
- Required documents
- Evaluation deadline
- Result release

### BR-124 — Standard Review Duration
Review sessions shall normally be 120 minutes.

### BR-125 — One Section per Session
Each review session shall belong to exactly one Section.

### BR-126 — Multiple Batches per Session
A review session may contain multiple Batches from the same Section.

### BR-127 — Multiple Sessions per Section
A Section may use multiple review sessions.

### BR-128 — No Batch-Level Presentation Slot Requirement
Individual Batch presentation times/order are not required.

### BR-129 — Reviewer Across Sections
A Reviewer may evaluate different Sections in separate sessions.

### BR-130 — No Mixed Sections in Same Session
A Reviewer shall not evaluate Batches from different Sections within the same session.

---

# 19. Review Scheduling Rules

### BR-131 — Head Controls Schedule
The Head of Projects shall create and publish review schedules.

### BR-132 — Rescheduling
The Head may modify date, time, venue or Reviewer.

### BR-133 — Schedule Conflict Prevention
The system shall block overlapping assignments involving the same:

- Mentor
- Reviewer
- Venue

### BR-134 — Cancellation
The Head may cancel review sessions.

### BR-135 — Cancellation History
Cancelled sessions may remain visible with status Cancelled.

### BR-136 — Cancellation Reason
A cancellation reason shall not be mandatory.

### BR-137 — Publication Notification
Students, Mentors and Reviewers shall receive an in-app notification when a review is published.

### BR-138 — No Pre-Review Reminder
A separate automatic reminder before the review date is not required.

---

# 20. Reviewer Assignment Rules

### BR-139 — One Reviewer per Batch per Review
Each Batch shall have one Reviewer for each review.

### BR-140 — Reviewer May Change
The Reviewer may change from one review to another.

### BR-141 — Bulk Reviewer Assignment
The system shall support bulk Reviewer assignment by Mentor, with Batch-level override.

### BR-142 — Copy Reviewer Assignments
Reviewer assignments may be copied from a previous review and modified.

### BR-143 — Active Faculty Requirement
Only Active faculty shall be available for Reviewer assignment.

### BR-144 — Reviewer Independence
The assigned Reviewer shall not be the Mentor of the same Batch.

---

# 21. Review Publication Rules

### BR-145 — Readiness Validation
A review shall not be published until mandatory review configuration is complete.

### BR-146 — Required Publication Readiness
Publication readiness shall include at least:

- Mentor
- Reviewer
- venue
- date/time
- valid rubric
- required document configuration

### BR-147 — Combined Publication
Review schedule and rubric shall be published together.

---

# 22. Review Document Rules

### BR-148 — Review-Level Document Checklist
Mandatory review documents shall be defined at review level.

### BR-149 — Missing Document Warning
Missing required review documents shall create a warning but shall not block evaluation.

### BR-150 — Review File Replacement
Students may replace review files after upload.

### BR-151 — Review File Versioning
Previous review-file versions shall be retained.

### BR-152 — Evaluation File Traceability
An evaluation shall be linked to the exact file version available when that evaluation was submitted.

---

# 23. Rubric Rules

### BR-153 — Head Controls Rubrics
The Head of Projects shall configure rubrics.

### BR-154 — Common or Separate Evaluator Rubrics
A review may use either:

- one common rubric for Mentor and Reviewer; or
- separate Mentor and Reviewer rubrics

### BR-155 — Rubric Criterion Type
Each rubric criterion shall be either:

- Group-level
- Individual-level

### BR-156 — Maximum Marks
Each criterion shall have maximum marks.

### BR-157 — Zero Maximum Allowed
A criterion may have maximum marks equal to zero.

### BR-158 — Whole Number Marks
Marks shall use whole numbers only.

### BR-159 — Negative Marks Prohibited
Negative marks shall not be allowed.

### BR-160 — Decimal Marks Prohibited
Decimal marks shall not be allowed.

### BR-161 — Maximum Marks Validation
Entered marks shall not exceed the criterion maximum.

### BR-162 — N/A Not Supported
N/A shall not be used for rubric marks.

### BR-163 — Required Criterion Marks
Every applicable criterion shall require a mark before submission.

### BR-164 — Overall Remarks
Overall evaluator remarks may be optional.

---

# 24. Group and Individual Evaluation Rules

### BR-165 — Group Marks
Group-level marks shall apply equally to all members of the Batch.

### BR-166 — Individual Marks
Individual-level marks shall be entered separately for each student.

### BR-167 — Absence Marking
An absent student's individual criteria shall be marked **AB**.

### BR-168 — Group Marks for Absent Student
An absent student shall still receive applicable group-level marks.

### BR-169 — AB Not Zero
AB shall not be automatically converted to zero.

### BR-170 — Absent Student Total
An absent student's overall total shall consist of available group-level marks.

---

# 25. Evaluation Draft and Submission Rules

### BR-171 — Draft Evaluations
Mentor and Reviewer evaluations may be saved as partial drafts.

### BR-172 — Auto-Save
Evaluation drafts shall auto-save while marks are being entered.

### BR-173 — Submission Validation
Before submission, the system shall validate missing required criteria and required student evaluations.

### BR-174 — Automatic Totals
Evaluation totals shall be calculated automatically.

### BR-175 — Submitted Evaluation Lock
A submitted evaluation shall become locked.

### BR-176 — Reopen Permission
The Head of Projects may reopen a locked evaluation for correction.

### BR-177 — Evaluator Own Correction
The concerned evaluator shall correct and resubmit the reopened evaluation.

### BR-178 — Head Mark Editing Restriction
The Head shall not directly edit Mentor or Reviewer marks under normal academic workflow.

### BR-179 — Admin Override
Admin retains Super User capability.

### BR-180 — Evaluation Audit
Important reopened-evaluation changes shall be auditable.

---

# 26. Evaluator Replacement Rules

### BR-181 — Draft Inheritance
A replacement Mentor or Reviewer may inherit an existing evaluation draft.

### BR-182 — Draft Editing by Replacement
The replacement evaluator may modify inherited draft marks.

### BR-183 — Draft Origin Tracking
The system shall retain the original draft creator and final submitter.

---

# 27. Evaluation Visibility Rules

### BR-184 — Reviewer Cannot See Mentor Marks
Reviewer shall not see Mentor marks before submission or after submitting their own evaluation.

### BR-185 — Mentor Can See Reviewer Marks
Mentor may view Reviewer's submitted marks and remarks.

### BR-186 — Head Visibility
Head of Projects may view both Mentor and Reviewer evaluations.

### BR-187 — Admin Visibility
Admin may view both evaluations.

### BR-188 — Student Result Restriction
Students shall not see Mentor or Reviewer marks before official result release.

### BR-189 — Same-Section Mentor Read-Only Visibility
Mentors assigned to the same Section may view submitted evaluation information for other Batches in that Section as read-only.

---

# 28. Evaluation Deadline Rules

### BR-190 — Evaluation Deadline
Each review shall have an evaluation-submission deadline.

### BR-191 — Submission After Review Date
Evaluations may be submitted after the actual review date if the deadline has not passed.

### BR-192 — Deadline Lock
Evaluation submission shall be blocked after the deadline.

### BR-193 — Review Reopening
The Head may reopen the review and set a new deadline for pending evaluations.

### BR-194 — Pending Evaluation Visibility
The Head dashboard shall show pending evaluations.

---

# 29. Milestone/TRL Challenge Rules

### BR-195 — Reviewer Initiates Challenge
Only the Reviewer shall explicitly raise a Milestone/TRL challenge.

### BR-196 — Combined Proposal
A challenge shall contain both:

- proposed Milestone
- proposed TRL

### BR-197 — Combined Resolution
Milestone and TRL shall be resolved as one combined pair.

### BR-198 — Unresolved Status
Once raised, challenge status shall become **Unresolved**.

### BR-199 — Mentor Values Remain Until Challenge
Before a challenge is raised, Mentor values remain effective.

### BR-200 — Proposal Revision
Mentor and Reviewer may revise their proposed value pair while the issue is unresolved.

### BR-201 — Mutual Proposal Visibility
Mentor and Reviewer may see each other's current proposals.

### BR-202 — Automatic Resolution
The issue shall become Resolved automatically when both proposed value pairs match.

### BR-203 — Resolution Lock
Once resolved, the agreed Milestone/TRL pair shall be locked for that review.

### BR-204 — Later Review Independence
A later review may establish different Milestone/TRL values.

### BR-205 — Student Proposal Privacy
Students shall not see active Mentor/Reviewer proposals.

### BR-206 — Student Unresolved Indicator
Students shall see only an Unresolved indicator while the issue is open.

### BR-207 — Final Value Visibility
After resolution, students may see the final agreed values.

### BR-208 — Ranking Penalty During Dispute
While a challenge is unresolved:

- Milestone ranking contribution = 0
- TRL ranking contribution = 0

### BR-209 — Head Cannot Decide Value
The Head shall not directly choose the final Milestone or TRL value.

### BR-210 — Resolution Deadline
The Head may set or extend a resolution deadline.

### BR-211 — Automatic Reminder
The system shall send a reminder one day before the resolution deadline.

### BR-212 — Manual Reminder
The Head may manually remind Mentor and Reviewer.

---

# 30. Result Release Rules

### BR-213 — Section-Wise Release
Review results shall be released Section-wise.

### BR-214 — Independent Section Release
Different Sections may release results at different times.

### BR-215 — Evaluation Completion Requirement
Result release shall be blocked if required Mentor/Reviewer evaluations are incomplete.

### BR-216 — Dispute Blocking
An unresolved Milestone/TRL issue shall block result release for the affected Section.

### BR-217 — Local Blocking
An unresolved issue in one Section shall not block another ready Section.

### BR-218 — Student Visibility After Release
Students may view Mentor and Reviewer marks only after release.

### BR-219 — Rubric-Wise Result
Students shall be able to view rubric-wise released marks.

### BR-220 — Student PDF Result
Students may download or print released review results as PDF.

---

# 31. Ranking Rules

### BR-221 — Semester-Specific Ranking
Rankings shall be calculated separately for each semester project.

### BR-222 — No Combined Academic-Year Ranking
Semester I and Semester II rankings shall not be combined.

### BR-223 — Review-Wise Ranking
Each review shall support Student and Batch rankings.

### BR-224 — Final Ranking
Each semester shall support final Student and Batch rankings.

### BR-225 — Partial Ranking
Ranking may appear before all Sections release results.

### BR-226 — Released Sections Only
Only released Sections shall participate in current ranking calculations.

### BR-227 — Automatic Ranking Recalculation
Ranking shall recalculate automatically as additional Sections release results.

### BR-228 — No Provisional Label
Partial ranking does not require the label Provisional.

### BR-229 — Ranking Components
Final ranking shall use:

- Review Marks
- TRL
- Milestone Progress

### BR-230 — Ranking Weightage
The Head shall configure the three final-ranking component weightages.

### BR-231 — Ranking Weight Total
The three component weightages must total 100%.

### BR-232 — Review Combination Formula
The internal formula for combining a variable number of reviews shall remain configurable/finalised separately.

### BR-233 — TRL Ranking Formula
TRL contribution shall use progressive linear scoring from TRL 1 to TRL 9.

### BR-234 — Milestone Ranking Formula
Milestone contribution shall depend on milestone completion.

### BR-235 — Project Hours Excluded
Project-hour progress logs shall not affect ranking.

### BR-236 — Whole Number Final Score
Displayed final ranking score shall be a whole number using normal rounding.

### BR-237 — Ranking Uses Rounded Score
Ranking shall use the rounded displayed score.

### BR-238 — Student Tie Break
Student ties shall first be resolved using higher individual-component marks.

### BR-239 — Student Equal Rank
If Student score and individual-component marks remain equal, the students receive the same rank.

### BR-240 — Batch Score
Batch score shall be based on the average total score of Batch members.

### BR-241 — Absent Student in Batch Average
An absent student's available group-only total shall still participate in Batch average.

### BR-242 — Batch Tie Break
Batch ties shall first be resolved using higher group-level rubric marks.

### BR-243 — Batch Equal Rank
If Batch score and group-level rubric marks remain equal, the Batches receive the same rank.

### BR-244 — Dense Ranking
Student and Batch rankings shall use dense ranking:

**1, 1, 2, 3, ...**

### BR-245 — Ranking Formula Visibility
Ranking formula and weightages shall be visible only to Head of Projects and Admin.

### BR-246 — Ranking Search
Ranking may be searched by Roll Number, Student Name and Batch Number.

### BR-247 — Ranking Filters
Ranking may be filtered by Year, Branch, Section and Semester without altering the underlying overall semester rank.

### BR-248 — Ranking Export
Only Head of Projects and Admin shall export standalone ranking data (full ranking tables, formulas, and student rankings) to Excel/PDF. As a scoped exception under the Project Reports catalogue (`project-reports-plan.md`), Mentor, Reviewer, Head of Projects, Admin and HoD may view and export the **Batch Rank** field inside **Project Profile** strictly for the projects in their active role's permitted scope; this grants no access to the standalone Rankings page or ranking formula.

---

# 32. Final Submission Rules

### BR-249 — Final Submission Eligibility
Final submission shall open only after the final configured review result has been released.

### BR-250 — Final Submission Checklist
The Head shall define a final-submission checklist separately for each semester.

### BR-251 — Final Submission Deadline
Each semester shall have its own final-submission deadline.

### BR-252 — Late Final Submission
Late final submission shall be allowed and marked Late.

### BR-253 — Mentor Approval of Late Submission
A late final submission shall not require Head approval before Mentor approval.

### BR-254 — Return for Correction
Mentor may return final submission for correction.

### BR-255 — Latest Final Version Only
Only the latest final-submission version needs to be retained before approval.

### BR-256 — Final Approval
Mentor approval shall mark the project Completed.

### BR-257 — Final File Lock
Approved final files shall become permanently locked.

### BR-258 — Completion Lock
After final approval, the following shall be locked:

- Project title/objectives/scope
- TRL
- Milestones
- Final files

### BR-259 — Ranking Freeze
Student and Batch final rankings shall freeze when the Mentor approves final submission.

### BR-260 — Completion Block During Dispute
Final project completion shall be blocked while a Milestone/TRL issue remains unresolved.

---

# 33. Semester Transition Rules

### BR-261 — Semester I Completion Check
Semester II activation shall require:

- all Semester I Batches completed
- all Semester I review results released
- all Semester I Milestone/TRL disputes resolved

### BR-262 — Semester II Configuration Timing
Semester II need not be configured in advance while Semester I is active.

### BR-263 — No Separate Semester II Draft Requirement
A separate Semester II Draft status is not required.

### BR-264 — Eligible Student Carry-Forward
Semester II shall normally carry forward eligible active students.

### BR-265 — Student Eligibility Changes
Admin may exclude ineligible students and add newly eligible students for Semester II.

### BR-266 — New Student History
A student newly participating in Semester II shall not inherit Semester I project marks or ranking history.

### BR-267 — Mentor Carry-Forward
Mentor assignments normally carry forward but may be changed before Semester II Batch formation.

### BR-268 — Reviewer Carry-Forward
Reviewer assignment patterns may normally carry forward but may be changed.

### BR-269 — Venue Carry-Forward
Venues may be reused but may also be changed.

### BR-270 — Review Structure Copy
Semester II may copy a previous review structure while allowing dates, times, venues, Reviewer assignments and other configuration to change.

---

# 34. Academic-Year Archive Rules

### BR-271 — Manual Archive
Academic-year archiving shall be initiated manually by the Head of Projects.

### BR-272 — Archive Prerequisites
Academic-year archive shall be blocked until:

- Semester I completed
- Semester II completed
- all projects completed
- all review results released
- all Milestone/TRL disputes resolved

### BR-273 — Archive Read-Only State
Archived academic records shall be read-only.

### BR-274 — Archived Access
Head of Projects and Admin shall retain authorised access to archived academic years.

### BR-275 — Unarchive
The Head may unarchive an academic year if required.

---

# 35. Navigation and Search Rules

### BR-276 — Main Navigation Hierarchy
The system shall support:

**Academic Year → Semester → Year → Branch → Section → Batch**

### BR-277 — Semester Selector
The selector shall allow authorised access to Semester I and Semester II under each academic year.

### BR-278 — Archived Year Visibility
Head of Projects and Admin may access archived academic years through the selector.

### BR-279 — Student Search Scope
Students shall be restricted to their own authorised Batch/project context.

### BR-280 — Reviewer Search Scope
Reviewers shall be restricted to assigned Batches.

### BR-281 — Mentor Search Scope
Mentors shall primarily manage their own Batches and may view permitted same-Section Batch information.

### BR-282 — Head/Admin Search Scope
Head of Projects and Admin may search across broader authorised records.

---

# 36. File Rules

### BR-283 — General File Replacement
Permitted project/review files may be replaced.

### BR-284 — Review Version Retention
Review file version history shall be retained.

### BR-285 — Upload Metadata
Each uploaded file shall record:

- uploader
- upload timestamp

### BR-286 — Download Tracking
Download tracking is not required.

### BR-287 — File Type Restriction
The application shall not impose special file-type restrictions by default. The Head may limit the formats accepted for a milestone deliverable. A blank format list means every type is accepted.

### BR-288 — File Size Restriction
File size shall be governed by server/storage capability. Milestone deliverables default to 20 MB per file. The Head may set a lower semester limit or a lower limit on one item, within the server limit.

### BR-333 — Submitted Documents and Previews
The project Overview lists the documents a Batch has submitted for milestones, reviews and final submission, limited to those the viewer may open. Drafts are never listed, and final files are hidden while a final submission is returned. Each milestone document shows the Mentor's decision on its latest version. A document opens inside the system; Word, PowerPoint and Excel files are shown as a PDF copy made on the college server. A preview needs the same permission as a download, and the original file is never changed.

### BR-334 — Next Step on the Project Overview
The Overview shows one next step, only to a person who can act on it. A Batch's student sees returned work first with the Mentor's reason, then work ready to submit, then the unfinished problem definition. The Mentor sees whichever problem definition or milestone submission has waited longest; an Admin sees a waiting problem definition. Everyone else sees no next step.

---

# 37. Notification Rules

### BR-289 — Notification Channel
Notifications shall be in-app only.

### BR-290 — Notification Events
Notifications may cover:

- review publication
- schedule changes
- review cancellation
- returned corrections
- result release
- unresolved issues
- deadlines
- archive eligibility

### BR-291 — Notification Read State
Opening a notification shall mark it as read.

### BR-292 — Notification Clearing
Users may clear/delete personal notifications.

### BR-293 — Unread Count
The system shall display an unread notification count.

### BR-335 — Reminding Mentors
Admin and the Head may remind Mentors of the decisions that wait for them. Admin's reminder puts everything that waits for a Mentor into one notice. It leaves out Mentors who have never signed in, because they cannot see it. Nobody is reminded of the same task twice within 24 hours, whoever sends it.

---

# 38. Announcement Rules

### BR-294 — Announcement Publisher
The Head of Projects may publish announcements.

### BR-295 — Announcement Audience
Announcements may target:

- all users
- Branches
- Sections
- Mentor groups
- Reviewer groups

### BR-296 — Announcement Attachments
Announcements may contain attachments.

### BR-297 — Announcement Replies
Users shall not be able to reply to announcements.

### BR-298 — Announcement Expiry
Announcement expiry is not required.

### BR-299 — Announcement Maintenance
The Head may edit or delete announcements.

### BR-300 — Unread Announcement Indicator
Unread announcements shall be indicated.

---

# 39. Audit Rules

### BR-301 — Major Action Audit
The system shall maintain audit records for major academic and administrative actions.

### BR-302 — Login Audit Not Required
Routine login/logout events need not be part of the major-action audit. Refused sign-ins are recorded (BR-336).

### BR-303 — Admin Audit Access
Admin shall have access to audit information.

### BR-304 — Super User Audit
Important Admin Super User actions should be auditable where appropriate.

### BR-336 — Refused Sign-ins
When the sign-in of an active account is refused, the audit log keeps who it was and why, at most once a day until that person signs in. What was typed is never kept, and a Login ID that matches no active account is not recorded. Admin sees who was refused in the last 7 days and has not signed in since.

### BR-337 — Page Errors
A page that fails is recorded with its address, the kind of error and the place in the code, at most once an hour for the same failure. The error's message is left out, because it can contain personal details.

---

# 40. Reporting and Backup Rules

### BR-305 — Export Formats
Head of Projects and Admin may export authorised general report data (`report.export`) to:

- Excel
- PDF

Under the scoped **Project Reports** catalogue (`project-reports-plan.md`), Mentor and Reviewer may export their 3 common reports (Project Profile, Technology Readiness, Achievements), and Head of Projects, Admin and HoD may export all 10 reports (3 common + 4 performance + 3 analysis), to Excel and Print/PDF strictly within their active role's permitted project scope. Students receive no new export access.

### BR-306 — Export Content
General exports (`report.export`) may include:

- project data
- review marks
- progress logs
- final results
- rankings

Scoped Project Reports exports include the columns defined in `project-reports-plan.md` (including overall Batch Rank in Project Profile for all five authorised roles, verified project-linked achievement counts only, and released student marks averaged per permitted student in the four performance reports).

### BR-307 — Manual Backup
Manual full system-data export/backup shall be supported.

### BR-308 — Automatic Backup
Automatic backup is not required in the initial version.

### BR-309 — Restore
Admin may restore a full backup from the Backups page, after typing its name and their password. It replaces all data and uploaded files. The current data is backed up first, everyone else is kept out while it runs, everyone is signed out afterwards, and the restore is audited. A restore that fails keeps the current data.

---

# 41. Technical Rules

### BR-310 — Web-Based System
The system shall be web based.

### BR-311 — Responsive Design
The system shall support desktop, tablet and mobile browsers.

### BR-312 — Local Hosting
The system shall be hosted on a local college server.

### BR-313 — Network Restriction
Normal access shall be limited to authorised college LAN/Wi-Fi.

### BR-314 — Public Internet Access
Public internet access is not required.

### BR-315 — Concurrent Usage
The initial design shall support approximately 100 concurrent users.

---

# 42. Configurable Rather Than Fixed

The following are configuration values and shall not be hard-coded as fixed business rules:

- exact milestone count and names
- milestone deadlines
- exact number of reviews
- rubric criteria
- Mentor/Reviewer scoring weightages
- review-score combination formula
- review-document checklist
- final-submission checklist
- review dates
- review times
- review venues
- Reviewer assignments
- evaluation deadlines
- expected TRL targets
- final ranking component percentages

---

# 43. Status

This Business Rules Catalogue is aligned with the current approved SRS and Use Case Specification and may be used as the rule baseline for:

- ER/domain modelling
- database constraints
- API validation
- UI validation
- workflow implementation
- test-case preparation

---

# 44. Head of Department Rules

Added for the Head of Department role (see `head-of-department-plan.md`). BR-305 and BR-306 still apply to Admin and the Head of Projects. An HoD exports only under BR-323. BR-321 and BR-323 were revised on 17 December 2026 for the Sections pages (`docs/superpowers/specs/2026-12-17-hod-sections-design.md`).

### BR-316 — Monitoring Only
A Head of Department (HoD) monitors progress and contacts Mentors outside the system. An HoD cannot edit projects, approve, assign, schedule, evaluate, release results or send in-app reminders. The Head of Projects keeps every existing approval power.

### BR-317 — Dedicated Login
An HoD uses a dedicated login linked to exactly one active faculty member. The same person uses a separate login for Mentor or Reviewer duties. An HoD login holds no other role and can never become the Head of Projects. A former HoD's credentials are never transferred to a successor. Returning a faculty member to Active does not by itself enable that login. Admin may enable the same login and confirm its branches. The login is never copied to another person, and a second login is not created.

### BR-318 — Appointment and Passwords
Admin or the Head of Projects appoints an HoD and issues the initial password. The first sign-in forces a password change. Only Admin resets a password after that.

### BR-319 — Branch Ownership
An HoD may hold one or more branches, including branches from different departments. Each branch has at most one current HoD. A new branch starts unassigned. A faculty member's home department never grants access. A handover shows the current HoD and needs explicit confirmation. A handover is saved as one change. A confirmation made from an outdated view is rejected. The actor and the old and new assignments are audited, never passwords.

### BR-320 — Access Window
An HoD sees the active and completed semesters of the active academic year only. Semesters being set up, draft years and archived years are excluded. Access needs an enabled account, an active faculty record and at least one assigned branch. A branch removed by a handover is no longer visible, even through saved links, open sessions or report requests.

### BR-321 — Shared Prime Batches
A Prime Batch is visible when at least one of its members belongs to a selected branch. A Prime Section shows on its own line under its Year and counts only those Batches. Student rows on the Section page, in search and in exports are limited to the assigned and selected branches, and exports of a Prime Section say so. The project page of a shared Prime Batch shows all its members. Membership is recalculated after student transfers.

### BR-322 — Needs Attention
A Batch needs attention when it is:

- **blocked**: an unresolved milestone/TRL issue, or suspended submissions;
- **overdue student submission**: required work is late under the effective deadline;
- **overdue Mentor evaluation**: a Mentor evaluation is late under the review, session and reopening rules (a Reviewer's delay never counts against the Mentor);
- **awaiting Mentor decision**: at three active days of waiting, paused time excluded, restarting on resubmission.

All applicable reasons are shown on one row. A submission awaiting the Mentor is never missing student work. The three-day threshold applies only to HoD pages. The Head of Projects' seven-day follow-up and existing reminders are unchanged.

### BR-323 — HoD Visibility and Reports
An HoD lands on the Sections of their branches, by Year, each with the number of its Batches needing attention. A Section shows its Mentors with contacts, their Batches with status or attention reasons, and each Batch's students with names, roll numbers and attendance. Attendance is present out of recorded project hours in the selected semester. Withdrawn entries are excluded. No records is distinct from zero attendance, and below 75% is marked.

An HoD also opens the project page of any visible Batch, read-only: every tab, submitted files, progress notes, discussions and released marks, the Mentor's included. Drafts not yet sent, unreleased marks and rankings are never shown. Nothing an HoD does there changes the project.

The home page has one Excel of every visible Batch. The Section page has Excel and a printable page, which can be saved as PDF, one row per student. The Mentors tab has no export, and the project page offers an HoD only what it offers any viewer: the printable released marks. Under the Project Reports catalogue (`project-reports-plan.md`), an HoD may also view and export the 10 scoped Project Reports (including the Batch Rank field in Project Profile for permitted projects only, with no access to the standalone ranking list or formula). Each report states its academic year, semester, scope, filters and branches, and matches the screen. Access is checked again for each report. Each export is audited with actor, time, report, format, scope and row count. HoDs never receive the general report permission (`report.export`). Copies already downloaded or printed remain with the recipient.

---

# 45. Problem Definition Document Rules

Added for the problem definition page (see `problem-definition-page-plan.md`). They refine BR-78 to BR-83.

### BR-324 — Shared Draft
Every member of the Batch writes the same draft. Changes save as they are made. When two members change the same section at once, both texts are kept until a member chooses one. The Mentor sees a draft only once it is sent.

### BR-325 — Sending and Withdrawal
Only the Batch Leader sends the draft, once the title, description and objectives are written and no competing text waits. While a version waits for the Mentor, nobody edits the draft. The Leader may withdraw a waiting version: it becomes the editable draft again and the withdrawal records who withdrew. A Batch without a Leader keeps writing, and the Mentor is asked to choose one.

### BR-326 — One Decision per Version
The Mentor approves or returns a sent version as a whole, with one optional overall comment. The Mentor may edit the text before approving and sees the exact final text before it becomes official. Returning brings the sent text back as the draft with the comment. While a version waits, the Mentor cannot edit the approved definition directly.

### BR-327 — Approved Text During a Revision
The approved definition stays official while the Batch revises it. If the Mentor edits the approved definition meanwhile, the Batch sees the difference before the Leader sends.

### BR-328 — Earlier Field Proposals
Field-by-field proposals still waiting when whole-document review starts become one sent version per Batch. Competing values for the same field are kept for the Mentor to choose. Decided field proposals stay in the history.

---

# 46. Emergency Lockdown Rules

Agreed on 22 December 2026. See `docs/adr/0002-emergency-lockdown.md`.

### BR-329 — Emergency Lockdown
One designated Admin may lock the system with their password and a separate emergency passphrase. Until that Admin unlocks it with both, every other account, other Admins included, is signed out and refused with the usual sign-in failure message, ordinary database connections are ended and blocked, and background jobs stop. A restart does not end the lock.

### BR-330 — Work During a Lockdown
The designated Admin keeps full access except restoring a backup. Deadlines do not move.

### BR-331 — Designated Admin
The first Admin to set the passphrase is the designated Admin and may hand this over to another Admin while the system is unlocked. Their account signs in only at the secure (https) address on the college network, and cannot be deactivated while designated. A forgotten passphrase cannot be reset, and a password reset does not change it. Five wrong tries stop the passphrase step for 15 minutes.

### BR-332 — Unreadable Lock State
If the server cannot read whether it is locked, the system opens, and it locks again when the state can be read. Both are audited, as are setting up, locking, unlocking, refused sign-ins, wrong passphrases and hand-overs.

---

# 47. Saved Project Rules

Agreed on 23 December 2026. See `docs/superpowers/specs/2026-12-23-saved-projects-design.md`.

### BR-338 — Bookmarks
Any signed-in user but the Chairman may bookmark a project they can see in a list or open. A bookmark and its note, up to 1,000 characters, are private: nobody else sees them, Admin included. Removing a bookmark that has a note asks first.

### BR-339 — Following
A user may follow a project they can open. Followers are told in the app, as each event happens, about the kinds of update they chose. Milestone approvals, TRL changes, verified achievements and project completion are on by default; each user may change the defaults or one project's choice. A follower is told only what they may open at that moment, never about their own action, and not twice when they are already told for another reason.

### BR-340 — Shortlists
Admin, Head of Projects, HoDs, the Principal, Mentors and Reviewers may create named shortlists with a remark on each project. Only the creator changes a shortlist, its sharing or its remarks. It is private until the creator shares it with the institution's staff, one department or selected people. Only the Head of Projects can select the Chairman (BR-346). Students see it only when the creator turns that on, and then see every remark.

### BR-341 — Saved Entries Give No Access
Saving, following or receiving a shortlist opens nothing. A saved project the user can no longer open keeps its title line without a link. An HoD sees only projects of their branches in any shortlist, with a count of the rest.

### BR-342 — Audit of Shortlists
Creating, sharing and deleting a shortlist are audited with who can see it, never with its name or remarks. Bookmarks, notes and following are not audited.

---

# 48. Principal and Chairman Rules

Agreed on 25 December 2026. See `docs/superpowers/specs/2026-12-25-principal-chairman-design.md`.

### BR-343 — One Principal, One Chairman
Each of the two roles has one holder at a time, on a login of its own. That login holds no other role and needs no faculty record, so the Chairman may be from outside the institution. Only Admin gives the role. Giving it to the next person switches the earlier login off and ends its sessions at once. Admin may also end a login before the next person is known. The first sign-in forces a password change. Giving and ending are audited, never the password.

### BR-344 — Wrong Passwords
Five wrong passwords in a row stop the Principal's or the Chairman's login for 15 minutes, and until then the right password is refused too. Signing in, or a password reset by Admin, starts the count again. Every wrong password for these two logins is audited.

### BR-345 — Principal
The Principal reads what an HoD reads (BR-320 to BR-323), for every active branch at once, and changes nothing in a project. The first page gives the number of Batches that need attention, lists the branches with the most first, each with its HoD's name and phone number, and compares the progress and results of all branches in one grid. The Principal also has Projects (every project of a semester, to search and filter), Rankings, Project Titles, Reports (BR-347), Saved Projects, announcements to everyone, Help and Feedback. A project opens on one page with all that BR-346 names, from its title in any of these lists.

Everything is on screen only: no Excel and no printable page. Marks are shown only once released. The Principal has no Questions, Updates or Ask, and does not register events. The access window is the HoD's: the active academic year.

### BR-346 — Chairman
The Chairman opens three pages about the active academic year's projects, Reports (BR-347), the files of those projects, their own profile and password, and nothing else: every other address is refused, pages added later included. The three pages are Student projects (the first page), Projects (every project of a semester, to search and filter) and one page for each project. The Head of Projects, the Principal and Admin may open them too.

Of a project the Chairman sees what the Principal sees (BR-345), with or without a title, and changes nothing. The rules for everybody hold: marks only once released, a Batch's unsent draft for the Batch alone, evaluators' overall remarks not for the Principal and so not for the Chairman. The first page names nobody but the Principal, with the phone number. The Chairman receives no notifications or announcements.

A project's page shows its branch, Year, Section and Batch; its achievements with their proofs; its pictures; the whole brief with its versions; the team with roll numbers, phone numbers, emails and Project Hours attended; its field, type, industry partner, technologies, keywords, TRL, Batch room, demo and repository links where these are known; every milestone and the final submission with dates, documents and the Mentor's reasons; every review with session, Reviewer, documents and released marks; every Project Hour with the Mentor's advice, attendance and comments; the last Milestone/TRL issue; the Workspace with its to-dos, work, questions and earlier versions; and the discussion.

How the figures are counted:

- **Achievements**: the academic year's verified patents, papers, and competitions won or runner-up. Industry-sponsored projects are counted by project type.
- **Progress in 30 days**: a milestone approved in the last 30 days, or the project is completed.
- **Branches**: a Prime Batch counts once for the institution, and once in each branch its students are from.
- **Projects for visitors**: the shortlists the Head of Projects shares with the Chairman by name, the latest chosen first. The Head's remark stands on the project's own page, for the Head and the Chairman. Until there is one, the six most advanced projects with a title stand there. When the Chairman changes, the next one sees the same shortlists.

### BR-347 — Reports for the Principal and the Chairman
Both read one data grid with every project of a semester, for every active branch, in place of the 10 Project Reports the other roles have. It has no categories. Each project has its branch, Year, Section, Batch, Mentor, TRL and the day it last changed, milestones, verified achievements, Batch Rank and status. A title opens the project, which leads back to the grid.

The grid can be sorted by any column, searched by title or Mentor, and filtered by semester, branch, Year and field. It is on screen only.

### BR-348 — Project Workspace
Each project has a Workspace with sections such as Architecture. Each task belongs to one section. The Head of Projects defines shared sections for the semester. The Mentor may add sections and questions for their own Batch and reuse a section from another of their Batches. A section may be linked to a milestone. The Workspace never changes a milestone's approval, an evaluation or a ranking.

Only the Batch's Mentor can close or reopen a section for that Batch. Closed sections appear below active sections with a checkmark. They stay editable. Completing or adding a task leaves the section's status unchanged.

A section has a box for the answer to each of its guiding questions, one for other notes, and files. Every member of the Batch may write, with text, files and links. What they write is visible at once to everyone who may read the Batch's discussion. Every change of a section is kept with its author and time (BR-359).

### BR-349 — Questions to the Mentor
A member may ask the Mentor, about a section or not. A question notifies the Mentor and stays in the Mentor's tasks until the Mentor replies to it, in the Workspace or in the Project Hour. Several questions can be open at once. The Mentor may also comment on work and on a section. A reply or a comment notifies the Batch. Work, finished to-dos and saved sections send no notification.

### BR-350 — Shared Sections in a New Semester
Copying the settings of a semester or an academic year may include its shared sections with their questions, never a Batch's own sections or content.

### BR-351 — To-Dos
Whoever adds a to-do chooses whether it is for the Batch or for each student. Any member may submit for the Batch. For an individual task, each current member submits their part and the list shows who is missing. A student joining after completion does not reopen the task.

For a Mentor's task, students must submit a note, link, file or existing Workspace file or note. The submission keeps its own copy. Once all required parts are in, the task shows *Waiting for mentor*. Only the assigned Mentor can confirm the task. One decision covers the Batch. The Batch's own tasks can be finished without evidence or Mentor confirmation.

### BR-352 — Undoing and Reopening
A student may withdraw their own submission before confirmation or the next saved Project Hour, whichever comes first. The Mentor can choose *Needs changes* with feedback and, for an individual task, select the parts to revise. The same task reopens in both places. Earlier work and the other students' submissions stay available. The Mentor may also reopen a completed task.

### BR-353 — Whose To-Do
The Mentor's to-dos are the next actions of the Project Hours and those the Mentor adds in between. The Batch may add its own. Only the Mentor removes the Mentor's, and only the Batch removes the Batch's.

### BR-354 — Correcting Work
A student may correct or remove their own note or question until a Project Hour takes it up or the Mentor replies to it. From then on it is part of the record.

### BR-355 — Read by the Mentor
Everyone who reads the Workspace sees up to where the Mentor has read, and when. The Mentor marks the work as read or saves a Project Hour; an entry the Mentor replied to counts as read too. A new Mentor starts with the work since the last Project Hour.

### BR-356 — Suggesting and Removing a Section
A member may suggest a section. The Mentor is notified and adds it with one click or dismisses it; until then the student may take it back.

The Head of Projects removes a shared section, the Mentor one of their own Batch. A Batch that wrote in it keeps it and may go on writing; for every other Batch it is gone. A removed question stays the same way for a Batch that answered it, and a reworded one keeps its answers. A section or question that is added again under the same name comes back with what was written in it.

### BR-357 — Project Hour Filled from the Workspace
Project Hour shows tasks awaiting review first, with each student's work under the task. Other updates appear by student. The Mentor can answer open questions and check attendance. The editable report lists completed tasks, notes and section changes under Work completed, open tasks with missing names or review status under Pending work, and unanswered questions under Issues/blockers. A quiet week does not repeat past accomplishments. Missing submissions do not prevent saving a meeting.

The Mentor chooses a section for each new task. When the Mentor saves, the task appears in that section, review decisions take effect and existing open tasks carry forward without duplication. A saved entry shows the files and links that came with its work.

### BR-358 — Correcting and Withdrawing a Filled Entry
Correcting an entry changes the to-dos it gave. One that has work in it stays, for the Batch or for each student as it was. Withdrawing an entry leaves its work to the next Project Hour, opens the to-dos it closed and removes those it gave, unless they have work in them.

### BR-359 — Writing in a Section at the Same Time
The boxes of a section save by themselves, and members may write in different boxes at once. If two change the same box, the text saved first stays in it, the second is kept beside it, and any member chooses between the two. Until then everyone outside the Batch reads the first.

What one member changes in a section without a break of ten minutes is one entry: what was added and removed in each box, and which files came and went. Once the Mentor has been shown an entry it no longer changes, and what follows is a new one. A file taken out of a section stays in the entry that brought it.

### BR-360 — New Work
A Mentor has one page with the new work of all their Batches, by Section, those with an open question first. New is what the Mentor has not read yet (BR-355), every question without an answer, and every suggested section. On that page the Mentor replies, marks a Batch's work as read, reopens a to-do and adds or dismisses a section. Below stand the Batches that have written nothing since their last Project Hour. Closed projects are not listed.

### BR-361 — Student Contributions
Each submission identifies the student who sent it. For individual tasks, the Mentor sees the submissions and missing names together under the task. The Mentor's evaluation sheet links to the Workspace once the Batch has posted work. These contributions do not change marks.

### BR-362 — Workspace Files in Milestones and Reviews
For a milestone or a review document, a student may choose a file from the Batch's Workspace instead of uploading one. The same checks apply, and the file is copied: changing or removing the entry it came from does not change what was handed in.
