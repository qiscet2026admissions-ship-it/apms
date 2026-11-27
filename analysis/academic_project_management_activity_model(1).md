# Academic Project Management System
## Activity Model

---

# 1. Purpose

The Activity Model describes the major workflows of the Academic Project Management System.

It shows:

- activity sequence
- responsible actor
- decision points
- blocking conditions
- alternate paths
- completion conditions

The diagrams use Mermaid activity-style flowcharts so they can later be rendered visually.

---

# 2. Overall Academic-Year Activity

```mermaid
flowchart TD
    A[Head creates Academic Year] --> B[Configure Semester I]
    B --> C{Configuration complete?}

    C -- No --> B
    C -- Yes --> D[Activate Academic Year and Semester I]

    D --> E[Assign Mentors]
    E --> F[Form Batches]
    F --> G[Run Semester I Project]

    G --> H{All Semester I projects complete?}
    H -- No --> G
    H -- Yes --> I{All results released?}

    I -- No --> G
    I -- Yes --> J{Any unresolved Milestone/TRL issues?}

    J -- Yes --> K[Resolve issues]
    K --> J

    J -- No --> L[Complete Semester I]
    L --> M[Set Semester I read-only]

    M --> N[Configure Semester II]
    N --> O[Activate Semester II]

    O --> P[Fresh Batch Formation]
    P --> Q[Run Semester II Project]

    Q --> R{All Semester II projects complete?}
    R -- No --> Q
    R -- Yes --> S{All results released and disputes resolved?}

    S -- No --> Q
    S -- Yes --> T[Complete Semester II]

    T --> U{Academic Year archive conditions satisfied?}
    U -- No --> V[Resolve pending items]
    V --> U

    U -- Yes --> W[Head archives Academic Year]
    W --> X[Academic Year becomes read-only]
```

---

# 3. Semester Project Lifecycle

```mermaid
flowchart TD
    A[Semester Configuration] --> B[Assign Mentors]
    B --> C[Create Section Offerings]
    C --> D[Enroll eligible Students]
    D --> E[Batch Formation]

    E --> F{All eligible Students assigned?}
    F -- No --> E
    F -- Yes --> G[All Section Mentors confirm]

    G --> H[Finalise Batches]
    H --> I[Define and approve Project Problem]

    I --> J[Project Work Begins]

    J --> K[Milestone Progress]
    J --> L[TRL Progress]
    J --> M[Project-Hour Progress]

    K --> N[Formal Review Cycle]
    L --> N
    M --> N

    N --> O{More Reviews configured?}

    O -- Yes --> J
    O -- No --> P{Final Review results released?}

    P -- No --> N
    P -- Yes --> Q[Open Final Submission]

    Q --> R[Student submits Final Project]
    R --> S{Mentor approves?}

    S -- No --> T[Return for correction]
    T --> R

    S -- Yes --> U[Project Completed]
    U --> V[Freeze Final Ranking]
```

---

# 4. Batch Formation Activity

```mermaid
flowchart TD
    A[Head assigns Mentors to Section] --> B[Mentors view eligible Students]

    B --> C[Mentor selects 2-6 Students]
    C --> D[Enter Batch Number]

    D --> E{Batch Number unique in Section?}
    E -- No --> D
    E -- Yes --> F{Any selected Student already in another Batch?}

    F -- Yes --> C
    F -- No --> G[Create Batch]

    G --> H[Select Batch Leader]
    H --> I{Any unassigned eligible Students?}

    I -- Yes --> C
    I -- No --> J[System validates all Batches]

    J --> K{All Batches valid?}
    K -- No --> C

    K -- Yes --> L[Request Mentor confirmations]
    L --> M{All Section Mentors confirmed?}

    M -- No --> L
    M -- Yes --> N[Finalise Section Batch Formation]

    N --> O{Review 1 started?}

    O -- No --> P{Mentors request reopen?}
    P -- Yes --> C
    P -- No --> Q[Remain Finalised]

    O -- Yes --> R[Permanently lock Batch composition]
```

---

# 5. Problem Statement Activity

```mermaid
flowchart TD
    A[Batch starts Problem Selection] --> B[Students propose Problem]
    B --> C[Enter Title, Description and Objectives]

    C --> D[Mentor reviews]
    D --> E{Approved?}

    E -- No --> F[Return for revision]
    F --> B

    E -- Yes --> G[Store approved Problem Definition]
    G --> H[Problem becomes active]

    H --> I{Student proposes later change?}

    I -- No --> J[Continue Project]
    I -- Yes --> K[Store proposed change]

    K --> L[Mentor reviews proposed change]
    L --> M{Approve change?}

    M -- No --> N[Keep existing approved value]
    M -- Yes --> O[Replace approved value]

    O --> P[Store change history]
    N --> J
    P --> J
```

---

# 6. Milestone Activity

```mermaid
flowchart TD
    A[Current Milestone Pending] --> B[Students perform Project Work]
    B --> C[Mentor reviews progress]

    C --> D{Milestone satisfactory?}

    D -- No --> E{Deadline passed?}
    E -- No --> B
    E -- Yes --> F[Display Overdue]
    F --> B

    D -- Yes --> G[Approve Milestone]
    G --> H[Record approval timestamp]

    H --> I{More Milestones?}
    I -- Yes --> J[Unlock next Milestone]
    J --> A

    I -- No --> K[All Milestones completed]

    G --> L{Mentor later revokes approval?}
    L -- Yes --> M[Return Milestone to Pending]
    M --> A
    L -- No --> I
```

---

# 7. TRL Activity

```mermaid
flowchart TD
    A[Project starts at TRL 1] --> B[Mentor reviews Project maturity]
    B --> C[Mentor selects current TRL 1-9]

    C --> D[System updates TRL progress]
    D --> E{Reviewer challenges Milestone/TRL?}

    E -- No --> F[Mentor TRL remains effective]
    E -- Yes --> G[Start Milestone/TRL Challenge]

    G --> H[Resolve through Mentor-Reviewer agreement]
    H --> I[Apply agreed TRL]

    I --> J[Continue Project]
    F --> J
    J --> B
```

---

# 8. Project-Hour Progress Activity

```mermaid
flowchart TD
    A[Mentor meets Batch during Project Hour] --> B[Open Batch Progress]

    B --> C[Enter Work Completed]
    C --> D[Enter Pending Work]
    D --> E[Enter Issues/Blockers]
    E --> F[Enter Next Action]

    F --> G[Save Progress Entry]
    G --> H[Students view Progress]

    H --> I{Comment needed?}
    I -- No --> J[Continue Project]

    I -- Yes --> K[Student or Mentor posts Comment]
    K --> L{Author wants edit/delete?}

    L -- Yes --> M[Edit/Delete own Comment]
    L -- No --> J
    M --> J

    J --> N{Project Completed?}
    N -- No --> A
    N -- Yes --> O[Block new Progress Entries]
```

---

# 9. Review Configuration and Publication Activity

```mermaid
flowchart TD
    A[Head creates Review] --> B[System assigns automatic Review Number]

    B --> C[Configure Rubric]
    C --> D[Configure Required Documents]
    D --> E[Set Evaluation Deadline]
    E --> F[Create Review Sessions]

    F --> G[Assign Date, Time and Venue]
    G --> H[Assign Reviewer to each Batch]

    H --> I{Mentor = Reviewer for same Batch?}
    I -- Yes --> H

    I -- No --> J{Schedule conflict?}
    J -- Yes --> G

    J -- No --> K[Run Review Readiness Check]

    K --> L{All mandatory configuration complete?}
    L -- No --> M[Show missing configuration]
    M --> C

    L -- Yes --> N[Head publishes Review]
    N --> O[Publish Schedule + Rubric]
    O --> P[Notify Students, Mentors and Reviewers]
```

---

# 10. Review Submission Activity

```mermaid
flowchart TD
    A[Student opens Review Submission] --> B[System shows Document Checklist]

    B --> C[Student uploads available files]
    C --> D[Create File Version]

    D --> E{Student replaces file?}
    E -- Yes --> F[Create new File Version]
    F --> G[Keep previous version]
    G --> E

    E -- No --> H{Required Document missing?}

    H -- Yes --> I[Show warning]
    H -- No --> J[Submission ready]

    I --> J
    J --> K[Evaluation may proceed]
```

---

# 11. Mentor Evaluation Activity

```mermaid
flowchart TD
    A[Mentor opens Batch Review] --> B[Load Mentor/Common Rubric]

    B --> C[Enter Group-level Marks]
    C --> D[Enter Individual Marks]

    D --> E{Student absent?}
    E -- Yes --> F[Mark Individual Criteria as AB]
    E -- No --> G[Enter Individual Scores]

    F --> H[Apply Group Marks]
    G --> H

    H --> I[Optional Overall Remark]
    I --> J[Auto-save Draft]

    J --> K{Submit Evaluation?}
    K -- No --> C

    K -- Yes --> L[Validate all required Criteria]
    L --> M{Valid?}

    M -- No --> N[Show missing/invalid values]
    N --> C

    M -- Yes --> O[Calculate Total]
    O --> P[Save File-Version Snapshot]
    P --> Q[Submit Evaluation]
    Q --> R[Lock Evaluation]
```

---

# 12. Reviewer Evaluation Activity

```mermaid
flowchart TD
    A[Reviewer opens assigned Batch] --> B[View Project and Review Files]

    B --> C[Load Reviewer/Common Rubric]
    C --> D[Enter Group Marks]
    D --> E[Enter Individual Marks or AB]

    E --> F[Optional Remark]
    F --> G[Auto-save Draft]

    G --> H{Submit?}
    H -- No --> D

    H -- Yes --> I[Validate]
    I --> J{Valid?}

    J -- No --> D

    J -- Yes --> K[Save exact File-Version Snapshot]
    K --> L[Submit Evaluation]
    L --> M[Lock Evaluation]

    M --> N{Challenge Milestone/TRL?}
    N -- No --> O[Reviewer's work complete]
    N -- Yes --> P[Raise Milestone/TRL Issue]
```

---

# 13. Evaluation Reopen Activity

```mermaid
flowchart TD
    A[Submitted Evaluation locked] --> B[Correction identified]

    B --> C[Request Head to reopen]
    C --> D{Head approves?}

    D -- No --> E[Evaluation remains locked]

    D -- Yes --> F[Change Evaluation to Reopened]
    F --> G[Evaluator edits Scores]
    G --> H[Validate revised Evaluation]

    H --> I{Valid?}
    I -- No --> G

    I -- Yes --> J[Resubmit]
    J --> K[Lock Evaluation]
    K --> L[Write Audit Record]
```

---

# 14. Milestone–TRL Challenge Activity

```mermaid
flowchart TD
    A[Reviewer identifies disagreement] --> B[Reviewer enters proposed Milestone + TRL]

    B --> C[Create Unresolved Challenge]
    C --> D[Set Milestone Ranking Contribution = 0]
    D --> E[Set TRL Ranking Contribution = 0]

    E --> F[Notify Mentor]
    F --> G[Mentor views Reviewer proposal]

    G --> H{Mentor accepts?}

    H -- Yes --> I[Set Mentor proposal equal to Reviewer proposal]
    H -- No --> J[Mentor submits counter-proposal]

    J --> K[Reviewer views Mentor proposal]
    K --> L{Reviewer accepts?}

    L -- Yes --> M[Reviewer proposal matches Mentor proposal]
    L -- No --> N[Reviewer revises proposal]

    N --> G

    I --> O{Both proposals identical?}
    M --> O

    O -- No --> G
    O -- Yes --> P[Mark Challenge Resolved]

    P --> Q[Apply agreed Milestone + TRL]
    Q --> R[Restore Ranking Contributions]
    R --> S[Lock agreed values for this Review]
```

---

# 15. Milestone–TRL Challenge Escalation

```mermaid
flowchart TD
    A[Challenge remains Unresolved] --> B[Head views Unresolved Issue]

    B --> C[Head sets Resolution Deadline]
    C --> D[Notify Mentor and Reviewer]

    D --> E{One day before Deadline?}
    E -- Yes --> F[Send automatic Reminder]
    E -- No --> G[Wait]

    F --> H{Issue resolved?}
    G --> H

    H -- Yes --> I[Close escalation]
    H -- No --> J{Deadline passed?}

    J -- No --> G
    J -- Yes --> K[Result Release remains blocked]

    K --> L{Head extends Deadline?}
    L -- Yes --> C
    L -- No --> M[Issue remains blocking]
```

---

# 16. Section Result Release Activity

```mermaid
flowchart TD
    A[Head opens Result Release] --> B[Select Review and Section]

    B --> C[Check Mentor Evaluations]
    C --> D{All required submitted?}

    D -- No --> E[Block Release and show pending Evaluations]

    D -- Yes --> F[Check Reviewer Evaluations]
    F --> G{All required submitted?}

    G -- No --> E

    G -- Yes --> H[Check Milestone/TRL Challenges]
    H --> I{Any unresolved Challenge?}

    I -- Yes --> J[Block Release and identify affected Batch]

    I -- No --> K[Section is Ready]
    K --> L[Head confirms Release]

    L --> M[Publish Results]
    M --> N[Notify Students]
    N --> O[Update Review Rankings]

    O --> P[Include released Section in Ranking]
```

---

# 17. Ranking Activity

```mermaid
flowchart TD
    A[Section Result Released] --> B[Collect released Student Results]

    B --> C[Calculate Review Scores]
    C --> D[Calculate Student Review Ranking]
    D --> E[Calculate Batch Average]
    E --> F[Calculate Batch Review Ranking]

    F --> G[Read Current TRL]
    G --> H[Calculate TRL Contribution]

    H --> I[Read Milestone Progress]
    I --> J[Calculate Milestone Contribution]

    J --> K{Any unresolved Challenge?}

    K -- Yes --> L[TRL Contribution = 0]
    L --> M[Milestone Contribution = 0]

    K -- No --> N[Use calculated TRL + Milestone values]

    M --> O[Calculate Final Score]
    N --> O

    O --> P[Round to whole number]
    P --> Q[Apply Student Tie Rule]
    Q --> R[Apply Batch Tie Rule]
    R --> S[Generate Dense Ranking]

    S --> T{Final Submission approved?}

    T -- No --> U[Ranking remains Dynamic]
    U --> A

    T -- Yes --> V[Freeze Student Ranking]
    V --> W[Freeze Batch Ranking]
```

---

# 18. Final Submission Activity

```mermaid
flowchart TD
    A[Final Review Results Released] --> B{Any unresolved Challenge?}

    B -- Yes --> C[Final Submission Approval blocked]

    B -- No --> D[Open Final Submission]
    D --> E[Student views Final Checklist]
    E --> F[Upload Final Files]

    F --> G{Submission after Deadline?}
    G -- Yes --> H[Mark Late]
    G -- No --> I[Mark On Time]

    H --> J[Mentor reviews Submission]
    I --> J

    J --> K{Submission satisfactory?}

    K -- No --> L[Return for Correction]
    L --> M[Student replaces latest Files]
    M --> J

    K -- Yes --> N[Mentor approves Final Submission]

    N --> O[Lock Final Files]
    O --> P[Complete Final Milestone]
    P --> Q[Lock Milestones]
    Q --> R[Lock TRL]
    R --> S[Lock Problem Definition]

    S --> T[Set Project = Completed]
    T --> U[Freeze Student + Batch Final Rankings]
```

---

# 19. Semester I to Semester II Transition

```mermaid
flowchart TD
    A[Head requests Semester II Activation] --> B[Check all Semester I Batches]

    B --> C{All Projects Completed?}
    C -- No --> D[Block Semester II Activation]

    C -- Yes --> E[Check all Review Results]
    E --> F{All Results Released?}

    F -- No --> D

    F -- Yes --> G[Check Milestone/TRL Issues]
    G --> H{Any Unresolved?}

    H -- Yes --> D

    H -- No --> I[Mark Semester I Completed]
    I --> J[Set Semester I Read-Only]

    J --> K[Prepare Semester II]
    K --> L[Carry forward eligible Students]

    L --> M[Apply eligibility changes]
    M --> N[Carry forward/change Mentor assignments]
    N --> O[Carry forward/change Reviewer patterns]
    O --> P[Configure Semester II Reviews/Milestones]

    P --> Q[Fresh Batch Formation]
    Q --> R[Reset TRL to 1]
    R --> S[Reset Milestone Progress]
    S --> T[Activate Semester II Project]
```

---

# 20. Academic-Year Archive Activity

```mermaid
flowchart TD
    A[Head selects Archive Academic Year] --> B[Check Semester I]

    B --> C{Semester I Complete?}
    C -- No --> D[Block Archive]

    C -- Yes --> E[Check Semester II]
    E --> F{Semester II Complete?}

    F -- No --> D

    F -- Yes --> G[Check all Projects]
    G --> H{All Projects Completed?}

    H -- No --> D

    H -- Yes --> I[Check all Review Results]
    I --> J{All Results Released?}

    J -- No --> D

    J -- Yes --> K[Check Milestone/TRL Challenges]
    K --> L{Any Unresolved?}

    L -- Yes --> D

    L -- No --> M[Archive Academic Year]
    M --> N[Set Records Read-Only]
    N --> O[Retain Head/Admin Archive Access]
```

---

# 21. User Management Activity

```mermaid
flowchart TD
    A[Admin opens User Management] --> B{Operation}

    B -->|Create| C[Enter User Details]
    B -->|Bulk Import| D[Upload Excel/CSV]
    B -->|Update| E[Select Existing User]
    B -->|Deactivate| F[Check User Dependencies]
    B -->|Reactivate| G[Check Reactivation Rules]
    B -->|Reset Password| H[Assign New Default Password]

    C --> I[Validate Identifier]
    D --> I
    E --> J[Update permitted Details]

    F --> K{Active Faculty duties?}
    K -- Yes --> L[Require Reassignment]
    K -- No --> M[Deactivate User]

    L --> M

    G --> N[Reactivate eligible User]

    H --> O[Force Password Change at next Login]

    I --> P{Valid?}
    P -- No --> C
    P -- Yes --> Q[Create User]

    J --> R[Save Changes]
```

---

# 22. Main Role Swimlane Logic

The overall actor responsibility can be represented as:

```text
ADMIN
  └── Users, master data, promotion, Super User actions

HEAD OF PROJECTS
  └── Academic Year
      └── Semester Configuration
          └── Mentor Assignment
              └── Review Configuration
                  └── Result Release
                      └── Semester Transition
                          └── Archive

MENTOR
  └── Batch Formation
      └── Problem Approval
          └── Milestones
              └── TRL
                  └── Progress
                      └── Mentor Evaluation
                          └── Final Approval

REVIEWER
  └── Review Assigned Batch
      └── Reviewer Evaluation
          └── Milestone/TRL Challenge

STUDENT
  └── Batch Participation
      └── Problem Proposal
          └── Review Files
              └── Progress Interaction
                  └── View Results
                      └── Final Submission
```

---

# 23. Critical Blocking Decisions

The implementation must preserve these activity gates.

| Gate | Blocks |
|---|---|
| Not all students assigned to Batches | Batch finalisation |
| Missing Mentor confirmation | Batch finalisation |
| First Review started | Further Batch composition changes |
| Review configuration incomplete | Review publication |
| Evaluation deadline passed | New evaluation submission |
| Required evaluations incomplete | Section result release |
| Milestone/TRL issue unresolved | Section result release |
| Milestone/TRL issue unresolved | Final project completion |
| Milestone/TRL issue unresolved | Final ranking freeze |
| Semester I incomplete | Semester II activation |
| Either semester incomplete | Academic-year archive |
| Project not finally approved | Final ranking freeze |

---

# 24. Design Implications

The Activity Model identifies several system services that must behave transactionally:

1. Batch finalisation
2. Review publication
3. Evaluation submission
4. Milestone/TRL dispute resolution
5. Section result release
6. Ranking calculation
7. Final project approval
8. Semester transition
9. Academic-year archiving

These workflows should not be implemented as unrelated screen operations. Each should have a dedicated application/service operation that validates the complete workflow before changing state.

---

# 25. Activity Model Status

The major workflow behaviour of the Academic Project Management System is now modelled.

The next useful design model is the **State Model**, because several core objects have controlled state transitions:

- Academic Year
- Semester Project
- Batch
- Review
- Evaluation
- Milestone
- Milestone/TRL Challenge
- Final Submission
- Project
