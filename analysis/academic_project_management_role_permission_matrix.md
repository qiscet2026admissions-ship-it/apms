# Academic Project Management System
## Role and Permission Matrix

---

# 1. Purpose

The Role and Permission Matrix defines **who can view, create, edit, approve, release, export, or administer each part of the system**.

The roles are:

- Admin
- Head of Projects
- Mentor
- Reviewer
- Student
- Head of Department (read-only monitoring; see §49)
- Principal (reads every branch; see §51)
- Chairman (three pages of their own; see §51)

A faculty member may hold both **Mentor** and **Reviewer** roles simultaneously, but permission checks must still consider the specific Batch and Review assignment.

---

# 2. Permission Codes

| Code | Meaning |
|---|---|
| V | View |
| C | Create |
| E | Edit |
| D | Delete / Remove where allowed |
| A | Approve / Confirm |
| R | Release / Publish |
| X | Export |
| M | Manage / Full functional control |
| RO | Read Only |
| — | No Permission |

Permissions may also depend on:

- academic context
- Batch assignment
- Reviewer assignment
- current state
- ownership
- workflow rules

---

# 3. Super User Rule

Admin is a **Super User**.

Admin may access all modules and records when required.

However, normal operational screens should still follow the same business rules where possible.

Admin override actions should be:

- exceptional
- explicit
- auditable

Admin corrections are separate from those overrides. Admin can correct a Roll Number or Employee ID, an admission Branch, and a mistaken final status, and can enable a disabled Head of Department login for the same faculty member. In the active semester Admin can change one Batch's Mentor, name its Leader, and move a student across Sections without a second approval. Each correction shows the current and proposed values, requires a reason, is audited, and notifies the people affected without the reason. Existing Mentor approvals and existing Admin powers stay as they are. Once either Batch's session for a review has started, an Admin move leaves that review with the original Batch.

---

# 4. Global Permission Matrix

| Module | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| Authentication | M | V/E Own | V/E Own | V/E Own | V/E Own |
| User Management | M | V | — | — | — |
| Academic Master Data | M | V | RO | RO | RO |
| Academic Year | M | M | V | V | V |
| Semester Configuration | M | M | RO | RO | RO |
| Mentor Assignment | M | M | V Own | — | — |
| Batch Formation | M | V | M Assigned Section | RO Same Section | V Own |
| Project Definition | M | V | A/E Own Batch | V Assigned Batch | C/E Proposal Own Batch |
| Milestones | M | V | M Own Batch | V Assigned Batch | V Own Batch |
| TRL | M | V | M Own Batch | V/Challenge Assigned Batch | V Own Batch |
| Progress Logs | M | V | M Own Batch | RO Assigned Batch | V/Comment Own Batch |
| Project Discussion | M | RO | C/V Own Batch | — | C/V Own Batch |
| Review Configuration | M | M | V | V Assigned | V Published |
| Review Scheduling | M | M | V Own | V Assigned | V Own |
| Reviewer Assignment | M | M | V | — | — |
| Rubrics | M | M | V Applicable | V Applicable | V After Publish |
| Review Files | M | V | V Own Batch | V Assigned Batch | C/E Own Batch |
| Mentor Evaluation | M | V | M Own Batch | — | V After Release |
| Reviewer Evaluation | M | V | V Submitted Where Allowed | M Assigned Batch | V After Release |
| Milestone–TRL Challenge | M | Deadline Mgmt | Proposal/Accept | Raise/Proposal/Accept | Status Only |
| Result Release | M | M | V | V | V Released |
| Rankings | M | M | V | V | V |
| Final Submission | M | V | A/Return Own Batch | V | C/E Own Batch |
| Notifications | M | V Own | V Own | V Own | V Own |
| Announcements | M | M | V | V | V |
| Reports | M | M/X | Limited V | Limited V | — |
| Audit Log | M | — | — | — | — |
| Backup / Full Export | M | M if authorised | — | — | — |

---

# 5. Authentication Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| Login | ✓ | ✓ | ✓ | ✓ | ✓ |
| Logout | ✓ | ✓ | ✓ | ✓ | ✓ |
| Change Own Password | ✓ | ✓ | ✓ | ✓ | ✓ |
| Reset Another User Password | ✓ | — | — | — | — |
| Reset Student Password in Own Batch During the Active Semester | ✓ | — | ✓ (own Batch) | — | — |
| Force Password Change | ✓ | — | — | — | — |
| View Own Profile | ✓ | ✓ | ✓ | ✓ | ✓ |
| Edit Permitted Own Profile Fields | ✓ | ✓ | ✓ | ✓ | ✓ |
| Change Roll No / Employee ID | ✓ | — | — | — | — |

---

# 6. User Management Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| Create Student | ✓ | — | — | — | — |
| Create Faculty | ✓ | — | — | — | — |
| Bulk Import Users | ✓ | — | — | — | — |
| Edit Student Record | ✓ | — | — | — | — |
| Edit Faculty Record | ✓ | — | — | — | — |
| Activate / Deactivate User | ✓ | — | — | — | — |
| Change Student Status | ✓ | — | — | — | — |
| Change Faculty Status | ✓ | — | — | — | — |
| Assign User Roles | ✓ | — | — | — | — |
| Assign Head of Projects | ✓ | — | — | — | — |
| View User Directory | ✓ | Limited | Limited | Limited | Limited |

Faculty deactivation must be blocked until active academic duties are reassigned.

---

# 7. Academic Master Data Permissions

Covers:

- Department
- Programme
- Year
- Branch
- Section

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View | ✓ | ✓ | ✓ | ✓ | Context Only |
| Create | ✓ | — | — | — | — |
| Edit | ✓ | — | — | — | — |
| Deactivate | ✓ | — | — | — | — |

The term **Year** must be used throughout the interface and documentation.

---

# 8. Academic Year Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Active Academic Year | ✓ | ✓ | ✓ | ✓ | ✓ |
| View Archived Years | ✓ | ✓ | Limited | Limited | Own History Only |
| Create Academic Year | ✓ | ✓ | — | — | — |
| Edit Draft Academic Year | ✓ | ✓ | — | — | — |
| Copy Previous Configuration | ✓ | ✓ | — | — | — |
| Activate Academic Year | ✓ | ✓ | — | — | — |
| Archive Academic Year | ✓ | ✓ | — | — | — |
| Unarchive Academic Year | ✓ | ✓ | — | — | — |

Only one Academic Year may be Active at a time.

---

# 9. Semester Configuration Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Semester Configuration | ✓ | ✓ | ✓ | ✓ | Limited |
| Configure Milestones | ✓ | ✓ | — | — | — |
| Configure Review Count | ✓ | ✓ | — | — | — |
| Configure Rubrics | ✓ | ✓ | — | — | — |
| Configure Review Documents | ✓ | ✓ | — | — | — |
| Configure TRL Descriptions | ✓ | ✓ | — | — | — |
| Configure Final Checklist | ✓ | ✓ | — | — | — |
| Configure Ranking Weights | ✓ | ✓ | — | — | — |
| Activate Semester II | ✓ | ✓ | — | — | — |

---

# 10. Mentor Assignment Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Assignments | ✓ | ✓ | Own | Assigned Context | Own |
| Assign Mentor | ✓ | ✓ | — | — | — |
| Replace Mentor | ✓ | ✓ | — | — | — |
| Remove Mentor | ✓ | ✓ | — | — | — |

Only Active faculty may receive new assignments.

---

# 11. Batch Formation Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Eligible Students | ✓ | ✓ | Assigned Section | — | — |
| Create Batch | ✓ | — | Assigned Section | — | — |
| Edit Own Batch | ✓ | — | Own Batch | — | — |
| View Other Section Mentor Batches | ✓ | ✓ | RO Same Section | — | — |
| Assign Students | ✓ | — | Own Batch | — | — |
| Select Batch Leader | ✓ | — | Own Batch | — | — |
| Confirm Batch Formation | ✓ | — | Assigned Section | — | — |
| Reopen Before Review 1 | ✓ | — | Joint Mentor action | — | — |
| Modify After Review 1 Begins | Admin Override Only | — | — | — | — |

Students cannot self-select Batches.

---

# 12. Project Definition Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Current Problem | ✓ | ✓ | ✓ Own/Same Section RO | ✓ Assigned | ✓ Own |
| Define Initial Problem | ✓ | — | ✓ Own | — | Proposal Only |
| Edit Approved Problem Directly | ✓ | — | ✓ Own, not while a proposal waits | — | — |
| Write Shared Draft | ✓ | — | — | — | ✓ Own Batch |
| Send or Withdraw Proposal | ✓ | — | — | — | Batch Leader Only (BR-75) |
| Approve or Return Whole Proposal | ✓ | — | ✓ Own Mentor | — | — |
| Edit Proposal Before Approving | ✓ | — | ✓ Own Mentor | — | — |
| View Change History | ✓ | ✓ | ✓ Own, without draft edits | ✓ Assigned | ✓ Own, with draft edits |
| Change After Project Completion | Admin Exceptional Override | — | — | — | — |

---

# 13. Milestone Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Milestones | ✓ | ✓ | ✓ | ✓ Assigned | ✓ Own |
| View Deadlines | ✓ | ✓ | ✓ | ✓ | ✓ |
| Add/Edit Milestone Definition | ✓ | ✓ | — | — | — |
| Approve Milestone | ✓ | — | ✓ Own | — | — |
| Revoke Approval | ✓ | — | ✓ Own | — | — |
| Add Student Note | ✓ | — | — | — | ✓ Own |
| Grant Global Extension | ✓ | ✓ | — | — | — |
| Grant Batch Extension | ✓ | ✓ | — | — | — |
| Modify Locked Milestone | Admin Override | — | — | — | — |

---

# 14. TRL Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Current TRL | ✓ | ✓ | ✓ | ✓ Assigned | ✓ Own |
| Change TRL | ✓ | — | ✓ Own | — | — |
| Raise TRL Challenge | ✓ | — | — | ✓ Assigned | — |
| View Dispute Proposals | ✓ | ✓ | ✓ Involved | ✓ Involved | — |
| View Only Dispute Status | ✓ | ✓ | ✓ | ✓ | ✓ Own |
| Change TRL After Completion | Admin Exceptional Override | — | — | — | — |

---

# 15. Progress Log Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Progress Logs | ✓ | ✓ | ✓ Own | ✓ Assigned | ✓ Own |
| Create Progress Log | ✓ | — | ✓ Own | — | — |
| Edit Progress Log | ✓ | — | ✓ Own | — | — |
| Delete Progress Log | Admin Override | — | — | — | — |
| Add Comment | ✓ | — | ✓ Own | — | ✓ Own |
| Edit Own Comment | ✓ | — | ✓ Own | — | ✓ Own |
| Delete Own Comment | ✓ | — | ✓ Own | — | ✓ Own |
| Reply as Head | — | — | — | — | — |
| Reply as Reviewer | — | — | — | — | — |

Head and Reviewer have read-only access to progress comments.

---

# 16. Project Discussion Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View | ✓ | RO | ✓ Own | — | ✓ Own |
| Post | ✓ | — | ✓ Own | — | ✓ Own |
| Edit Post | — | — | — | — | — |
| Delete Post | Admin Exceptional Only | — | — | — | — |
| Post After Project Completion | — | — | — | — | — |

Discussion becomes read-only after completion.

## Project Workspace (BR-348 to BR-362)

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View the Workspace | RO | RO | ✓ Own | — | ✓ Own Batch |
| Close or reopen a section for one Batch | — | — | ✓ Own | — | — |
| New Work of All Own Batches | — | — | ✓ Own | — | — |
| Define and Remove Shared Sections | ✓ | ✓ | — | — | — |
| Add, Change and Remove One Batch's Sections and Questions | — | — | ✓ Own | — | — |
| Suggest a Section, Take Back One's Own Suggestion | — | — | — | — | ✓ Own Batch |
| Add or Dismiss a Suggested Section | — | — | ✓ Own | — | — |
| Write in a Section, Choose Between Two Texts | — | — | — | — | ✓ Own Batch |
| Add Work, Ask the Mentor | — | — | — | — | ✓ Own Batch |
| Correct or Remove an Entry | — | — | — | — | ✓ Own, until the Project Hour or a reply |
| Reply, Mark as Read | — | — | ✓ Own | — | — |
| Add a task to a section | — | — | ✓ Own | — | ✓ Own Batch |
| Submit work, withdraw one's own unconfirmed submission before the next Project Hour | — | — | — | — | ✓ Own Batch |
| Confirm a Mentor task or request changes | — | — | ✓ Own | — | — |
| Finish a task created by the Batch | ✓ In Project Hour | — | ✓ Own in Project Hour | — | ✓ Own Batch |
| Reopen a To-Do | — | — | ✓ Own | — | — |
| Remove a To-Do | — | — | ✓ The Mentor's | — | ✓ The Batch's |
| Hand In a Workspace File for a Milestone or Review | — | — | — | — | ✓ Own Batch |

HoDs (their branches), the Principal and the Chairman read it.

---

# 17. Review Configuration Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| Create Review | ✓ | ✓ | — | — | — |
| Configure Rubric | ✓ | ✓ | — | — | — |
| Configure Required Documents | ✓ | ✓ | — | — | — |
| Configure Evaluation Deadline | ✓ | ✓ | — | — | — |
| Configure Sessions | ✓ | ✓ | — | — | — |
| Publish Review | ✓ | ✓ | — | — | — |
| Cancel Review Session | ✓ | ✓ | — | — | — |
| Reschedule Session | ✓ | ✓ | — | — | — |
| Clone Review Configuration | ✓ | ✓ | — | — | — |
| View Published Review | ✓ | ✓ | ✓ | ✓ Assigned | ✓ Own |

---

# 18. Reviewer Assignment Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Reviewer Assignment | ✓ | ✓ | ✓ Relevant | ✓ Own | Limited |
| Assign Reviewer | ✓ | ✓ | — | — | — |
| Replace Reviewer | ✓ | ✓ | — | — | — |
| Copy Previous Assignment Pattern | ✓ | ✓ | — | — | — |

Reviewer cannot be the Mentor of the same Batch.

---

# 19. Review File Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Review Files | ✓ | ✓ | ✓ Own | ✓ Assigned | ✓ Own |
| Upload | ✓ | — | — | — | ✓ Own |
| Replace | ✓ | — | — | — | ✓ Own |
| View Previous Versions | ✓ | ✓ | ✓ | ✓ if authorised | Limited |
| Delete Historical Version | Admin Exceptional | — | — | — | — |

Students may replace files even after evaluation, but submitted evaluations remain linked to the exact earlier versions.

---

# 20. Mentor Evaluation Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| Start Draft | ✓ | — | ✓ Assigned Mentor | — | — |
| Edit Draft | ✓ | — | ✓ Own | — | — |
| Submit | ✓ | — | ✓ Own | — | — |
| View Submitted | ✓ | ✓ | ✓ Own/Same Section RO | No | After Release |
| Reopen | ✓ | ✓ | — | — | — |
| Resubmit Reopened | ✓ | — | ✓ Current Evaluator | — | — |
| Directly Modify Locked Marks | ✓ Exceptional | — | — | — | — |

Reviewer must never see Mentor marks through normal workflow.

---

# 21. Reviewer Evaluation Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| Start Draft | ✓ | — | — | ✓ Assigned | — |
| Edit Draft | ✓ | — | — | ✓ Own | — |
| Submit | ✓ | — | — | ✓ Own | — |
| View Submitted | ✓ | ✓ | ✓ Relevant | ✓ Own | After Release |
| Reopen | ✓ | ✓ | — | — | — |
| Resubmit Reopened | ✓ | — | — | ✓ Current Evaluator | — |
| Directly Modify Locked Marks | ✓ Exceptional | — | — | — | — |

---

# 22. Attendance and AB Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| Mark Student Present/AB | ✓ | — | ✓ During Mentor Eval | ✓ During Reviewer Eval | — |
| Change Before Submission | ✓ | — | ✓ | ✓ | — |
| Change After Lock | Admin/Head via Reopen | ✓ Reopen | After Reopen | After Reopen | — |

AB disables individual criteria but retains group marks.

---

# 23. Milestone–TRL Challenge Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| Raise Challenge | ✓ | — | — | ✓ Assigned | — |
| Enter Initial Proposal | ✓ | — | — | ✓ | — |
| View Mentor Proposal | ✓ | ✓ | ✓ | ✓ | — |
| View Reviewer Proposal | ✓ | ✓ | ✓ | ✓ | — |
| Submit Counter-Proposal | ✓ | — | ✓ | ✓ | — |
| Accept Other Proposal | ✓ | — | ✓ | ✓ | — |
| Set Resolution Deadline | ✓ | ✓ | — | — | — |
| Extend Deadline | ✓ | ✓ | — | — | — |
| Send Manual Reminder | ✓ | ✓ | — | — | — |
| Directly Decide Final Pair | Admin Exceptional Only | — | — | — | — |
| View Unresolved Status | ✓ | ✓ | ✓ | ✓ | ✓ Own |
| View Proposal Details as Student | — | — | — | — | — |

Normal workflow does not allow Head to choose the final pair.

---

# 24. Result Release Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Readiness | ✓ | ✓ | ✓ Relevant | ✓ Relevant | — |
| Release Section Result | ✓ | ✓ | — | — | — |
| View Released Marks | ✓ | ✓ | ✓ | ✓ | ✓ Own |
| View Unreleased Marks | ✓ | ✓ | Mentor own eval only | Own eval only | — |
| Download Student Result PDF | ✓ | ✓ | ✓ Relevant | ✓ Relevant | ✓ Own |

---

# 25. Ranking Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Review Ranking | ✓ | ✓ | ✓ | ✓ | ✓ |
| View Final Ranking | ✓ | ✓ | ✓ | ✓ | ✓ |
| Search Ranking | ✓ | ✓ | ✓ | ✓ | ✓ |
| Filter Ranking | ✓ | ✓ | ✓ | ✓ | ✓ |
| View Ranking Formula | ✓ | ✓ | — | — | — |
| Configure Weights | ✓ | ✓ | — | — | — |
| Export Excel/PDF | ✓ | ✓ | — | — | — |
| Manually Recalculate Frozen Ranking | — | — | — | — | — |
| Exceptional Repair | ✓ Audit Required | — | — | — | — |

---

# 26. Final Submission Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Checklist | ✓ | ✓ | ✓ | ✓ Relevant | ✓ Own |
| Upload Final Files | ✓ | — | — | — | ✓ Own |
| Replace Before Approval | ✓ | — | — | — | ✓ Own |
| Submit | ✓ | — | — | — | ✓ Own |
| View Submission | ✓ | ✓ | ✓ Own | ✓ Relevant | ✓ Own |
| Return for Correction | ✓ | — | ✓ Own | — | — |
| Approve Final Submission | ✓ | — | ✓ Own | — | — |
| Edit After Approval | Admin Exceptional | — | — | — | — |
| Reopen Completed Project | — | — | — | — | — |

Completed projects are not normally reopened.

---

# 27. Notification Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Own Notifications | ✓ | ✓ | ✓ | ✓ | ✓ |
| Mark Read | ✓ | ✓ | ✓ | ✓ | ✓ |
| Clear Own Notification | ✓ | ✓ | ✓ | ✓ | ✓ |
| Create System Notification Manually | ✓ | Limited | — | — | — |
| Remind Mentors of the Decisions That Wait for Them | ✓ | ✓ | — | — | — |

Most notifications should be generated automatically from workflow events.

Admin and the Head open the same Batches lists behind their dashboard counts. The Head's overview itself stays with the Head.

---

# 28. Announcement Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View | ✓ | ✓ | ✓ | ✓ | ✓ |
| Create | ✓ | ✓ | — | — | — |
| Edit | ✓ | ✓ Own | — | — | — |
| Delete | ✓ | ✓ Own | — | — | — |
| Attach File | ✓ | ✓ | — | — | — |
| Reply | — | — | — | — | — |

---

# 29. Reports Permissions

| Report | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| User Report | ✓ | Limited | — | — | — |
| Batch Report | ✓ | ✓ | View Own | View Assigned | — |
| Project Report | ✓ | ✓ | View Own | View Assigned | Own View |
| Progress Report | ✓ | ✓ | Own | Assigned RO | Own |
| Review Report | ✓ | ✓ | Own | Own | Released Own |
| Results Report | ✓ | ✓ | Relevant | Relevant | Own |
| Ranking Report | ✓ | ✓ | View | View | View |
| Audit Report | ✓ | — | — | — | — |
| Export Excel/PDF (`report.export`) | ✓ | ✓ | — | — | — |
| Project Reports — Common (`report.project_common`: Project Profile incl. Batch Rank, Technology Readiness, Achievements) | ✓ | ✓ | Own / My Sections (active role) | Assigned RO (active role) | — |
| Project Reports — Analytical (`report.project_analytics`: Branch, Year, Section, Mentor, Domain, Technology, Project Type) | ✓ | ✓ | — | — | — |

HoDs hold scoped access to all 10 Project Reports (`report.project_common` and `report.project_analytics`) strictly within their assigned and selected branches and eligible semesters of the active academic year. Every HoD Excel and Print/PDF export is audited via `hod.export`. Multi-role users switching between Mentor and Reviewer see only the selected role's project set.

---

# 30. Audit Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| View Audit Log, with Refused Sign-ins and Page Errors | ✓ | — | — | — | — |
| Search Audit Log | ✓ | — | — | — | — |
| Export Audit | ✓ | — | — | — | — |
| Modify Audit Records | — | — | — | — | — |

Audit records should be append-only from normal application operations.

---

# 31. Backup and System Export Permissions

| Action | Admin | Head | Mentor | Reviewer | Student |
|---|---|---|---|---|---|
| Full Database Backup | ✓ | Optional if authorised | — | — | — |
| Full File Backup | ✓ | Optional if authorised | — | — | — |
| Academic Data Export | ✓ | ✓ | — | — | — |
| Restore Backup | ✓, not during a lockdown | — | — | — | — |
| Emergency Lockdown | Designated Admin only | — | — | — | — |

During a lockdown only the designated Admin has any access (BR-329).

---

# 32. Student Data Visibility

A Student may see:

- own profile
- own Batch
- own Mentor
- own project
- own milestone progress
- own TRL
- own progress logs
- own discussion
- published Review schedules
- own submitted files
- released results
- rankings
- own final submission

A Student must not see:

- another Batch's private project files
- unreleased marks
- Mentor/Reviewer hidden draft evaluations
- dispute proposal details
- ranking formula
- administrative records

---

# 33. Mentor Data Visibility

Mentor may fully manage:

- own assigned Batches
- own project definitions
- own Milestones
- own TRL
- own progress records
- own evaluations
- own final approvals

Mentor may read, where permitted:

- other Batches in the same Section
- their members
- problem information
- submitted Mentor/Reviewer evaluation information after submission

Mentor cannot:

- edit another Mentor's Batch
- review own Batch as Reviewer
- publish Reviews
- release Section results

---

# 34. Reviewer Data Visibility

Reviewer may see for assigned Batches:

- project information
- Batch members
- review files
- progress logs
- applicable rubric
- own evaluation
- Milestone/TRL values
- dispute details where involved

Reviewer must not see Mentor marks before or after Reviewer submission through the Reviewer evaluation workflow.

Reviewer cannot:

- edit project data
- update Milestones directly
- update TRL directly
- release results

---

# 35. Head of Projects Data Visibility

Head may view all academic project data.

Head manages:

- Academic Year
- Semester configuration
- Mentor assignment
- Reviews
- Reviewer assignment
- Rubrics
- deadlines
- dispute deadlines
- results
- ranking configuration
- announcements
- academic exports

Head does not normally:

- directly enter Mentor marks
- directly enter Reviewer marks
- decide Milestone/TRL dispute values

---

# 36. Admin Data Visibility

Admin has unrestricted access when required.

Admin may:

- manage users
- manage master data
- assign Head of Projects
- intervene in exceptional data issues
- view audit information
- perform administrative overrides

Any Admin override affecting academic records should create an Audit Log entry.

---

# 37. Combined Mentor + Reviewer Role

A faculty member may have both roles.

The system must calculate permissions **per record**, not simply from the user's role list.

Example:

```text
Dr. A
Roles:
Mentor
Reviewer
```

For Batch 4:

```text
Dr. A = Mentor
```

Therefore:

```text
Cannot act as Reviewer for Batch 4
```

For Batch 8:

```text
Dr. A = Assigned Reviewer
and not Mentor
```

Therefore:

```text
Can review Batch 8
```

---

# 38. Permission Decision Rule

Every protected operation should evaluate:

```text
Is user authenticated?
        +
Does user hold required role?
        +
Is user assigned to this record?
        +
Is current entity state valid?
        +
Are workflow conditions satisfied?
        =
ALLOW / DENY
```

Example:

```text
User = Mentor
Action = Submit Evaluation
```

Check:

```text
Is Mentor assigned to Batch?       YES
Is Review evaluation open?         YES
Is Evaluation still editable?      YES
Are all required marks complete?   YES
```

Result:

```text
ALLOW
```

---

# 39. Example Permission Failure

```text
User = Reviewer
Batch = Batch 6
Reviewer assignment = Batch 8
```

Reviewer requests:

```text
/open/review/batch/6
```

Backend checks assignment.

Result:

```text
DENY
```

Even if the Reviewer manually changes the URL.

---

# 40. UI Permission Rule

The interface should hide unavailable actions.

For example, Student should not see:

```text
Approve Milestone
Set TRL
Release Result
Reopen Evaluation
```

However UI hiding is only for usability.

Security must still be enforced on the backend.

---

# 41. Backend Authorization Rule

Every write operation must perform authorization again.

Correct:

```text
User Click
   ↓
UI Check
   ↓
Backend Role Check
   ↓
Assignment Check
   ↓
State Check
   ↓
Business Rule Check
   ↓
Execute
```

Incorrect:

```text
Button hidden
=
Secure
```

---

# 42. Record-Level Scope

Permissions should use explicit scopes.

Examples:

```text
OWN
ASSIGNED
SAME_SECTION
ALL
```

Meaning:

### OWN

User owns or directly participates in the record.

### ASSIGNED

User has formal Mentor/Reviewer assignment.

### SAME_SECTION

Read-only permission for permitted records in the same Section.

### ALL

Head/Admin institution-wide academic scope.

---

# 43. Suggested Permission Naming

Implementation may use permission names such as:

```text
user.create
user.edit

academic_year.create
academic_year.activate
academic_year.archive

batch.create
batch.edit_own
batch.finalise

project.edit
milestone.approve
milestone.note
report.deliverables
trl.update

review.configure
review.publish

evaluation.mentor.submit
evaluation.reviewer.submit
evaluation.reopen

dispute.raise
dispute.propose
dispute.deadline.manage

result.release

ranking.view
ranking.configure
ranking.export

submission.upload
submission.approve

announcement.create

audit.view
```

These permissions can be mapped to roles centrally.

---

# 44. Permission Enforcement Architecture

Recommended flow:

```text
Controller
   ↓
Permission Guard
   ↓
Application Service
   ↓
Domain / State Validation
   ↓
Database Transaction
```

The permission layer answers:

> **Who may attempt this operation?**

The domain/state layer answers:

> **Is this operation legal right now?**

Both are required.

---

# 45. Critical Separation of Duties

The design deliberately separates important responsibilities.

### Mentor

Controls:

- project progress
- Milestones
- TRL
- Mentor evaluation
- final approval

### Reviewer

Controls:

- independent Reviewer evaluation
- Milestone/TRL challenge

### Head

Controls:

- configuration
- schedules
- deadlines
- result release
- ranking configuration

### Admin

Controls:

- system identities
- master data
- exceptional override

This prevents one normal academic role from controlling the entire evaluation process.

---

# 46. High-Risk Actions Requiring Audit

Always audit:

- user deactivation
- Head assignment/change
- Academic Year activation
- Academic Year archive/unarchive
- Batch reopening
- evaluation reopening
- evaluation resubmission
- Admin mark override
- result release
- Milestone/TRL dispute resolution
- ranking freeze
- final submission approval
- Semester II activation

---

# 47. Permission Matrix Summary

The system uses four levels of control together:

```text
ROLE
+
RECORD SCOPE
+
CURRENT STATE
+
BUSINESS RULE
```

Example:

```text
Role:
Mentor

Scope:
Assigned Batch

State:
Project Active

Business Rule:
Current Milestone eligible

Action:
Approve Milestone

Result:
ALLOWED
```

This model is more appropriate than using simple role-only permissions.

---

# 48. Final Permission Principle

The access-control architecture should follow:

```text
Admin
   → Super User / System Administration

Head of Projects
   → Academic Administration

Mentor
   → Assigned Project Management

Reviewer
   → Independent Assigned Evaluation

Student
   → Own Batch Participation
```

The Role and Permission Model is now sufficient to drive:

- route guards
- backend authorization
- menu visibility
- button visibility
- record-level access
- state-based restrictions
- audit rules

The major design models for implementation are therefore now aligned:

**Requirements → Domain/Data Model → Activity Model → State Model → Sequence Model → Interface Design → Role/Permission Model → Architecture.**

---

# 49. Head of Department

The Head of Department (HoD) is a dedicated, read-only login scoped to assigned branches (BR-316 to BR-323).

| Action | Admin | Head | HoD | Mentor | Reviewer | Student |
|---|---|---|---|---|---|---|
| Appoint an HoD, issue the initial password, change branches (`hod.manage`) | M | M | — | — | — | — |
| Reset an HoD password after the first sign-in | M | — | — | — | — | — |
| Sections home, Section page, Mentors tab, search (`hod.view`) | — | — | V (assigned branches) | — | — | — |
| Excel of the home page; Excel and print of a Section (`hod.export`) | — | — | X (assigned branches) | — | — | — |
| A visible Batch's project page, read-only: every tab, submitted files, released marks (`project.view`, `progress.view`, `discussion.view`, `achievement.view`, `file.download`) | per existing rules | per existing rules | V (visible Batches) | per existing rules | per existing rules | per existing rules |
| General reports (`report.export`), rankings, project-title report | per existing rules | per existing rules | — | per existing rules | per existing rules | per existing rules |
| Scoped Project Reports (`report.project_common`, `report.project_analytics`) | all 10 | all 10 | all 10 (branch-scoped, audited; Batch Rank field in Project Profile only) | 3 common | 3 common | — |
| Edit, approve, assign, schedule, evaluate, release, remind | per existing rules | per existing rules | — | per existing rules | per existing rules | per existing rules |

Record scope for `hod.view` and `hod.export`: the active academic year's active and completed semesters; Batches of the assigned and selected branches, including Prime Batches with at least one member in those branches; student rows from those branches only. The scope is resolved on the server for every page and every report. Identifiers or filters outside it are refused, never widened. Broad permissions once granted to every role (rankings, the project-title report, project search, updates, the assistant) exclude the HoD role. Project viewing and file downloads admit an HoD only for Batches in this scope, never for drafts not yet sent or unreleased marks, and every change sent from a project page by an HoD is refused. The Sections home shows each Section's results over this same scope, with marks from released results only. Revised on 17 December 2026 for the Sections pages and on 19 December 2026 for the results on their home.

Audited actions: `account.hod_assigned`, `account.hod_handover`, `account.hod_branches_updated`, `account.hod_branches_cleared` and `hod.export`.

---

# 50. Saved Projects

| Action | Admin | Head of Projects | HoD | Mentor | Reviewer | Student |
|---|---|---|---|---|---|---|
| Bookmark a project they can see, with a private note | OWN | OWN | OWN (assigned branches) | OWN | OWN | OWN |
| Follow a project they can open | OWN | OWN | OWN (assigned branches) | OWN | OWN | OWN |
| Create, edit, share and delete a shortlist | OWN | OWN | OWN | OWN | OWN | — |
| Open a shortlist shared with them | V | V | V (assigned branches) | V | V | V (if the creator allows students) |

OWN has no exception for Admin: another user's bookmarks, notes, following and private shortlists are not shown to Admin, and only the creator changes a shortlist.

Audited actions: `shortlist.create`, `shortlist.share` and `shortlist.delete`, without the shortlist's name or remarks.

---

# 51. Principal and Chairman

Two logins with one holder each, given by Admin (BR-343 to BR-347). A role not named in a row keeps what it had.

| Action | Admin | Head of Projects | Principal | Chairman |
|---|---|---|---|---|
| Give or end either login, reset its password (`leader.manage`) | M | — | — | — |
| First page by branch; any branch, Section, Mentor and search as its HoD sees them (`hod.view`) | — | — | V (every active branch) | — |
| Every project, read-only: the list and one page each, submitted files, released marks (`project.view`, `progress.view`, `discussion.view`, `achievement.view`, `file.download`) | per existing rules | per existing rules | V (every Batch) | V (every Batch, on the Chairman's project page) |
| Rankings, Project Titles (`ranking.view`, `report.project_titles`) | per existing rules | per existing rules | V | — |
| Project Reports; for the Principal and the Chairman the one grid of BR-347 (`report.project_common`) | per existing rules | per existing rules | V | V |
| Excel and print of any page (`hod.export`, `report.download`) | per existing rules | per existing rules | — | — |
| Bookmark, follow, create and share shortlists | OWN | OWN | OWN | — |
| Share a shortlist with the Chairman by name | — | OWN | — | — |
| Help, Feedback (`help.view`, `feedback.*`) | per existing rules | per existing rules | V, C | — |
| The Chairman's three pages: Student projects, Projects, a project's page (`chairman.view`) | V | V | V (no link in the menu) | V |
| Questions, Updates, Ask, event register, evaluations | per existing rules | per existing rules | — | — |

Record scope for the Principal's `hod.view` is the HoD's (§49) with every active branch, so the same server check serves both. The Chairman reads projects through the same check. A middleware lets them through to a short list of addresses, their pages and a project's files, and refuses the rest before any view runs, because some pages ask only for a sign-in. Every change sent from a project page by either login is refused.

Audited actions: `leader.give`, `leader.end`, `user.wrong_password` and `user.sign_in_stopped`.
