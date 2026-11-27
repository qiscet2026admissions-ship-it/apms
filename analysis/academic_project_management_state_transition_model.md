# Academic Project Management System
## State Transition Model

---

# 1. Purpose

The State Transition Model defines the valid states of major system entities and the events that move them from one state to another.

It is especially important for entities whose actions must be restricted according to lifecycle stage.

The major state-controlled entities are:

- Academic Year
- Semester Project
- Section Batch Formation
- Batch
- Project
- Milestone
- Review
- Evaluation
- Milestone–TRL Challenge
- Final Submission
- Ranking

---

# 2. Academic Year State Model

### States

- Draft
- Active
- Archived

```mermaid
stateDiagram-v2
    [*] --> Draft

    Draft --> Active : Activate academic year
    Active --> Archived : Archive academic year
    Archived --> Active : Unarchive

    Draft --> Draft : Edit configuration
    Active --> Active : Run Semester I / II

    Archived --> [*]
```

### Draft → Active

Allowed only when:

- previous academic year is archived
- mandatory configuration is complete
- Semester I setup is ready

### Active → Archived

Allowed only when:

- Semester I is completed
- Semester II is completed
- all projects are completed
- all review results are released
- no unresolved Milestone/TRL issues remain

### Archived

All academic records become read-only.

Head of Projects and Admin retain authorised access.

---

# 3. Semester Project State Model

### States

- Configuration
- Active
- Completed
- Read Only

```mermaid
stateDiagram-v2
    [*] --> Configuration

    Configuration --> Active : Activate semester
    Active --> Completed : Completion conditions satisfied
    Completed --> ReadOnly : Next semester starts / semester closed

    ReadOnly --> [*]
```

### Semester I Activation

Semester I may become Active after Academic Year activation.

### Semester II Activation

Semester II may become Active only when Semester I is fully completed.

### Active → Completed

Requires:

- all Batches completed
- all relevant review results released
- no unresolved disputes

### Read Only

No academic modifications are permitted.

---

# 4. Section Batch Formation State Model

### States

- Open
- Finalised
- Locked

```mermaid
stateDiagram-v2
    [*] --> Open

    Open --> Finalised : All students assigned + all Mentors confirm
    Finalised --> Open : Mentors jointly reopen before Review 1
    Finalised --> Locked : Review 1 begins

    Locked --> [*]
```

### Open

Mentors may:

- create Batches
- assign students
- change Batch numbers
- select Batch Leaders
- rearrange their own students

### Finalised

Batch structure is accepted but may still be reopened before Review 1.

### Locked

Occurs once Review 1 begins.

Batch composition cannot be changed for the rest of the semester.

---

# 5. Batch State Model

### States

- Forming
- Finalised
- Locked

```mermaid
stateDiagram-v2
    [*] --> Forming

    Forming --> Finalised : Section formation confirmed
    Finalised --> Forming : Reopened before Review 1
    Finalised --> Locked : Review 1 begins

    Locked --> [*]
```

### Constraints

A Batch must contain:

- minimum 2 students
- maximum 6 students

All students must belong to the same:

- Year
- Semester
- Branch
- Section

---

# 6. Project State Model

### States

- Active
- Final Submission
- Completed

```mermaid
stateDiagram-v2
    [*] --> Active

    Active --> FinalSubmission : Final review results released
    FinalSubmission --> Active : Final submission returned if workflow requires project correction
    FinalSubmission --> Completed : Mentor approves final submission

    Completed --> [*]
```

### Active

Allows:

- problem updates with approval
- milestone progress
- TRL updates
- project-hour logs
- reviews
- project discussion

### Final Submission

Students submit final project files.

Mentor may:

- return for correction
- approve submission

### Completed

The following become locked:

- project title
- objectives
- scope
- milestones
- TRL
- final files

Final ranking freezes.

---

# 7. Milestone State Model

### Stored States

- Pending
- Approved

### Derived State

- Overdue

```mermaid
stateDiagram-v2
    [*] --> Pending

    Pending --> Approved : Mentor approves
    Approved --> Pending : Mentor revokes approval

    Pending --> Pending : Deadline passes / display Overdue
```

### Important Rule

Overdue is preferably **derived**, not stored as a permanent state.

```text
If:
current_time > effective_deadline
AND status = Pending

Display:
Overdue
```

### Pending → Approved

Allowed only when preceding milestone has already been approved.

### Approved → Pending

Mentor may revoke approval.

---

# 8. TRL State Model

TRL is not a normal state machine because the Mentor may move freely between levels.

### States

```text
TRL 1
TRL 2
TRL 3
TRL 4
TRL 5
TRL 6
TRL 7
TRL 8
TRL 9
```

```mermaid
stateDiagram-v2
    [*] --> TRL1

    TRL1 --> TRL2
    TRL2 --> TRL3
    TRL3 --> TRL4
    TRL4 --> TRL5
    TRL5 --> TRL6
    TRL6 --> TRL7
    TRL7 --> TRL8
    TRL8 --> TRL9

    TRL9 --> TRL8
    TRL8 --> TRL7
    TRL7 --> TRL6
    TRL6 --> TRL5
    TRL5 --> TRL4
    TRL4 --> TRL3
    TRL3 --> TRL2
    TRL2 --> TRL1
```

The Mentor may also skip intermediate levels.

Examples:

```text
TRL 2 → TRL 5
TRL 6 → TRL 3
```

Therefore implementation should validate only:

```text
1 <= TRL <= 9
```

rather than forcing one-level transitions.

---

# 9. Review State Model

### States

- Configuration
- Published
- Evaluation Open
- Evaluation Closed
- Completed

```mermaid
stateDiagram-v2
    [*] --> Configuration

    Configuration --> Published : Head publishes Review
    Published --> EvaluationOpen : Review becomes evaluable
    EvaluationOpen --> EvaluationClosed : Evaluation deadline reached
    EvaluationClosed --> EvaluationOpen : Head reopens with new deadline
    EvaluationClosed --> Completed : All Section result processes completed

    Completed --> [*]
```

### Configuration

Head can modify:

- rubric
- Reviewer allocation
- review documents
- schedule
- venue
- deadline

### Published

Schedule and rubric become visible.

### Evaluation Open

Mentor and Reviewer may submit evaluations.

### Evaluation Closed

New evaluation submission is blocked.

Head may reopen.

### Completed

Review activity is finished for the semester.

---

# 10. Review Session State Model

### States

- Scheduled
- Cancelled
- Completed

```mermaid
stateDiagram-v2
    [*] --> Scheduled

    Scheduled --> Cancelled : Head cancels session
    Scheduled --> Completed : Session finished

    Cancelled --> Scheduled : Rescheduled as active session

    Completed --> [*]
```

---

# 11. Evaluation State Model

### States

- Draft
- Submitted
- Locked
- Reopened

```mermaid
stateDiagram-v2
    [*] --> Draft

    Draft --> Submitted : Evaluator submits
    Submitted --> Locked : Submission finalised

    Locked --> Reopened : Head grants correction
    Reopened --> Submitted : Evaluator resubmits
    Submitted --> Locked

    Locked --> [*]
```

### Draft

Evaluator may:

- enter partial marks
- edit marks
- add optional remarks

Auto-save is permitted.

### Submitted

System validates:

- required rubric marks
- absent student handling
- mark limits

### Locked

Evaluator cannot edit.

### Reopened

Concerned evaluator may correct marks and resubmit.

---

# 12. Milestone–TRL Challenge State Model

### States

- No Challenge
- Unresolved
- Resolved

```mermaid
stateDiagram-v2
    [*] --> NoChallenge

    NoChallenge --> Unresolved : Reviewer raises issue
    Unresolved --> Unresolved : Mentor/Reviewer revise proposals
    Unresolved --> Resolved : Both proposals match

    Resolved --> [*]
```

### Unresolved Effects

While status is Unresolved:

- Milestone ranking contribution = 0
- TRL ranking contribution = 0
- affected Section result release is blocked
- final project completion is blocked
- final ranking freeze is blocked
- academic-year archive is blocked

### Resolved

Occurs automatically when Mentor and Reviewer proposals match exactly.

Final agreed values become active.

---

# 13. Final Submission State Model

### States

- Not Open
- Submitted
- Returned
- Resubmitted
- Approved

```mermaid
stateDiagram-v2
    [*] --> NotOpen

    NotOpen --> Submitted : Final review results released + Student submits
    Submitted --> Returned : Mentor requests correction
    Returned --> Resubmitted : Student submits corrected files
    Resubmitted --> Returned : Mentor requests further correction
    Submitted --> Approved : Mentor approves
    Resubmitted --> Approved : Mentor approves

    Approved --> [*]
```

### Not Open

Final submission cannot be performed before the final configured review result is released.

### Submitted / Resubmitted

Mentor evaluates the final project files.

### Returned

Student may replace the latest files.

### Approved

- files locked
- project completed
- milestones locked
- TRL locked
- project definition locked
- ranking frozen

---

# 14. Result Release State Model

Result release is controlled per:

**Review + Section**

### States

- Not Ready
- Ready
- Released

```mermaid
stateDiagram-v2
    [*] --> NotReady

    NotReady --> Ready : Evaluations complete + no unresolved disputes
    Ready --> NotReady : Blocking condition appears before release
    Ready --> Released : Head releases Section result

    Released --> [*]
```

### Not Ready

Possible reasons:

- Mentor evaluation missing
- Reviewer evaluation missing
- unresolved Milestone/TRL challenge

### Ready

All release conditions are satisfied.

### Released

Students may view marks and the Section enters the ranking calculation.

---

# 15. Ranking State Model

### States

- Unavailable
- Dynamic
- Frozen

```mermaid
stateDiagram-v2
    [*] --> Unavailable

    Unavailable --> Dynamic : First eligible Section result released
    Dynamic --> Dynamic : Additional results / TRL / milestones change
    Dynamic --> Frozen : Final submission approved

    Frozen --> [*]
```

### Dynamic

Ranking may change because of:

- additional Section result releases
- Milestone progress
- TRL changes
- resolved disputes

### Frozen

Occurs after final project approval.

Frozen ranking must not be recalculated manually.

---

# 16. Notification State Model

### States

- Unread
- Read
- Cleared

```mermaid
stateDiagram-v2
    [*] --> Unread

    Unread --> Read : User opens Notification
    Unread --> Cleared : User clears Notification
    Read --> Cleared : User clears Notification

    Cleared --> [*]
```

---

# 17. Student Account State Model

### Main States

- Active
- Detained
- Inactive
- Discontinued
- Passed Out

```mermaid
stateDiagram-v2
    [*] --> Active

    Active --> Detained
    Detained --> Active

    Active --> Inactive
    Inactive --> Active

    Active --> Discontinued
    Active --> PassedOut

    Discontinued --> [*]
    PassedOut --> [*]
```

### Rules

Detained:
- excluded from promotion and Batch allocation

Inactive:
- may be reactivated

Discontinued:
- permanently disabled

Passed Out:
- permanently disabled

---

# 18. Faculty Account State Model

### States

- Active
- Inactive
- Retired
- Left Institution

```mermaid
stateDiagram-v2
    [*] --> Active

    Active --> Inactive : Duties cleared
    Inactive --> Active : Reactivation

    Active --> Retired : Duties cleared
    Active --> LeftInstitution : Duties cleared

    Retired --> [*]
    LeftInstitution --> [*]
```

Faculty cannot leave Active state while active Mentor/Reviewer assignments remain unresolved.

---

# 19. State Transition Responsibility Matrix

| Entity | Primary State Controller |
|---|---|
| Academic Year | Head of Projects |
| Semester Project | Head of Projects/System |
| Section Batch Formation | Mentors/System |
| Batch | Mentors/System |
| Project | Mentor/System |
| Milestone | Mentor/System |
| TRL | Mentor |
| Review | Head of Projects/System |
| Review Session | Head of Projects |
| Evaluation | Mentor/Reviewer + Head for reopen |
| Milestone/TRL Challenge | Reviewer + Mentor |
| Result Release | Head of Projects |
| Final Submission | Student + Mentor |
| Ranking | System |
| Student Status | Admin |
| Faculty Status | Admin |

---

# 20. Critical Illegal Transitions

The implementation shall prevent transitions such as:

```text
Archived Academic Year → Draft

Semester II Configuration → Active
when Semester I is incomplete

Batch Locked → Forming

Project Completed → Active

Milestone Pending → Approved
when previous milestone is not approved

Evaluation Locked → Draft
without Head reopen permission

Milestone/TRL Unresolved → Resolved
without Mentor/Reviewer agreement

Result Not Ready → Released

Final Submission Approved → Returned

Ranking Frozen → Dynamic

Passed Out Student → Active

Discontinued Student → Active
```

---

# 21. State Validation Principle

Every important workflow operation should validate:

```text
Current State
+
Requested Action
+
Business Conditions
=
Allowed Next State
```

Example:

```text
Current State:
Evaluation = LOCKED

Requested Action:
Edit Marks

Condition:
Head has not reopened evaluation

Result:
DENY
```

Another example:

```text
Current State:
Semester I = COMPLETED

Requested Action:
Activate Semester II

Conditions:
All results released
No unresolved disputes

Result:
ALLOW
```

---

# 22. Recommended Implementation Pattern

State changes should not be implemented as direct database field updates from UI code.

Prefer explicit service operations such as:

```text
activateAcademicYear()

finaliseBatchFormation()

lockBatchesForFirstReview()

approveMilestone()

publishReview()

submitEvaluation()

reopenEvaluation()

raiseMilestoneTRLChallenge()

resolveMilestoneTRLChallenge()

releaseSectionResult()

approveFinalSubmission()

activateSemesterTwo()

archiveAcademicYear()
```

Each operation should validate the current state and all business rules before committing the transition.

---

# 23. State Model Status

The system's main lifecycle states and legal transitions are now defined.

The next design model should be the **Role and Permission Model**, because the state model tells us **when an action is legal**, while the permission model determines **who is allowed to perform that action**.
