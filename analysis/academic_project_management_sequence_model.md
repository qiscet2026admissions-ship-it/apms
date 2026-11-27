# Academic Project Management System
## Sequence Model

---

# 1. Purpose

The Sequence Model describes how system actors and internal services interact over time for the most important workflows.

The diagrams show:

- who initiates an action
- which service receives it
- which validations occur
- which database records are read or changed
- which notifications are generated
- what happens when validation fails

The diagrams use Mermaid sequence-diagram notation.

---

# 2. Main Participants

The principal participants used in the sequence diagrams are:

- Admin
- Head of Projects
- Mentor
- Reviewer
- Student
- Web UI
- Authentication Service
- Academic Service
- Batch Service
- Project Service
- Review Service
- Evaluation Service
- Dispute Service
- Ranking Service
- Submission Service
- Notification Service
- Database
- File Storage

---

# 3. Batch Formation Sequence

```mermaid
sequenceDiagram
    actor H as Head of Projects
    actor M as Mentor
    participant UI as Web UI
    participant AS as Academic Service
    participant BS as Batch Service
    participant DB as Database

    H->>UI: Assign Mentor to Section
    UI->>AS: createMentorAssignment()
    AS->>DB: Validate faculty Active
    DB-->>AS: Valid
    AS->>DB: Save Mentor assignment
    AS-->>UI: Assignment successful

    M->>UI: Open Batch Formation
    UI->>BS: getEligibleStudents(section)
    BS->>DB: Fetch eligible StudentEnrollments
    DB-->>BS: Student list
    BS-->>UI: Available + assigned Students

    M->>UI: Select 2-6 Students + Batch Number
    UI->>BS: createBatch()

    BS->>DB: Check Batch Number uniqueness
    BS->>DB: Check students not already assigned
    BS->>DB: Check academic context consistency

    alt Validation successful
        BS->>DB: Create Batch
        BS->>DB: Create BatchMember records
        BS-->>UI: Batch created
    else Validation failed
        BS-->>UI: Reject with validation message
    end

    M->>UI: Select Batch Leader
    UI->>BS: setBatchLeader()
    BS->>DB: Verify Leader belongs to Batch
    BS->>DB: Update Batch Leader
    BS-->>UI: Leader updated
```

---

# 4. Batch Finalisation Sequence

```mermaid
sequenceDiagram
    actor M1 as Mentor 1
    actor M2 as Mentor 2
    participant UI as Web UI
    participant BS as Batch Service
    participant DB as Database

    M1->>UI: Confirm Batch Formation
    UI->>BS: confirmSectionBatches(M1)

    BS->>DB: Validate all eligible Students assigned
    BS->>DB: Validate each Batch size 2-6
    BS->>DB: Validate unique Batch Numbers

    alt Validation failed
        BS-->>UI: Show blocking errors
    else Valid
        BS->>DB: Save M1 confirmation
        BS-->>UI: Waiting for remaining Mentors
    end

    M2->>UI: Confirm Batch Formation
    UI->>BS: confirmSectionBatches(M2)
    BS->>DB: Save M2 confirmation

    BS->>DB: Check all Section Mentors confirmed

    alt All confirmed
        BS->>DB: Set Section Formation = FINALISED
        BS->>DB: Set Batches = FINALISED
        BS-->>UI: Batch Formation Finalised
    else Pending confirmations
        BS-->>UI: Wait for other Mentors
    end
```

---

# 5. Review Publication Sequence

```mermaid
sequenceDiagram
    actor H as Head of Projects
    participant UI as Web UI
    participant RS as Review Service
    participant DB as Database
    participant NS as Notification Service

    H->>UI: Configure Review
    UI->>RS: saveReviewConfiguration()

    RS->>DB: Save Rubric
    RS->>DB: Save Document Checklist
    RS->>DB: Save Evaluation Deadline
    RS->>DB: Save Review Sessions
    RS->>DB: Save Reviewer Assignments

    H->>UI: Publish Review
    UI->>RS: publishReview()

    RS->>DB: Check Mentor assignment
    RS->>DB: Check Reviewer assignment
    RS->>DB: Check Venue
    RS->>DB: Check Date/Time
    RS->>DB: Check Rubric
    RS->>DB: Check Required Documents configuration
    RS->>DB: Check Mentor/Reviewer/Venue conflicts

    alt Review incomplete
        RS-->>UI: Publication blocked + missing items
    else Review ready
        RS->>DB: Set Review = PUBLISHED
        RS->>DB: Set published_at
        RS->>NS: Notify affected users
        NS->>DB: Create Notifications
        RS-->>UI: Review published
    end
```

---

# 6. Review Document Upload Sequence

```mermaid
sequenceDiagram
    actor S as Student
    participant UI as Web UI
    participant RS as Review Service
    participant FS as File Storage
    participant DB as Database

    S->>UI: Upload Review Document
    UI->>RS: uploadReviewFile()

    RS->>DB: Verify Student belongs to Batch
    RS->>DB: Verify Review exists
    RS->>FS: Store physical file
    FS-->>RS: Stored file reference

    RS->>DB: Create FileRecord
    RS->>DB: Read latest version number
    RS->>DB: Create new FileVersion
    RS->>DB: Update current_file_version_id

    RS-->>UI: Upload successful
```

---

# 7. Mentor Evaluation Sequence

```mermaid
sequenceDiagram
    actor M as Mentor
    participant UI as Web UI
    participant ES as Evaluation Service
    participant RS as Review Service
    participant DB as Database

    M->>UI: Open Batch Evaluation
    UI->>ES: getEvaluationForm()

    ES->>DB: Verify Mentor assigned to Batch
    ES->>DB: Load Rubric
    ES->>DB: Load Batch Members
    ES->>DB: Load Attendance
    DB-->>ES: Evaluation data
    ES-->>UI: Rubric form

    M->>UI: Enter Marks
    UI->>ES: saveDraft()
    ES->>DB: Save Evaluation Draft
    ES-->>UI: Draft saved

    M->>UI: Submit Evaluation
    UI->>ES: submitEvaluation()

    ES->>DB: Validate required criteria
    ES->>DB: Validate whole-number Marks
    ES->>DB: Validate max Marks
    ES->>DB: Validate AB handling

    alt Validation failed
        ES-->>UI: Show validation errors
    else Validation passed
        ES->>RS: Capture current submission file versions
        RS->>DB: Return current file versions
        ES->>DB: Save EvaluationSubmissionSnapshot
        ES->>DB: Calculate totals
        ES->>DB: Set Evaluation = LOCKED
        ES->>DB: Save submitted_at
        ES-->>UI: Evaluation submitted
    end
```

---

# 8. Reviewer Evaluation Sequence

```mermaid
sequenceDiagram
    actor R as Reviewer
    participant UI as Web UI
    participant ES as Evaluation Service
    participant DB as Database

    R->>UI: Open assigned Batch
    UI->>ES: getReviewerEvaluation()

    ES->>DB: Verify Reviewer assignment
    ES->>DB: Load Reviewer/Common Rubric
    ES->>DB: Load Batch information
    ES->>DB: Load permitted Project files
    ES-->>UI: Evaluation form

    Note over ES,UI: Mentor marks are not returned to Reviewer

    R->>UI: Enter Marks
    UI->>ES: saveDraft()
    ES->>DB: Save draft

    R->>UI: Submit Evaluation
    UI->>ES: submitEvaluation()

    ES->>DB: Validate criteria and scores

    alt Invalid
        ES-->>UI: Validation errors
    else Valid
        ES->>DB: Calculate totals
        ES->>DB: Save file-version snapshot
        ES->>DB: Lock Evaluation
        ES-->>UI: Evaluation submitted
    end
```

---

# 9. Evaluation Reopen Sequence

```mermaid
sequenceDiagram
    actor H as Head of Projects
    actor E as Evaluator
    participant UI as Web UI
    participant ES as Evaluation Service
    participant AS as Audit Service
    participant DB as Database

    H->>UI: Reopen Evaluation
    UI->>ES: reopenEvaluation()

    ES->>DB: Verify Evaluation is Locked
    ES->>DB: Set Evaluation = REOPENED
    ES->>AS: Record reopen action
    AS->>DB: Insert AuditLog
    ES-->>UI: Evaluation reopened

    E->>UI: Edit Evaluation
    UI->>ES: saveCorrection()
    ES->>DB: Save revised Marks

    E->>UI: Resubmit
    UI->>ES: resubmitEvaluation()

    ES->>DB: Validate revised Evaluation

    alt Valid
        ES->>DB: Set Evaluation = LOCKED
        ES->>AS: Record resubmission
        AS->>DB: Insert AuditLog
        ES-->>UI: Evaluation locked
    else Invalid
        ES-->>UI: Show validation errors
    end
```

---

# 10. Milestone–TRL Challenge Sequence

```mermaid
sequenceDiagram
    actor R as Reviewer
    actor M as Mentor
    participant UI as Web UI
    participant DS as Dispute Service
    participant RS as Ranking Service
    participant NS as Notification Service
    participant DB as Database

    R->>UI: Raise Milestone/TRL Issue
    UI->>DS: raiseChallenge(milestone, TRL)

    DS->>DB: Verify Reviewer assignment
    DS->>DB: Create Challenge = UNRESOLVED
    DS->>DB: Save Reviewer proposal
    DS->>RS: Set Milestone contribution = 0
    DS->>RS: Set TRL contribution = 0
    DS->>NS: Notify Mentor
    NS->>DB: Create Notification
    DS-->>UI: Challenge raised

    M->>UI: Open Challenge
    UI->>DS: getCurrentProposals()
    DS->>DB: Fetch Mentor/Reviewer proposals
    DS-->>UI: Proposal details

    alt Mentor accepts Reviewer proposal
        M->>UI: Accept Reviewer values
        UI->>DS: acceptProposal()
        DS->>DB: Save matching Mentor proposal
    else Mentor counter-proposes
        M->>UI: Submit Milestone + TRL counter-proposal
        UI->>DS: saveMentorProposal()
        DS->>DB: Save Mentor proposal

        R->>UI: Review counter-proposal

        alt Reviewer accepts
            UI->>DS: acceptMentorProposal()
            DS->>DB: Update Reviewer proposal to match
        else Reviewer changes proposal
            UI->>DS: updateReviewerProposal()
            DS->>DB: Save revised Reviewer proposal
        end
    end

    DS->>DB: Compare current Mentor and Reviewer proposals

    alt Proposals match
        DS->>DB: Set Challenge = RESOLVED
        DS->>DB: Save agreed Milestone + TRL
        DS->>RS: Restore ranking contribution
        DS->>NS: Notify participants
        DS-->>UI: Challenge resolved
    else Proposals differ
        DS-->>UI: Challenge remains unresolved
    end
```

---

# 11. Dispute Deadline Sequence

```mermaid
sequenceDiagram
    actor H as Head of Projects
    participant UI as Web UI
    participant DS as Dispute Service
    participant NS as Notification Service
    participant DB as Database

    H->>UI: Set Resolution Deadline
    UI->>DS: setDeadline()
    DS->>DB: Update latest Resolution Deadline
    DS->>NS: Notify Mentor and Reviewer

    Note over NS: One day before deadline

    NS->>DB: Find unresolved Challenges nearing deadline
    NS->>DB: Create Reminder Notifications

    alt Challenge still unresolved after deadline
        DS->>DB: Keep Challenge UNRESOLVED
        Note over DS: Result release remains blocked
    end

    H->>UI: Extend Deadline
    UI->>DS: extendDeadline()
    DS->>DB: Replace latest deadline
```

---

# 12. Section Result Release Sequence

```mermaid
sequenceDiagram
    actor H as Head of Projects
    participant UI as Web UI
    participant RS as Result Service
    participant ES as Evaluation Service
    participant DS as Dispute Service
    participant RKS as Ranking Service
    participant NS as Notification Service
    participant DB as Database

    H->>UI: Release Section Result
    UI->>RS: releaseSectionResult(review, section)

    RS->>ES: Check required Evaluations
    ES->>DB: Query Mentor/Reviewer Evaluations
    DB-->>ES: Evaluation status
    ES-->>RS: Complete / Incomplete

    alt Evaluations incomplete
        RS-->>UI: Block release + pending Evaluations
    else Evaluations complete
        RS->>DS: Check unresolved Challenges
        DS->>DB: Query challenges
        DB-->>DS: Challenge status
        DS-->>RS: Blocking / Clear

        alt Challenge unresolved
            RS-->>UI: Block release + affected Batch
        else Clear
            RS->>DB: Create/Update ResultRelease
            RS->>DB: Set Released = TRUE
            RS->>RKS: Recalculate Review Ranking
            RKS->>DB: Read released Sections and scores
            RKS-->>RS: Ranking updated
            RS->>NS: Notify Section Students
            NS->>DB: Create Notifications
            RS-->>UI: Section result released
        end
    end
```

---

# 13. Ranking Calculation Sequence

```mermaid
sequenceDiagram
    participant Trigger as Result/Milestone/TRL Event
    participant RKS as Ranking Service
    participant DB as Database

    Trigger->>RKS: Ranking-affecting change

    RKS->>DB: Read released Review Results
    RKS->>DB: Read Review weights
    RKS->>DB: Read current TRL
    RKS->>DB: Read Milestone progress
    RKS->>DB: Read unresolved Challenges

    alt Challenge unresolved for Project
        RKS->>RKS: TRL contribution = 0
        RKS->>RKS: Milestone contribution = 0
    else No unresolved Challenge
        RKS->>RKS: Calculate TRL contribution
        RKS->>RKS: Calculate Milestone contribution
    end

    RKS->>RKS: Calculate Review component
    RKS->>RKS: Calculate final weighted score
    RKS->>RKS: Round score
    RKS->>RKS: Apply Student tie rule
    RKS->>RKS: Apply Batch tie rule
    RKS->>RKS: Apply dense ranking

    RKS-->>Trigger: Current ranking updated
```

---

# 14. Final Submission Sequence

```mermaid
sequenceDiagram
    actor S as Student
    actor M as Mentor
    participant UI as Web UI
    participant SS as Submission Service
    participant DS as Dispute Service
    participant FS as File Storage
    participant PS as Project Service
    participant RKS as Ranking Service
    participant NS as Notification Service
    participant DB as Database

    S->>UI: Open Final Submission
    UI->>SS: checkEligibility()

    SS->>DB: Check final Review result released
    SS->>DS: Check unresolved Challenges

    alt Not eligible
        SS-->>UI: Submission unavailable
    else Eligible
        SS-->>UI: Display Final Checklist

        S->>UI: Upload Final Files
        UI->>SS: submitFinalProject()
        SS->>FS: Store files
        FS-->>SS: File references
        SS->>DB: Save latest FinalSubmission files
        SS->>DB: Determine On Time / Late
        SS-->>UI: Submission received
    end

    M->>UI: Review Final Submission
    UI->>SS: getFinalSubmission()
    SS->>DB: Load submission
    SS-->>UI: Submission details

    alt Mentor returns
        M->>UI: Return for correction + comment
        UI->>SS: returnSubmission()
        SS->>DB: Set status = RETURNED
        SS->>NS: Notify Students
    else Mentor approves
        M->>UI: Approve Final Submission
        UI->>SS: approveFinalSubmission()

        SS->>DS: Recheck unresolved Challenges
        DS-->>SS: Clear

        SS->>DB: Set FinalSubmission = APPROVED
        SS->>PS: completeProject()

        PS->>DB: Set Project = COMPLETED
        PS->>DB: Lock Milestones
        PS->>DB: Lock TRL
        PS->>DB: Lock Project Definition

        PS->>RKS: Freeze Rankings
        RKS->>DB: Save Student Ranking Snapshot
        RKS->>DB: Save Batch Ranking Snapshot

        SS->>NS: Notify Batch
        SS-->>UI: Project completed
    end
```

---

# 15. Semester I to Semester II Transition Sequence

```mermaid
sequenceDiagram
    actor H as Head of Projects
    participant UI as Web UI
    participant AS as Academic Service
    participant PS as Project Service
    participant RS as Result Service
    participant DS as Dispute Service
    participant BS as Batch Service
    participant DB as Database

    H->>UI: Activate Semester II
    UI->>AS: activateSemesterTwo()

    AS->>PS: Check all Semester I Projects completed
    PS->>DB: Query Projects
    PS-->>AS: Complete / Incomplete

    AS->>RS: Check all Semester I Results released
    RS->>DB: Query Result Releases
    RS-->>AS: Complete / Incomplete

    AS->>DS: Check unresolved Challenges
    DS->>DB: Query Semester I Challenges
    DS-->>AS: Clear / Blocking

    alt Any condition fails
        AS-->>UI: Activation blocked + checklist
    else All conditions satisfied
        AS->>DB: Set Semester I = COMPLETED
        AS->>DB: Set Semester I = READ ONLY

        AS->>DB: Prepare Semester II eligibility
        AS->>DB: Carry forward allowed Mentor settings
        AS->>DB: Create Semester II configuration

        AS->>BS: Open Fresh Batch Formation
        BS->>DB: Set Batch Formation = OPEN

        AS->>DB: Initialise Project TRL = 1
        AS->>DB: Initialise Milestone Progress
        AS->>DB: Set Semester II = ACTIVE

        AS-->>UI: Semester II activated
    end
```

---

# 16. Academic-Year Archive Sequence

```mermaid
sequenceDiagram
    actor H as Head of Projects
    participant UI as Web UI
    participant AS as Academic Service
    participant PS as Project Service
    participant RS as Result Service
    participant DS as Dispute Service
    participant DB as Database

    H->>UI: Archive Academic Year
    UI->>AS: archiveAcademicYear()

    AS->>DB: Check Semester I completed
    AS->>DB: Check Semester II completed

    AS->>PS: Check all Projects completed
    PS->>DB: Query Projects
    PS-->>AS: Status

    AS->>RS: Check all Review Results released
    RS->>DB: Query Result Releases
    RS-->>AS: Status

    AS->>DS: Check unresolved Challenges
    DS->>DB: Query Challenges
    DS-->>AS: Status

    alt Any blocking condition
        AS-->>UI: Archive blocked + pending items
    else All conditions satisfied
        AS->>DB: Set Academic Year = ARCHIVED
        AS->>DB: Set archived_at
        AS-->>UI: Academic Year archived
    end
```

---

# 17. Faculty Deactivation Sequence

```mermaid
sequenceDiagram
    actor A as Admin
    participant UI as Web UI
    participant US as User Service
    participant AS as Academic Service
    participant DB as Database

    A->>UI: Deactivate Faculty
    UI->>US: deactivateFaculty()

    US->>AS: Check active Mentor assignments
    AS->>DB: Query Mentor assignments

    US->>AS: Check active Reviewer assignments
    AS->>DB: Query Reviewer assignments

    alt Active duties exist
        US-->>UI: Deactivation blocked + affected assignments
        A->>UI: Reassign duties
        UI->>AS: reassignFacultyDuties()
        AS->>DB: Update assignments
        A->>UI: Retry deactivation
        UI->>US: deactivateFaculty()
    end

    US->>DB: Set Faculty status
    US->>DB: Disable account as required
    US-->>UI: Faculty deactivated
```

---

# 18. Major Transaction Boundaries

The following sequences should execute their critical state-changing portion inside a transaction:

| Sequence | Transactional operation |
|---|---|
| Batch Formation | Batch + member creation |
| Batch Finalisation | Confirmation check + final state update |
| Evaluation Submission | Scores + snapshots + lock |
| Dispute Resolution | Agreement + final values + ranking restoration |
| Section Result Release | validation + release + ranking trigger |
| Final Approval | submission approval + project completion + ranking freeze |
| Semester Transition | Semester I closure + Semester II activation |
| Academic-Year Archive | validation + archive state |

---

# 19. Service Interaction Summary

```text
Web UI
   │
   ├── Academic Service
   │      └── Academic Year / Semester / Section
   │
   ├── Batch Service
   │      └── Batch Formation / Finalisation
   │
   ├── Project Service
   │      └── Problem / Milestone / TRL / Progress
   │
   ├── Review Service
   │      └── Review / Sessions / Documents
   │
   ├── Evaluation Service
   │      └── Mentor / Reviewer Marks
   │
   ├── Dispute Service
   │      └── Milestone–TRL Challenge
   │
   ├── Result Service
   │      └── Section-wise Result Release
   │
   ├── Ranking Service
   │      └── Dynamic + Frozen Rankings
   │
   ├── Submission Service
   │      └── Final Project Submission
   │
   ├── Notification Service
   │      └── In-app Notifications
   │
   └── Audit Service
          └── Major Action History
```

---

# 20. Sequence Model Status

The critical multi-actor interactions are now defined.

The Sequence Model confirms that the system should use clearly separated application services rather than allowing screens to directly modify database tables.

The next major design artefact should be the **Role and Permission Model**, followed by the **System Architecture Model**.
