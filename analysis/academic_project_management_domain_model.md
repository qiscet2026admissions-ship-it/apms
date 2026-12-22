# Academic Project Management System
## Domain Model / ER Model

---

# 1. Purpose

This document defines the core data entities and relationships required to implement the Academic Project Management System.

The model is intentionally technology-independent. It describes **what data must exist and how it relates**, before deciding PostgreSQL/MySQL tables, keys, indexes, APIs or code structure.

---

# 2. High-Level Domain Structure

```text
AcademicYear
    │
    ├── SemesterProject
    │      │
    │      ├── SectionOffering
    │      │      ├── MentorAssignment
    │      │      └── Batch
    │      │             ├── BatchMember
    │      │             ├── Project
    │      │             ├── MilestoneProgress
    │      │             ├── ProgressLog
    │      │             ├── Discussion
    │      │             ├── ReviewAssignment
    │      │             └── FinalSubmission
    │      │
    │      ├── MilestoneDefinition
    │      ├── Review
    │      │      ├── ReviewSession
    │      │      ├── Rubric
    │      │      ├── ReviewerAssignment
    │      │      ├── ReviewSubmission
    │      │      ├── Evaluation
    │      │      └── ResultRelease
    │      │
    │      └── RankingConfiguration
    │
    └── Archive State
```

---

# 3. User Domain

## 3.1 User

Represents every person who can log in.

### Important Attributes

- User ID
- Login ID
- Password hash
- Name
- Email
- Phone
- Profile photo
- Account status
- First-login-password-change flag
- Created date
- Last updated date

### Relationships

One User may have one or more Roles.

---

# 4. Role

Represents system authority.

### Standard Roles

- Admin
- Head of Projects
- Mentor
- Reviewer
- Student

### Relationship

```text
User M:N Role
```

A faculty user may therefore be both Mentor and Reviewer.

---

# 5. Student

Extends the User identity with student-specific information.

### Attributes

- Student ID
- User ID
- Roll Number
- Branch
- Year
- Semester
- Section
- Student Status

### Status

- Active
- Detained
- Discontinued
- Passed Out
- Inactive

### Relationships

A Student may participate in one Batch per Semester Project.

---

# 6. Faculty

Extends User with faculty-specific information.

### Attributes

- Faculty ID
- User ID
- Employee ID
- Department ID
- Faculty Status

### Status

- Active
- Inactive
- Retired
- Left Institution

### Relationships

Faculty may act as:

- Mentor
- Reviewer
- Head of Projects
- Admin, if authorised

---

# 7. Department

Represents academic Departments.

### Attributes

- Department ID
- Department Name
- Department Code
- Active status

### Relationships

One Department may have:

- many Faculty
- many Branches

---

# 8. Branch

Represents academic Branch/programme stream.

### Attributes

- Branch ID
- Branch Name
- Branch Code
- Department ID
- Active status

### Relationships

```text
Department 1:N Branch
Branch 1:N Students
Branch 1:N SectionOffering
```

---

# 9. AcademicYear

Represents one academic cycle.

Example:

`2026–27`

### Attributes

- Academic Year ID
- Name
- Start Year
- End Year
- Status
- Activated At
- Archived At

### Status

- Draft
- Active
- Archived

### Rules

Only one AcademicYear may be Active.

### Relationships

```text
AcademicYear 1:N SemesterProject
```

Normally exactly two SemesterProject records exist.

---

# 10. SemesterProject

Represents one project semester within an Academic Year.

Examples:

- Semester I / Project 1
- Semester II / Project 2

### Attributes

- Semester Project ID
- Academic Year ID
- Semester Number
- Project Number
- Status
- Activation Date
- Completion Date

### Possible Status

- Configuration
- Active
- Completed
- Read Only

### Rules

Each AcademicYear shall have:

- Semester I
- Semester II

Semester II depends on Semester I completion.

---

# 11. Year Definition

Represents academic Year values.

Examples:

- I Year
- II Year
- III Year
- IV Year

### Attributes

- Year ID
- Year Number
- Display Name

This is a master entity rather than storing free-text Year values throughout the database.

---

# 12. Section

Represents Section labels.

Examples:

- I
- II
- III
- IV

### Attributes

- Section ID
- Section Code
- Display Name
- Active status

---

# 13. SectionOffering

This is an important entity.

It represents a particular academic cohort within one Semester Project.

Example:

`2026–27 | Semester I | IV Year | CSE | Section II`

### Attributes

- Section Offering ID
- Semester Project ID
- Year ID
- Branch ID
- Section ID
- Batch Formation Status

### Relationships

```text
SemesterProject 1:N SectionOffering
Year 1:N SectionOffering
Branch 1:N SectionOffering
Section 1:N SectionOffering
```

### Why It Is Needed

Without this entity, Year, Semester, Branch and Section values would have to be repeated across many tables.

---

# 14. StudentEnrollment

Represents a student's membership in a SectionOffering.

### Attributes

- Enrollment ID
- Student ID
- Section Offering ID
- Eligibility Status
- Joined Date

### Relationships

```text
Student 1:N StudentEnrollment
SectionOffering 1:N StudentEnrollment
```

This allows Semester I and Semester II student eligibility to be handled independently.

---

# 15. MentorAssignment

Links faculty to a SectionOffering as Mentor.

### Attributes

- Mentor Assignment ID
- Faculty ID
- Section Offering ID
- Assigned Date
- Active flag

### Relationships

```text
Faculty 1:N MentorAssignment
SectionOffering 1:N MentorAssignment
```

A Section may therefore have several Mentors.

---

# 16. Batch

Represents one student project Batch.

### Attributes

- Batch ID
- Section Offering ID
- Mentor Assignment ID
- Batch Number
- Batch Leader Student ID
- Formation Status
- Finalised Date
- Locked Date

### Status

- Forming
- Finalised
- Locked

### Constraints

Batch Number must be unique within a SectionOffering.

Batch size must be between 2 and 6.

---

# 17. BatchMember

Links Students to Batches.

### Attributes

- Batch Member ID
- Batch ID
- Student Enrollment ID
- Joined Date

### Constraints

A StudentEnrollment may belong to only one Batch.

### Relationship

```text
Batch 1:N BatchMember
```

---

# 18. BatchFinalisationConfirmation

Used because all Section Mentors must confirm Batch finalisation.

### Attributes

- Confirmation ID
- Section Offering ID
- Mentor Assignment ID
- Confirmed
- Confirmed At

### Purpose

Batch formation becomes final only when every required Mentor has confirmed.

---

# 19. Project

Represents the actual semester project undertaken by a Batch.

### Attributes

- Project ID
- Batch ID
- Approved Title
- Approved Problem Description
- Approved Objectives
- Approved Scope
- Current TRL
- Status
- Completion Date

### Status

- Active
- Final Submission
- Completed

### Relationship

```text
Batch 1:1 Project
```

---

# 20. ProjectDefinitionChange

Stores field-by-field proposals made before whole-document review (20.1). No new rows are added; decided rows stay as history.

### Attributes

- Change ID
- Project ID
- Proposed By User ID
- Field Changed
- Previous Value
- Proposed Value
- Decision
- Reviewed By
- Decision Date

### Decision

- Pending
- Approved
- Rejected

---

# 20.1 Problem definition document

The approved definition stays on the Project. Proposals are whole documents.

- ProblemDraft is one shared working copy per Project, with a revision, a state (editing, sent, closed) and the approved text it started from.
- ProblemDraftSection holds one section's text with its own revision and last contributor. A competing edit of the same section revision is kept as a ProblemDraftConflict until the Batch chooses one.
- ProblemSubmission is a numbered version sent by the Batch Leader: awaiting, withdrawn, returned or approved, with the deciding actor, the overall feedback and the final approved text.
- ProblemVersion is the history: grouped draft edits, restores, sends, withdrawals, returns, approvals (marking the Mentor's edits) and the Mentor's direct edits.

---

# 21. MilestoneDefinition

Defines milestones for a Semester Project.

### Attributes

- Milestone Definition ID
- Semester Project ID
- Sequence Number
- Name
- Description
- Default Deadline
- Active

### Relationship

```text
SemesterProject 1:N MilestoneDefinition
```

---

# 22. MilestoneProgress

Tracks milestone state for each Project.

### Attributes

- Milestone Progress ID
- Project ID
- Milestone Definition ID
- Status
- Effective Deadline
- Approved By
- Approved At
- Student Note

### Status

- Pending
- Approved

**Overdue should preferably be derived from:**

```text
Current time > Effective Deadline
AND Status != Approved
```

rather than permanently stored as a separate state.

---

# 22.1 Milestone deliverables

Evidence hangs off MilestoneProgress. Pending and Approved remain the only stored progress states. Draft, submitted, changes requested and awaiting Mentor are derived.

- DeliverableRequirement belongs to MilestoneDefinition: name, instructions, kind, formats, size limit, required flag, optional template, order.
- DeliverableDraft is one shared working copy per progress, with one item per requirement and a revision. A competing edit of the same item revision is kept until the Batch chooses one.
- DeliverableSubmission is a numbered formal version. The first complete version records whether it was on time. Later corrections do not change that.
- DeliverableItemOutcome records accepted or correction against a submitted item.
- MilestoneDecision records approval, return, exception or revocation, including the actor and reason.
- MentorReviewDraft holds the assigned Mentor's private marks for one version. The Batch sees them only when the Mentor returns or approves.
- EvidenceUse points at the same stored file when a review, final submission or challenge reuses an approved deliverable.

---

# 23. MilestoneDeadlineExtension

Stores global or Batch-specific extensions.

### Attributes

- Extension ID
- Milestone Definition ID
- Project ID, nullable for global extension
- New Deadline
- Set By
- Set At

---

# 24. ProgressLog

Represents a Mentor's project-hour entry.

### Attributes

- Progress Log ID
- Project ID
- Mentor ID
- Work Completed
- Pending Work
- Issues
- Next Action
- Created At
- Updated At

---

# 25. ProgressComment

Comments attached to ProgressLog.

### Attributes

- Progress Comment ID
- Progress Log ID
- Author User ID
- Comment
- Created At
- Updated At

### Rules

Author may edit/delete own comment.

---

# 26. ProjectDiscussion

Represents permanent Batch–Mentor discussion messages.

### Attributes

- Discussion ID
- Project ID
- Author User ID
- Message
- Created At

### Rules

Messages cannot be edited or deleted after posting.

---

# 27. Review

Represents a formal review stage.

### Attributes

- Review ID
- Semester Project ID
- Review Number
- Display Name
- Evaluation Deadline
- Status
- Published At

### Example

```text
Review 1
Review 2
Review 3
```

### Status

- Configuration
- Published
- Evaluation Open
- Evaluation Closed
- Completed

---

# 28. ReviewSession

Represents one 120-minute review session.

### Attributes

- Review Session ID
- Review ID
- Section Offering ID
- Review Date
- Start Time
- End Time
- Venue ID
- Status

### Status

- Scheduled
- Cancelled
- Completed

### Rules

Each ReviewSession belongs to exactly one SectionOffering.

---

# 29. Venue

Represents review venue.

### Attributes

- Venue ID
- Venue Name
- Location
- Active status

---

# 30. ReviewBatchSession

Connects Batches with ReviewSessions.

### Attributes

- Review Batch Session ID
- Review Session ID
- Batch ID

### Relationship

```text
ReviewSession M:N Batch
```

through ReviewBatchSession.

---

# 31. ReviewerAssignment

Assigns a Reviewer to one Batch for one Review.

### Attributes

- Reviewer Assignment ID
- Review ID
- Batch ID
- Reviewer Faculty ID
- Assigned Date
- Active

### Constraint

Reviewer Faculty ID must differ from the Batch Mentor.

---

# 32. Rubric

Represents a review evaluation rubric.

### Attributes

- Rubric ID
- Review ID
- Evaluator Type
- Name
- Status

### Evaluator Type

- Common
- Mentor
- Reviewer

### Status

- Draft
- Published
- Locked

---

# 33. RubricCriterion

Defines one rubric criterion.

### Attributes

- Criterion ID
- Rubric ID
- Sequence Number
- Criterion Name
- Criterion Type
- Maximum Marks

### Criterion Type

- Group
- Individual

---

# 34. ReviewDocumentRequirement

Defines documents expected for one Review.

### Attributes

- Requirement ID
- Review ID
- Document Name
- Required flag
- Sequence Number

---

# 35. ReviewSubmission

Represents a Batch's uploaded file for a review requirement.

### Attributes

- Review Submission ID
- Review ID
- Batch ID
- Requirement ID
- Current Version ID

---

# 36. FileRecord

Generic file metadata.

### Attributes

- File ID
- File Name
- Storage Path
- MIME Type
- File Size
- Uploaded By
- Uploaded At

---

# 37. FileVersion

Stores review file versions.

### Attributes

- File Version ID
- Review Submission ID
- File ID
- Version Number
- Uploaded By
- Uploaded At

### Relationship

```text
ReviewSubmission 1:N FileVersion
```

---

# 38. Evaluation

Represents one Mentor or Reviewer evaluation of one Batch.

### Attributes

- Evaluation ID
- Review ID
- Batch ID
- Evaluator Faculty ID
- Evaluator Type
- Rubric ID
- Status
- Overall Remark
- Original Draft Creator ID
- Final Submitter ID
- Submitted At
- Locked At

### Evaluator Type

- Mentor
- Reviewer

### Status

- Draft
- Submitted
- Reopened
- Locked

---

# 39. StudentReviewAttendance

Stores whether an individual student was absent.

### Attributes

- Attendance ID
- Review ID
- Batch Member ID
- Attendance Status

### Values

- Present
- AB

---

# 40. EvaluationScore

Stores individual rubric marks.

### Attributes

- Evaluation Score ID
- Evaluation ID
- Criterion ID
- Batch Member ID, nullable for group-level criteria
- Score
- Is AB

### Group Criterion

Batch Member ID may be null and score applies to the Batch.

### Individual Criterion

Batch Member ID identifies the student.

---

# 41. EvaluationSubmissionSnapshot

Important for traceability.

Stores which review-document file versions existed when an evaluation was submitted.

### Attributes

- Snapshot ID
- Evaluation ID
- Review Submission ID
- File Version ID

### Purpose

This ensures that if students later replace a file, the system can still identify exactly which version the evaluator assessed.

---

# 42. MilestoneTRLChallenge

Represents Reviewer disagreement with Mentor Milestone/TRL values.

### Attributes

- Challenge ID
- Review ID
- Project ID
- Reviewer Assignment ID
- Status
- Resolution Deadline
- Final Milestone ID
- Final TRL
- Resolved At

### Status

- Unresolved
- Resolved

---

# 43. MilestoneTRLProposal

Stores active Mentor/Reviewer proposals.

### Attributes

- Proposal ID
- Challenge ID
- Proposed By Faculty ID
- Proposed Milestone ID
- Proposed TRL
- Proposed At

### Rules

Resolution occurs automatically when current Mentor and Reviewer proposals match exactly.

---

# 44. ResultRelease

Tracks Section-wise review release.

### Attributes

- Result Release ID
- Review ID
- Section Offering ID
- Released
- Released By
- Released At

### Constraint

Release is permitted only when:

- required evaluations complete
- no blocking dispute exists

---

# 45. RankingConfiguration

Stores semester-level ranking configuration.

### Attributes

- Ranking Configuration ID
- Semester Project ID
- Review Component Weight
- TRL Weight
- Milestone Weight
- Review Combination Method

### Constraint

```text
Review Weight + TRL Weight + Milestone Weight = 100
```

---

# 46. ReviewWeight

Supports different numbers of reviews.

### Attributes

- Review Weight ID
- Ranking Configuration ID
- Review ID
- Weight

This entity prevents the system from assuming a fixed number of reviews.

---

# 47. RankingSnapshot

Final ranking normally remains dynamic, so storing every recalculation is unnecessary.

A snapshot is useful when ranking is frozen.

### Attributes

- Ranking Snapshot ID
- Semester Project ID
- Ranking Type
- Frozen At

### Ranking Type

- Student
- Batch

---

# 48. StudentRankingResult

Stores frozen final Student ranking.

### Attributes

- Ranking Snapshot ID
- Student ID
- Batch ID
- Score
- Individual Component Score
- Rank

---

# 49. BatchRankingResult

Stores frozen final Batch ranking.

### Attributes

- Ranking Snapshot ID
- Batch ID
- Score
- Group Component Score
- Rank

---

# 50. FinalSubmissionChecklist

Defines semester final-submission requirements.

### Attributes

- Checklist Item ID
- Semester Project ID
- Item Name
- Required
- Sequence Number

---

# 51. FinalSubmission

Represents Batch final project submission.

### Attributes

- Final Submission ID
- Project ID
- Submitted At
- Submitted By
- Status
- Is Late
- Mentor Comment
- Approved By
- Approved At

### Status

- Submitted
- Returned
- Resubmitted
- Approved

---

# 52. FinalSubmissionFile

Represents current final files.

### Attributes

- Final Submission File ID
- Final Submission ID
- Checklist Item ID
- File ID

Only the latest current version needs to be retained before approval.

Approved files become locked.

---

# 53. Notification

Represents user-specific in-app notifications.

### Attributes

- Notification ID
- User ID
- Notification Type
- Title
- Message
- Related Entity
- Related Entity ID
- Created At
- Read At
- Cleared At

---

# 54. Announcement

Represents Head announcements.

### Attributes

- Announcement ID
- Created By
- Title
- Message
- Created At
- Updated At
- Active

---

# 55. AnnouncementTarget

Defines announcement audience.

### Attributes

- Announcement Target ID
- Announcement ID
- Target Type
- Target ID

### Target Type

Examples:

- All
- Branch
- Section
- Mentor
- Reviewer

---

# 56. AnnouncementRead

Tracks unread/read announcement state.

### Attributes

- Announcement ID
- User ID
- Read At

---

# 57. AuditLog

Stores significant actions.

### Attributes

- Audit ID
- User ID
- Action
- Entity Type
- Entity ID
- Old Value
- New Value
- Timestamp

### Examples

- Head changed Reviewer
- Evaluation reopened
- Result released
- Final submission approved
- Academic year archived
- Admin performed Super User modification

---

# 58. Important Cardinalities

```text
AcademicYear 1 —— 2 SemesterProject

SemesterProject 1 —— N SectionOffering

SectionOffering 1 —— N StudentEnrollment

SectionOffering 1 —— N MentorAssignment

SectionOffering 1 —— N Batch

Batch 1 —— 2..6 BatchMember

Batch 1 —— 1 Project

Project 1 —— N MilestoneProgress

Project 1 —— N ProgressLog

Project 1 —— N ProjectDiscussion

SemesterProject 1 —— N MilestoneDefinition

SemesterProject 1 —— N Review

Review 1 —— N ReviewSession

ReviewSession N —— N Batch

Review 1 —— N ReviewerAssignment

Review 1 —— N Rubric

Rubric 1 —— N RubricCriterion

Batch + Review —— Mentor Evaluation

Batch + Review —— Reviewer Evaluation

Evaluation 1 —— N EvaluationScore

Project 1 —— N MilestoneTRLChallenge

Review + SectionOffering —— 0..1 ResultRelease

SemesterProject 1 —— 1 RankingConfiguration

Project 1 —— 0..1 FinalSubmission
```

---

# 59. Core Uniqueness Constraints

The database design should enforce at least:

```text
AcademicYear.name UNIQUE

Student.roll_number UNIQUE

Faculty.employee_id UNIQUE

SectionOffering:
UNIQUE (
    semester_project_id,
    year_id,
    branch_id,
    section_id
)

Batch:
UNIQUE (
    section_offering_id,
    batch_number
)

BatchMember:
UNIQUE (
    student_enrollment_id
)

ReviewerAssignment:
UNIQUE (
    review_id,
    batch_id
)

ResultRelease:
UNIQUE (
    review_id,
    section_offering_id
)

Evaluation:
UNIQUE (
    review_id,
    batch_id,
    evaluator_type
)
```

---

# 60. Important Derived Values

Some values should be calculated instead of unnecessarily stored.

### Overdue Milestone

```text
deadline < current time
AND milestone != Approved
```

### Milestone Completion Percentage

```text
approved milestones / total configured milestones × 100
```

### TRL Percentage

```text
current TRL / 9 × 100
```

### Batch Size

Count of BatchMember records.

### Evaluation Total

Sum of applicable EvaluationScore records.

### Review Ranking

Calculated from released Sections only.

### Final Ranking

Calculated from:

```text
Review Marks
+ TRL Contribution
+ Milestone Progress Contribution
```

until frozen.

---

# 61. Data Ownership Boundary

The hierarchy of data ownership should be:

```text
AcademicYear
   ↓
SemesterProject
   ↓
SectionOffering
   ↓
Batch
   ↓
Project
```

Review configuration belongs primarily to:

```text
SemesterProject
```

while review sessions and release operate at:

```text
SectionOffering
```

and actual evaluation occurs at:

```text
Review + Batch
```

This separation is critical to avoid duplicating review configuration for every Batch.

---

# 62. Recommended Next Step

This domain model is sufficiently defined to proceed to the **logical relational database schema**.

The next design stage should convert every entity into concrete tables with:

- Primary Keys
- Foreign Keys
- Data types
- NOT NULL rules
- UNIQUE constraints
- CHECK constraints
- indexes
- deletion/update behaviour
- audit fields

After that, the database schema can be converted directly into PostgreSQL/MySQL SQL.

---

# 63. Head of Department Entities

### HodAppointment

Links one dedicated HoD login to one existing faculty member, so faculty are never duplicated.

- User ID (unique; the dedicated HoD login)
- Faculty ID (unique; must be active)
- Created by, created at, updated at

### HodBranchAssignment

One current branch of an HoD.

- Appointment ID
- Branch ID (unique: at most one current HoD per branch)
- Assigned by, assigned at

Cardinalities: an HoD appointment has zero or more branch assignments. A branch has zero or one. A Prime Batch's participating branches are derived from its members' branches, not stored.
