# Academic Project Management System
## Software Requirements Specification — Baseline Requirements

### 1. Purpose

The Academic Project Management System shall manage student academic projects within the college through a central, web-based system hosted on the college local network.

The system shall manage the complete project lifecycle, including student allocation, Batch formation, mentoring, milestones, Technology Readiness Level (TRL), project-hour monitoring, formal reviews, rubric-based evaluation, result publication, ranking, final submission, project completion, and academic-year archiving.

The system shall support multiple Branches and Sections through one common installation.

---

## 2. User Roles

| Role | Primary responsibility |
|---|---|
| Admin | Super User with complete access to the system |
| Head of Projects | Academic administration and control of projects |
| Mentor | Batch formation, project supervision, milestones, TRL and evaluation |
| Reviewer | Independent project evaluation and Milestone/TRL review |
| Student | Project participation, submissions and result viewing |

### 2.1 Admin

Admin shall be the **Super User**.

Admin may access and manage every system module and record when required.

Admin shall normally handle user accounts, Departments, Branches, Sections, programme information, student/faculty records and account status.

Admin super-user authority shall not remove the normal academic ownership of actions assigned to the Head of Projects, Mentor or Reviewer.

### 2.2 Head of Projects

Only **one active Head of Projects** shall exist at a time.

Admin shall assign or replace the Head of Projects.

The Head shall control academic years, Mentor allocation, Reviewer allocation, review configuration, rubrics, review schedules, milestone configuration, result release, ranking configuration, announcements and archiving.

### 2.3 Faculty Roles

A faculty member may simultaneously have **Mentor and Reviewer roles**.

The faculty member shall use one combined dashboard.

A faculty member shall not review a Batch for which the same faculty member is the Mentor.

---

# 3. Academic Structure

The student academic identity shall contain:

**Academic Year → Year → Semester → Branch → Section**

Section values shall use uppercase Roman numerals, such as:

**Section I, Section II, Section III**

Branch is fixed for a student after creation.

Admin may modify Year, Semester and Section when required.

Faculty shall have a Department.

Faculty may mentor or review projects belonging to another Department.

---

# 4. Academic-Year Structure

Only **one academic year shall be active at a time**.

The Head of Projects shall create and activate the academic year.

A new academic year can be created only after the previous academic year has been archived.

An academic year shall contain exactly **two sequential project semesters**:

| Semester | Project |
|---|---|
| Semester I | Project 1 |
| Semester II | Project 2 |

A draft academic year can start in either semester after the selected semester passes its readiness checks. Starting in Semester II makes an unstarted Semester I read-only.

Semester I and Semester II shall be treated as **independent projects**.

Semester II Project shall not be a continuation of Semester I Project.

Each semester may have different:

| Configurable item |
|---|
| Batch composition |
| Mentor assignment |
| Reviewer assignment |
| Milestones |
| Milestone deadlines |
| Number of reviews |
| Rubrics |
| Review schedules |
| Required review documents |
| Final submission checklist |
| Ranking weightages |

Semester I results do not contribute to Semester II assessment or ranking.

During Semester II, Semester I records shall remain read-only.

---

# 5. Academic-Year Configuration

A new academic year may initially remain in **Draft**.

Draft academic years shall be visible only to the Head of Projects and Admin.

The Head may selectively copy configuration from the previous academic year, including milestones, review templates, rubrics, submission checklists and TRL settings.

Copied configuration shall become independent and editable.

Before academic-year activation, the system shall perform a configuration-readiness check.

Activation shall be blocked when mandatory configuration is incomplete.

---

# 6. Student and Faculty Accounts

Students shall log in using **Roll Number**.

Faculty shall log in using **Employee ID**.

Admin shall provide a default password.

Users shall be forced to change the default password after the first login.

Admin can reset forgotten passwords. The Mentor menu provides a student password reset for students in the Mentor's own Batches in the active semester. The lookup matches the full Roll Number, ignoring case and spaces. The reset requires the student to choose a new password at next sign-in.

Roll Number and Employee ID shall not be editable by users.

Users may update permitted profile information such as name, email, phone number and profile photograph.

The system shall automatically log out an inactive session after **15 minutes**.

Multiple simultaneous login sessions shall be permitted.

---

# 7. Student Status

Student status shall support:

| Status |
|---|
| Active |
| Detained |
| Discontinued |
| Passed Out |
| Inactive |

Only Active students shall be eligible for new Batch formation.

Detained students shall remain stored but shall not be promoted or assigned to a new Batch until reactivated.

Discontinued and Passed Out accounts shall remain disabled while historical records are retained.

Inactive students may be reactivated.

On reactivation, Roll Number and Branch shall remain; Year, Semester and Section shall be allocated afresh.

---

# 8. Faculty Status

Faculty status shall support:

| Status |
|---|
| Active |
| Inactive |
| Retired |
| Left Institution |

Only Active faculty members shall be available for new Mentor or Reviewer assignments.

A faculty member with active project responsibilities cannot be deactivated until those responsibilities are reassigned.

The Head of Projects may bulk reassign affected Mentor and Reviewer duties.

A newly assigned Mentor shall obtain access to the complete current project record.

A newly assigned Reviewer shall obtain access to the information required for the assigned review.

---

# 9. Student Promotion

Admin shall support individual and bulk student promotion.

Bulk promotion may be performed Branch-wise or Section-wise.

The system shall automatically advance Semester and Year when applicable.

Admin may exclude detained or non-promoted students.

Section may be changed during promotion.

Branch shall remain fixed.

Students completing the final semester shall be marked **Passed Out** instead of being promoted further.

---

# 10. Mentor Allocation

The Head of Projects shall assign Mentors at:

**Year + Semester + Branch + Section**

A Section may have multiple Mentors.

The same Mentor may handle Batches belonging to multiple Sections.

For Semester II, the same Mentor allocation will normally continue, although the Head may modify it in exceptional cases.

---

# 11. Batch Formation

The term **Batch** shall be used instead of Group.

Each Batch shall contain **2 to 6 students**.

All members of one Batch must belong to the same:

**Year + Semester + Branch + Section**

Multiple Mentors assigned to a Section shall be able to view the complete student list during Batch formation.

Each Mentor shall create and manage only their own Batches.

Once a student is allocated to a Batch, the student shall become unavailable for another Batch.

The system shall show unassigned students.

Section Batch formation cannot be finalised until every eligible student has been allocated to exactly one Batch.

Batch numbers shall be unique within a Section.

Mentors assigned to a Section shall decide Batch numbers mutually.

Example:

**IV Year | Semester I | CSE | Section II | Batch 4**

All Mentors assigned to the Section shall confirm final Batch formation.

Before Review 1 begins, the Mentors may jointly reopen Batch formation.

After Review 1 begins, Batch composition shall remain permanently locked for that semester.

Semester II shall perform fresh Batch formation using the same rules.

---

# 12. Batch Leader

The Mentor shall nominate one Batch Leader.

The Batch Leader is only a representative.

The Batch Leader shall not receive additional system permissions, except that only the Batch Leader sends the Batch's problem definition to the Mentor and withdraws it before the Mentor decides (BR-75).

---

# 13. Project Identity

Each semester project shall be identified using:

**Academic Year + Year + Semester + Branch + Section + Batch Number**

The system may additionally generate an internal unique Project ID.

Problem title may be displayed together with the project identity.

---

# 14. Problem Statement

The Mentor shall define or approve the project problem statement.

The initial problem definition shall contain at least:

| Field |
|---|
| Problem title |
| Problem description |
| Objectives |

Students shall write the problem definition, and any change to it, as one shared draft of the whole document. The Batch Leader sends the draft to the Mentor and may withdraw it before the decision.

The Mentor shall approve or return the whole document, with one optional overall comment, and may edit the text before approving.

Such changes shall become official only after Mentor approval.

Until approval, the currently approved values shall remain active.

The system shall retain project-definition change history, including draft revisions, sent versions and decisions.

Problem statements should be unique within the same review venue.

Mentors are responsible for checking this requirement.

---

# 15. Milestones

Milestones shall be configurable separately for each semester.

The Head of Projects may define:

**milestone count, milestone names, order and deadlines.**

Milestones shall always operate sequentially.

A later milestone cannot be approved until the previous milestone is approved.

The system may provide the following standard template:

| Default Milestone | Description |
|---|---|
| M1 | Problem Selection |
| M2 | Literature Survey / Existing-System Study |
| M3 | Proposed Methodology / System Design |
| M4 | Proof of Concept / Initial Implementation |
| M5 | Full Implementation / Prototype Development |
| M6 | Testing and Validation |
| M7 | Final Documentation and Submission Preparation |
| M8 | Final Project Submission |

The Head may modify the milestone configuration before project work starts.

Milestones require a deadline but not a start date.

Milestones do not require deliverables until the Head configures them. A configured item may be a file, a link, or either, and may be required or optional. Optional items never block approval. With no configured items, the Mentor approves the milestone directly.

Students may optionally enter a short completion note.

Milestone status shall be controlled by the Mentor.

The simplified statuses shall be:

**Pending → Approved**

If an applicable deadline passes before approval, the system shall show **Overdue**.

The Mentor may revoke an approved milestone and return it to Pending.

The next milestone shall automatically unlock when the current milestone is approved.

A Batch-specific or global deadline extension may be granted by the Head of Projects.

Late milestone progress may still be approved normally by the Mentor.

---

# 16. Milestone Progress Display

Milestone progression shall be displayed using a progress bar.

The progress bar shall be available to Students, Mentors, Reviewers and the Head of Projects according to access rights.

The Head dashboard shall provide a milestone matrix across Batches.

Mentors shall see milestone progress for the Batches available to them.

Students shall see milestone progress for their own Batch.

---

# 17. Technology Readiness Level

Every project shall use **TRL 1 to TRL 9**.

The Head of Projects may customise TRL descriptions and expected evidence.

The Mentor shall manually set the current TRL.

The Mentor may:

**increase TRL, decrease TRL or skip levels.**

TRL is independent of milestone progression.

Only the **current TRL** shall be retained for normal display; a full TRL change history is not required.

TRL shall be displayed as a **TRL 1–9 progress bar**.

---

# 18. Project-Hour Progress Log

The Mentor shall create a separate project-hour progress entry for each Batch whenever the project hour is conducted.

The progress entry itself shall serve as evidence that the Mentor met the Batch.

Each entry shall contain:

| Field |
|---|
| Work completed |
| Pending work |
| Issues/blockers |
| Next action |

Entries shall be recorded at Batch level rather than individual-student level.

The Mentor may edit previous entries.

Only the latest edited version is required.

No new project-hour entries may be created after project completion.

Students may view project-hour entries.

Students and Mentors may comment on them.

Authors may edit or delete their own project-hour comments.

The Head of Projects and assigned Reviewer may view these comments but cannot reply.

---

## 18.1 Project Workspace

Each project shall have a Workspace organized by section. Every task shall appear in one section. The Mentor shall choose a section when assigning a task in Project Hour. Tasks added inside a section shall use that section automatically. The Batch's Mentor may close or reopen a section. Closed sections shall remain editable and appear below active sections.

Workspace and Project Hour shall show the same tasks, submissions and feedback. A Mentor-assigned task requires a note, link, file or existing Workspace item. Once all required submissions are in, the Mentor shall confirm the task for the Batch or request changes with feedback. Only the selected parts need resubmission. Students may finish their own tasks directly.

Project Hour shall group work by task, show attendance and open questions, and prepare an editable report. Missing work remains pending when the Mentor saves and continues to the next Batch.

The Workspace shall also have sections that the Batch updates throughout the semester, with a box for the answer to each guiding question. The boxes shall save by themselves, and several students shall be able to write at once without losing text. The Head of Projects shall define shared sections, the Mentor may add sections and guiding questions for their own Batches, and students may suggest a section. A history shall show who changed what and when.

The Mentor shall be able to read and answer new work from all their Batches on one page and see which Batches have posted nothing since their last Project Hour. Individual tasks shall show each student's submission and identify missing work. The Mentor's evaluation sheet shall link to Workspace. Students may reuse Workspace files in Milestones and Reviews. See BR-348 to BR-362.


---

# 19. Project Discussion

A separate project discussion facility shall be available to the Batch and Mentor.

Only Batch students and the Mentor may participate.

Project discussion comments shall store author, date and time.

Once posted, these project discussion comments shall not be edited or deleted.

After project completion, discussion shall become read-only.

---

# 20. Formal Reviews

The number of formal reviews shall be configurable independently for each semester.

Reviews shall use automatic names:

**Review 1, Review 2, Review 3, …**

Every review shall contain:

**Schedule + Venue + Reviewer Assignment + Rubric + Required Documents + Evaluation Deadline + Result Release**

Review sessions shall normally have a duration of **120 minutes**.

One session shall belong to one Section.

A session may contain multiple Batches from that Section.

No individual Batch time allocation or presentation order is required.

A Section may use multiple 120-minute sessions when required.

The same Reviewer may evaluate different Sections in separate sessions.

A Reviewer shall not evaluate Batches from different Sections within the same review session.

---

# 21. Review Scheduling

The Head of Projects shall create and publish review schedules.

The Head may modify the date, time, venue or Reviewer after publication.

The system shall block overlapping review assignments involving the same Mentor, Reviewer or venue.

The Head may cancel or reschedule sessions.

Affected users may receive in-app notifications.

Cancelled sessions may remain visible with status **Cancelled**.

No mandatory cancellation reason is required.

---

# 22. Review Templates

The Head shall be able to copy a previous review configuration.

Copyable components may include:

| Component |
|---|
| Rubric |
| Reviewer assignment pattern |
| Schedule structure |
| Submission checklist |

Expected TRL targets shall not be automatically copied.

Reusable review templates may also be used across academic years.

For a new academic year, dates, venues and actual Reviewer assignments shall be entered afresh.

---

# 23. Review Publication

Before publication, the system shall check review readiness.

The check shall verify at least:

**Mentor, Reviewer, venue, date/time and valid rubric.**

Review publication shall not proceed when required configuration for its intended Section is incomplete.

The schedule and rubric shall be published together.

Students, Mentors and Reviewers shall receive an in-app notification on publication.

No additional pre-review reminder is required.

---

# 24. Review Documents

Mandatory documents shall be configured for formal reviews rather than milestones.

The Head of Projects shall define the mandatory document checklist for each review.

Missing documents shall generate a warning but shall not prevent evaluation.

Students may update review files even after a review has started or an evaluation has been submitted.

Version history shall be retained for review files.

Each evaluation shall be linked to the exact file version available when the evaluation was submitted.

---

# 25. Reviewer Assignment

The Head of Projects shall assign Reviewers.

A Batch shall have one Reviewer for a particular review.

The Reviewer may change between reviews.

The system shall support:

**bulk Reviewer assignment by Mentor** and **individual Batch overrides**.

Reviewer assignments may be copied from one review to the next and then modified.

The same faculty member may be Mentor for some Batches and Reviewer for others, but cannot review their own Batch.

---

# 26. Reviewer Access

A Reviewer may access assigned Batches and may view relevant:

| Information |
|---|
| Project files |
| Review files |
| Previous released review information |
| Project-hour progress |
| Milestone status |
| Current TRL |
| Batch project details |

Reviewer access shall remain while the corresponding active academic-year access is valid.

Archived access shall follow archive permissions.

---

# 27. Rubric Configuration

The Head of Projects shall define the rubric.

A review may use:

**one common rubric for Mentor and Reviewer**, or  
**separate Mentor and Reviewer rubrics**.

Each criterion shall contain:

| Field |
|---|
| Criterion |
| Group-level or Individual-level |
| Maximum marks |

Maximum marks may be zero.

Scores shall accept whole numbers only.

Negative marks and decimal marks shall not be permitted.

N/A shall not be supported.

Every applicable criterion requires a score before submission.

Overall remarks may be entered for the student/group but shall be optional.

---

# 28. Group and Individual Marks

Group-level criteria shall apply to every student in the Batch.

Individual-level criteria shall be entered separately for every student.

If a student is absent:

**Individual criteria = AB**

The student shall still receive applicable group-level marks.

The student total shall therefore consist of the available group marks.

AB shall not be converted to zero.

---

# 29. Evaluation Drafts

Mentor and Reviewer evaluations may be saved partially as drafts.

Draft marks shall be automatically saved while entering data.

Before final submission, the system shall validate:

**missing criteria, missing student evaluations and other required values.**

The system shall automatically calculate totals.

Marks greater than the criterion maximum shall be blocked.

---

# 30. Evaluator Replacement

If a Mentor or Reviewer is replaced before an evaluation is submitted, the new evaluator may inherit the existing draft.

The new evaluator may edit inherited draft marks.

The system shall retain who originally started the draft and who finally submitted the evaluation.

---

# 31. Evaluation Visibility

Before result release:

**Reviewer cannot see Mentor marks.**

The Mentor may see the Reviewer's submitted marks and remarks.

The Reviewer shall not gain access to Mentor marks even after submitting their own evaluation.

The Head of Projects and Admin may view both evaluations.

Students shall see neither evaluation until results are officially released.

Mentors assigned to the same Section may view submitted evaluation information for other Batches in that Section in read-only mode.

---

# 32. Evaluation Deadline

The Head shall define the evaluation-submission deadline for each review.

Evaluations may be entered after the actual review date but before the deadline.

After the deadline, submission shall be blocked.

The Head may reopen the review and set a new closing deadline.

The Head dashboard shall show pending evaluations.

Result release shall be blocked until all required evaluations in the release scope are complete.

---

# 33. Submitted Evaluation Changes

Once submitted, an evaluation shall normally be locked.

The Head of Projects may grant permission to reopen it.

The Head shall not directly alter an evaluator's marks under normal workflow.

A reopened evaluation may be corrected and resubmitted by the concerned evaluator.

The system shall maintain an appropriate audit record for important evaluation changes.

Admin retains Super User authority.

---

# 34. Milestone–TRL Reviewer Challenge

The Mentor normally controls Milestones and TRL.

A Reviewer may explicitly challenge the current Milestone/TRL assessment at any time while assigned to the Batch.

A challenge shall contain both:

**Proposed Milestone value + Proposed TRL value**

The two values shall be treated as one combined decision.

When a challenge is raised, status becomes:

**Unresolved**

While Unresolved:

**Milestone ranking contribution = 0**  
**TRL ranking contribution = 0**

The Mentor can either accept the Reviewer's values or propose a different pair.

The Reviewer may accept the Mentor's counter-values.

Mentor and Reviewer may revise proposed values until agreement is reached.

When both values match, the system shall automatically mark the issue **Resolved**.

The agreed pair shall then be locked for that review.

Later reviews may establish newer values.

---

# 35. Unresolved Issue Control

Students shall see only that an issue is **Unresolved**.

They shall not see live Mentor/Reviewer proposals.

After resolution, students shall see the final agreed values.

Mentor, Reviewer and Head of Projects shall be able to see the active proposals.

The Head shall not directly choose the Milestone/TRL value.

Instead, the Head shall require Mentor and Reviewer to reach agreement.

The Head may set and extend a resolution deadline.

The system shall send an automatic reminder **one day before the deadline**.

The Head may also send a manual reminder.

A single unresolved issue shall block result release for the affected **Section**.

It shall also block:

**final project approval, final ranking freeze and academic-year archiving.**

---

# 36. Review Result Release

Review results shall be released **Section-wise**.

Different Sections may be released at different times.

A Section cannot be released while it contains incomplete required evaluations or unresolved Milestone/TRL issues.

Students shall see Mentor and Reviewer marks only after release.

Students shall be able to view rubric-wise marks after release.

Released review results may be downloaded or printed as PDF.

---

# 37. Review Score Calculation

Mentor and Reviewer score weightages shall be configurable.

Weightages may differ from one review to another.

The exact internal formula may be finalised later.

All marks shall originate from rubric criteria; direct free-form mark entry outside rubrics shall not be used.

---

# 38. Ranking

Ranking shall be **semester-specific**.

Semester I and Semester II rankings shall remain independent.

Each semester shall provide:

**Review-wise Student Ranking**  
**Review-wise Batch Ranking**  
**Final Student Ranking**  
**Final Batch Ranking**

Partial rankings may appear as Sections release their results.

Only released Sections shall participate.

Rankings shall recalculate automatically when another Section releases results.

No “Provisional” label is required.

---

# 39. Ranking Formula

Final ranking shall use three components:

**Review Marks + TRL + Milestone Progress**

The Head of Projects shall configure their weightages independently for each semester.

The three final-ranking component weightages must total **100%**.

The exact internal weighting among multiple reviews may be fixed later.

TRL contribution shall use progressive linear scoring from TRL 1 to TRL 9.

Milestone Progress shall depend on milestone completion.

Milestones shall contribute equally unless the configuration is later changed.

Project-hour logs shall not contribute to ranking.

---

# 40. Ranking Freeze

Final ranking remains dynamic while the project is active.

It may change when TRL or Milestone progress changes.

Final ranking shall freeze only after the Mentor approves the final project submission.

After freezing, the ranking cannot be manually recalculated.

Student-wise and Batch-wise final rankings shall freeze at the same time.

---

# 41. Ranking Score and Tie Rules

Displayed final ranking scores shall be whole numbers using normal rounding.

Ranking shall use the displayed rounded score.

Student tie-breaking shall use:

**Higher Individual-component marks**

If these are also equal, students receive the same rank.

Batch ranking shall use the average total score of Batch members.

An absent student's available group-mark total shall still be included in the Batch average.

Batch tie-breaking shall use:

**Higher Group-level rubric marks**

If still equal, Batches receive the same rank.

Both Student and Batch rankings shall use **dense ranking**:

**1, 1, 2, 3 …**

---

# 42. Ranking Visibility

Rankings shall be visible to authorised Students, Mentors, Reviewers, Head of Projects and Admin.

The ranking formula itself shall remain visible only to the Head of Projects and Admin.

Users may see both rank and final ranking score.

The dashboard shall show a **Top 3** summary.

A full Rankings page shall also be provided.

The Rankings page shall allow switching between:

**Student / Batch**

and

**Review 1 / Review 2 / … / Final**

The page shall show the number of students and Batches currently included and the total number available.

---

# 43. Ranking Search and Filter

The ranking page may support search by:

**Roll Number, Student Name and Batch Number.**

Filters may include:

**Year, Branch, Section and Semester.**

Filtering shall not change the underlying overall semester rank.

Sorting may include Rank, Score, Student Name, Roll Number, Batch Number, TRL and Milestone Progress where applicable.

Only the Head of Projects/Admin shall export ranking data to Excel/PDF.

---

# 44. Student Ranking Display

Student Ranking may show:

| Field |
|---|
| Rank |
| Student name |
| Roll Number |
| Batch |
| Mentor |
| Branch |
| Section |
| Review-wise scores |
| Current TRL |
| Milestone progress |
| Final score |

---

# 45. Batch Ranking Display

Batch Ranking may show:

| Field |
|---|
| Rank |
| Batch number |
| Problem title |
| Branch |
| Section |
| Mentor |
| Batch Leader |
| Number of students |
| Review-wise Batch averages |
| Current TRL |
| Milestone progress |
| Final score |

---

# 46. Final Project Submission

Final submission shall occur only after the final configured review results have been released.

The Head shall define a final-submission checklist separately for each semester.

The Head shall also define a final-submission deadline.

Late final submission shall still be permitted.

The Mentor may approve a late submission normally.

Before approval, the Mentor may return the final submission for correction.

Only the latest current final-submission version needs to be retained.

When approved:

**Final files are locked**  
**Final milestone is completed**  
**Project status becomes Completed**  
**TRL becomes locked**  
**Milestones become locked**  
**Project definition becomes locked**  
**Final rankings freeze**

---

# 47. Project Completion

After project completion:

Students may continue to view/download permitted project records until access ends.

Project discussion becomes read-only.

No new project-hour entries may be added.

Existing progress entries may be edited by the Mentor until the academic year is archived.

TRL and Milestone status cannot be changed.

Problem title, objectives and scope cannot be changed.

---

# 48. Semester Transition

When an academic year starts in Semester I, it moves to Semester II after Semester I satisfies all completion conditions.

The system shall perform a Semester I completion check covering at least:

**all Semester I Batches completed, all Semester I review results released, and no unresolved Milestone/TRL issues.**

Semester II does not require advance configuration while Semester I is still active.

Semester II shall normally carry forward eligible students, Mentor arrangements, Reviewer patterns and venues, while allowing permitted exceptions.

Fresh Batch formation shall be performed.

Semester II TRL shall restart from **TRL 1**.

Semester II milestone progress shall restart from the beginning of the newly configured milestone structure.

---

# 49. Academic-Year Archiving

Academic-year archiving shall be performed manually by the Head of Projects.

Archiving shall be blocked until:

**Semester I completed**  
**Semester II completed**  
**all review results released**  
**all projects completed**  
**no unresolved Milestone/TRL issues remain**

After archiving, academic records become read-only.

The Head of Projects and Admin shall be able to access archived academic years.

The Head may unarchive an academic year if required.

When unarchived, relevant access may be restored according to current role rules.

---

# 50. Dashboards

Role-specific dashboards shall be provided.

### Head of Projects Dashboard

The dashboard shall provide overall monitoring of:

**Batches, assignments, milestone progress, TRL, reviews, pending evaluations, results, unresolved issues and rankings.**

It shall include Milestone and TRL progress indicators for Batches.

### Mentor Dashboard

The Mentor shall see:

**assigned Batches, milestones, TRL, project-hour logs, project submissions, pending reviews, evaluations and unresolved issues.**

### Reviewer Dashboard

The Reviewer shall see:

**assigned Batches, review schedule, venue, rubric, project information, submissions, progress, Milestone/TRL and pending evaluations.**

### Student Dashboard

The student shall see information relating to their Batch:

**project details, Mentor, Batch members, milestones, TRL, reviews, submissions, progress logs, notifications, released marks and ranking.**

### Admin Dashboard

Admin shall have complete Super User access.

The Admin shall see, in this order:

**work that waits for Admin or the Head, problems nobody has reported, people and their sign-ins, recent changes to records, HoDs and coordinators, missing details, Sections, Mentors and what waits for them, projects and achievements, milestones, reviews, coming dates and project hours.**

---

# 51. Navigation and Filters

The system shall support the hierarchy:

**Academic Year → Semester → Year → Branch → Section → Batch**

Authorised users may switch between academic years and semesters according to access rights.

The active context may be displayed as:

**2026–27 | IV Year | Semester II**

---

# 52. Search

Global search may support:

**Batch, student, Mentor, Reviewer, problem title and project records.**

Students shall be restricted to their own project context.

Reviewers shall be restricted to assigned Batches.

Mentors shall primarily manage their own Batches, while Mentors assigned to the same Section may view other Section Batches as permitted.

Head of Projects and Admin have broader access.

---

# 53. File Management

Students may upload and replace permitted project files.

General project/review files may retain version history.

Every uploaded file shall record:

**Uploader + Upload timestamp**

Download tracking is not required.

The application shall not impose special file-type restrictions.

File size shall be limited only by server/storage capability.

---

# 54. Notifications

Notifications shall be **in-app only**.

Notifications may cover:

**Review publication, schedule changes, returned corrections, result release, unresolved issues and relevant deadlines.**

Opening a notification shall mark it as read.

Users may clear notifications from their personal notification view.

The system shall show an unread notification count.

---

# 55. Announcements

The Head of Projects may publish read-only announcements.

Announcements may target:

**all users, Branches, Sections, Mentor groups or Reviewer groups.**

Attachments may be included.

Users cannot reply.

Announcements require no expiry date.

The Head may edit or delete announcements.

Unread announcements shall be indicated.

---

# 56. Audit Log

The system shall maintain an audit log for **major academic and administrative actions**.

Routine login/logout events do not need to be recorded.

Admin shall have access to the audit log.

Admin's Super User actions shall also be auditable where appropriate.

---

# 57. Export and Reporting

The Head of Projects/Admin may export relevant data to **Excel and PDF**, including review results, project information and rankings.

A Head of Department may export only an Excel of every Batch on the HoD home page, and an Excel or printable page of one Section's students, for assigned branches, without marks or rankings. Each export is audited.

Manual full system-data export/backup shall be supported.

Automatic backup is not required.

Admin may restore the system from a full backup (BR-309).

The designated Admin may lock the whole system and its database in an emergency, and is the only person who can unlock it (BR-329 to BR-332).

---

# 58. Technical Requirements

The system shall be:

**Web based**  
**Responsive for desktop, tablet and mobile browsers**  
**Hosted on a college-local server**  
**Accessible only through authorised college LAN/Wi-Fi**  
**Unavailable from the public internet**

The initial design shall support approximately **100 concurrent users**.

---

# 59. Access Model

The system shall use role-based access control.

Admin is the Super User.

The Head of Projects controls academic administration.

Mentors control their assigned project supervision.

Reviewers control their assigned independent evaluations.

Students are restricted to their authorised Batch/project information.

A Head of Department sees the Sections of assigned branches, their Mentors, Batches and students, and opens any of those Batches' project pages read-only, released marks included. The HoD contacts Mentors outside the system and exports Excel and printable reports of that scope only (Business Rules §44).

Historical and archived access shall follow academic-year and role rules.

---

# 60. Configurable Parameters

The following shall remain configurable rather than hard-coded:

| Parameter |
|---|
| Milestone count and names per semester |
| Milestone deadlines |
| Number of reviews per semester |
| Rubric criteria |
| Mentor/Reviewer rubric structure |
| Mentor–Reviewer score weightage |
| Review-score combination formula |
| Review document checklist |
| Final submission checklist |
| Review dates, sessions and venues |
| Reviewer assignments |
| Review evaluation deadlines |
| Expected TRL targets |
| Final ranking weightages |
| Semester-specific review/ranking configuration |

---

# 61. Core Business Constraints

The system shall enforce the following essential controls:

1. Only one academic year may be active.
2. Every academic year contains two sequential semester projects.
3. Semester II cannot begin until Semester I is fully completed.
4. Batch size is 2–6 students.
5. Batch members must share the same Year, Semester, Branch and Section.
6. One student cannot belong to two Batches in the same semester.
7. Batch numbers must be unique within a Section.
8. Batch composition becomes permanently locked after the first formal review begins.
9. Mentor and Reviewer cannot be the same person for the same Batch.
10. Review scheduling shall prevent resource conflicts.
11. Review marks must come through rubrics.
12. Students cannot see marks before official Section-wise result release.
13. Unresolved Mentor–Reviewer Milestone/TRL disputes give zero Milestone and TRL ranking contribution.
14. Such unresolved issues block Section result release, final project completion, final ranking freeze and academic-year archiving.
15. Final ranking uses Review Marks + TRL + Milestone Progress with total weightage of 100%.
16. Final ranking freezes after Mentor approval of final project submission.
17. Semester I and Semester II rankings remain independent.
18. Archived academic records are read-only.
19. Users are automatically logged out after 15 minutes of inactivity.
20. Normal access is restricted to the college local network.

---

## 62. Baseline Status

This specification is sufficiently complete to begin **system modelling and design**.

The following items are intentionally left as configuration rather than unresolved requirements: exact review-weightage formula, actual rubric criteria, actual milestone schedules, document checklists, review dates, review venues and semester-specific ranking percentages.

---

## 63. Project Reports Catalogue (Amendment, 21 December 2026)

Ten scoped project reports with shared filters, pagination, Excel export and Print / Save as PDF are added (see `project-reports-plan.md`):

- **Common reports (3)** — **Project Profile** (including overall semester Batch Rank for permitted projects only), **Technology Readiness** (TRL 1–9 grouped counts), and **Achievements** (distinct verified project-linked Papers, Patents, Competitions and Other counts). Available to Mentor, Reviewer, Head of Projects, Admin and HoD.
- **Performance reports (4)** — Branch-wise, Year-wise, Section-wise and Mentor-wise Performance with 12 agreed measures. Available to Head of Projects, Admin and HoD.
- **Analysis reports (3)** — Domain-wise, Technology-wise and Project Type Analysis with Projects, Share, Completed, Average TRL and Achievements. Available to Head of Projects, Admin and HoD.

Students receive no access. Multi-role users switching between Mentor and Reviewer see only the selected role's permitted project set. General export (`report.export`) remains restricted to Admin and Head of Projects, standalone Rankings permissions remain unchanged, and HoD exports are audited under `hod.export`.

---

## 64. Saved Projects (Amendment, 23 December 2026)

Every role gets a **Saved Projects** page with three tabs: **Bookmarks** (private notes), **Following** (in-app notices by kind of update) and **Shortlists** (named lists with remarks, created by staff and shared by choice). Bookmark, Follow and Add to shortlist are offered on the project page and in project lists. Rules: BR-338 to BR-342.
