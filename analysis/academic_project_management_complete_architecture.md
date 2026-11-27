# Academic Project Management System
## Complete System Architecture

---

# 1. Architecture Goal

The system should use the **simplest architecture capable of supporting the complete academic workflow**.

The selected architecture is:

> **Single-server modular monolith with server-rendered web UI, PostgreSQL database, local file storage, and a small scheduled-job mechanism.**

This architecture is appropriate for:

- approximately 100 concurrent users
- deployment inside college LAN/Wi-Fi
- Student, Mentor, Reviewer, Head of Projects and Admin users
- academic-year and semester workflows
- document uploads
- evaluations and rankings
- minimal infrastructure and maintenance

Microservices, Kubernetes, message brokers, distributed caches and separate frontend/backend deployments are unnecessary.

---

# 2. High-Level Architecture

```mermaid
flowchart TD

    U[Students / Faculty / Head / Admin]
    LAN[College LAN / Wi-Fi]

    subgraph SERVER[College Local Server]
        WEB[Web Application]
        JOB[Scheduled Jobs]
        DB[(PostgreSQL)]
        FS[(Local File Storage)]
        LOG[Application Logs]
    end

    U --> LAN
    LAN --> WEB

    WEB --> DB
    WEB --> FS
    WEB --> LOG

    JOB --> DB
    JOB --> WEB
```

---

# 3. Logical Architecture

The application should follow a simple layered architecture:

```text
Browser
   │
   ▼
Presentation Layer
   │
   ▼
Application / Service Layer
   │
   ▼
Domain / Business Rules
   │
   ▼
Data Access Layer
   │
   ├──────────► PostgreSQL
   │
   └──────────► File Storage
```

The layers remain inside **one deployable application**.

---

# 4. Presentation Layer

The Presentation Layer provides the browser interface.

It contains:

```text
Login
Dashboard
Forms
Tables
Search
Filters
File Upload
Evaluation Forms
Ranking Pages
Reports
Notifications
Announcements
```

The same application serves all roles.

Role and academic context determine what is displayed.

Example:

```text
Student Login
      ↓
Student Dashboard

Mentor Login
      ↓
Mentor Dashboard

Reviewer Login
      ↓
Reviewer Dashboard

Head Login
      ↓
Academic Control Dashboard

Admin Login
      ↓
Administration Dashboard
```

---

# 5. Recommended UI Architecture

Use **server-rendered pages with limited JavaScript enhancement** rather than a separate SPA.

Recommended interaction model:

```text
Browser
   ↓ HTTP Request
Web Application
   ↓
Controller
   ↓
Application Service
   ↓
Database
   ↓
HTML Response
```

JavaScript can still be used for:

- dynamic forms
- auto-save
- dropdown filtering
- confirmation dialogs
- asynchronous file uploads
- notifications
- progress indicators

This avoids maintaining:

```text
Separate Frontend
+
Separate REST Backend
+
Separate Deployment
```

unless future requirements justify them.

---

# 6. Web Application Modules

The modular monolith should be internally divided into the following modules.

```text
Academic Project Management System
│
├── Authentication
├── User Management
├── Academic Structure
├── Academic Year
├── Semester
├── Mentor Assignment
├── Batch Management
├── Project Management
├── Milestone Management
├── TRL Management
├── Progress Management
├── Review Management
├── Rubric Management
├── Evaluation Management
├── Dispute Management
├── Result Management
├── Ranking Management
├── Final Submission
├── File Management
├── Notification Management
├── Announcement Management
├── Reporting
└── Audit
```

These are **application modules**, not independent services.

---

# 7. Authentication Module

Responsibilities:

- login
- logout
- password verification
- forced password change
- inactivity timeout
- session management
- account status validation

Login identifiers:

```text
Student → Roll Number

Faculty → Employee ID

Admin → Employee ID
```

Authentication flow:

```text
User enters credentials
        ↓
Validate account
        ↓
Check account status
        ↓
Verify password
        ↓
Check must_change_password
        ↓
Create authenticated session
        ↓
Load Roles
        ↓
Open appropriate Dashboard
```

---

# 8. Authorization Architecture

Use **Role-Based Access Control combined with record-level checks**.

Roles:

```text
Admin
Head of Projects
Mentor
Reviewer
Student
```

Example authorization:

```text
User Role = Mentor
          +
User assigned to Batch
          +
Project state = Active
          +
Milestone is current
          ↓
Allow Approve Milestone
```

Therefore authorization must include:

```text
Role check
+
Object ownership/assignment check
+
Current state check
+
Business rule validation
```

Hiding a UI button alone is never sufficient.

---

# 9. User Management Module

Responsibilities:

- create users
- bulk import users
- student profiles
- faculty profiles
- activate/deactivate accounts
- password reset
- assign roles
- faculty status management
- student status management

Student statuses:

```text
Active
Detained
Inactive
Discontinued
Passed Out
```

Faculty statuses:

```text
Active
Inactive
Retired
Left Institution
```

---

# 10. Academic Structure Module

Handles:

```text
Department
Branch
Year
Section
Academic Year
Semester
```

Navigation hierarchy:

```text
Academic Year
   ↓
Semester
   ↓
Year
   ↓
Branch
   ↓
Section
   ↓
Batch
```

`SectionOffering` should internally represent:

```text
Semester Project
+
Year
+
Branch
+
Section
```

This gives one stable academic context for Batch formation, reviews and results.

---

# 11. Academic Year Module

Responsibilities:

- create Academic Year
- maintain Draft state
- readiness validation
- activate
- archive
- unarchive
- copy selected previous-year configuration

Only one Academic Year should be active.

States:

```text
Draft
Active
Archived
```

---

# 12. Semester Module

Each Academic Year contains exactly:

```text
Semester I → Project 1
Semester II → Project 2
```

The projects are independent.

The module manages:

- configuration
- activation
- completion
- Semester I → Semester II transition
- read-only locking

Semester II activation checks:

```text
All Semester I Projects Completed
AND
All Semester I Results Released
AND
No Unresolved Milestone/TRL Issues
```

---

# 13. Batch Management Module

Responsibilities:

- eligible student listing
- Batch creation
- Batch membership
- Batch Leader
- Mentor ownership
- duplicate-allocation prevention
- finalisation
- Mentor confirmations
- permanent locking after Review 1

Rules:

```text
Batch Size = 2–6

One Student
→ only one Batch per Semester

Batch members must share:
Year
Semester
Branch
Section
```

Critical Batch operations should run inside database transactions.

---

# 14. Project Management Module

One Batch owns one semester Project.

Responsibilities:

- problem title
- problem description
- objectives
- scope
- proposed changes
- Mentor approval
- project state
- project completion

Project lifecycle:

```text
Active
   ↓
Final Submission
   ↓
Completed
```

Completed projects cannot be reopened.

---

# 15. Milestone Module

Responsibilities:

- semester milestone definitions
- sequence
- deadlines
- deadline extensions
- Batch milestone progress
- Mentor approval
- approval revocation
- derived overdue status

Stored state:

```text
Pending
Approved
```

Derived:

```text
Overdue =
deadline passed
AND
status = Pending
```

Milestones unlock sequentially.

---

# 16. TRL Module

Use common:

```text
TRL 1–9
```

Responsibilities:

- current project TRL
- configurable descriptions
- Mentor update
- ranking contribution
- locking after project completion

TRL may move:

```text
up
down
skip levels
```

Semester II starts again at:

```text
TRL = 1
```

---

# 17. Progress Management Module

Contains two different communication mechanisms.

## Progress Logs

Created by Mentor.

Fields:

```text
Work Completed
Pending Work
Issues / Blockers
Next Action
```

Students and Mentor may comment.

## Project Discussion

Used by:

```text
Batch Students
+
Mentor
```

Messages are immutable after posting.

After project completion:

```text
Discussion = Read Only
```

---

# 18. Review Management Module

Responsibilities:

- create Review
- automatic Review numbering
- review scheduling
- sessions
- venues
- Reviewer assignment
- document checklist
- evaluation deadline
- publication
- rescheduling
- cancellation
- review reopening

Review configuration belongs to the Semester Project.

Review sessions operate within a Section.

---

# 19. Scheduling Component

The scheduling logic should remain part of the Review module.

It checks:

```text
Reviewer overlap
Mentor overlap
Venue overlap
Section/session validity
```

Default session duration:

```text
120 minutes
```

No separate scheduling service is required.

---

# 20. Rubric Module

Responsibilities:

- create rubrics
- copy rubrics
- separate or common Mentor/Reviewer rubric
- rubric criteria
- ordering
- maximum marks

Criterion types:

```text
Group
Individual
```

Rules:

```text
Marks are whole numbers.

0 ≤ awarded marks ≤ maximum marks.
```

---

# 21. Evaluation Module

Responsibilities:

- Mentor evaluation
- Reviewer evaluation
- draft auto-save
- absent student handling
- validation
- total calculation
- submission
- locking
- reopening
- resubmission

Evaluation lifecycle:

```text
Draft
   ↓
Submitted
   ↓
Locked
   ↓
Reopened
   ↓
Submitted
   ↓
Locked
```

Reviewer must not see Mentor marks.

---

# 22. File-Version Snapshot

When an evaluation is submitted, store references to the exact review-file versions visible at that time.

Example:

```text
Evaluation
   │
   └── EvaluationSubmissionSnapshot
            │
            ├── Report Version 2
            ├── PPT Version 1
            └── Demo File Version 3
```

Replacing a file later must not change the evidence associated with the submitted evaluation.

---

# 23. Dispute Management Module

Handles Reviewer challenges to Mentor Milestone/TRL values.

Reviewer proposes:

```text
Milestone
+
TRL
```

Challenge lifecycle:

```text
No Challenge
     ↓
Unresolved
     ↓
Resolved
```

Resolution condition:

```text
Mentor Proposal
=
Reviewer Proposal
```

Head of Projects can:

- set resolution deadline
- extend deadline
- send reminder

Head cannot directly choose the agreed values.

---

# 24. Result Management Module

Results release occurs per:

```text
Review
+
Section
```

Before release:

```text
All required Mentor evaluations submitted
AND
All required Reviewer evaluations submitted
AND
No unresolved challenge
```

One blocked Section does not block another Section.

---

# 25. Ranking Module

Ranking computation stays inside the same application.

Inputs:

```text
Review Marks
TRL
Milestone Progress
```

Component weights:

```text
Review Marks Weight
+
TRL Weight
+
Milestone Weight
=
100%
```

Two ranking types:

```text
Student Ranking
Batch Ranking
```

Rankings may be:

```text
Dynamic
Frozen
```

They freeze when final submission is approved.

---

# 26. Ranking Processing

No dedicated analytics engine is required.

Ranking can run as normal application logic:

```text
Ranking-affecting event
        ↓
Ranking Service
        ↓
Load relevant values
        ↓
Calculate Score
        ↓
Apply Tie Rules
        ↓
Generate Dense Rank
```

Because the scale is small, this calculation can run directly against PostgreSQL.

---

# 27. Final Submission Module

Responsibilities:

- final checklist
- deadline
- file upload
- late indicator
- return for correction
- resubmission
- Mentor approval
- completion

Approval triggers:

```text
Lock Final Files
Lock Project Definition
Lock Milestones
Lock TRL
Set Project Completed
Freeze Final Rankings
```

This operation should execute transactionally.

---

# 28. Notification Module

Only **in-app notifications** are required.

No email/SMS/WhatsApp infrastructure is necessary.

Examples:

```text
Review Published
Review Rescheduled
Evaluation Reopened
Challenge Raised
Challenge Resolved
Result Released
Final Submission Returned
Final Submission Approved
```

Store notifications in PostgreSQL.

---

# 29. Scheduled Jobs

A small scheduled process is needed for time-based actions such as:

```text
Milestone overdue checks
Dispute deadline reminder
Session-related status processing if required
```

Simplest implementation:

```text
Linux cron
or
framework scheduler
or
systemd timer
```

Example:

```text
Every 30 minutes
        ↓
Check unresolved disputes
        ↓
If deadline = tomorrow
        ↓
Create notification
```

No RabbitMQ, Kafka or Celery cluster is required.

---

# 30. Announcement Module

Head creates announcements for:

```text
All Users
Branch
Section
Mentors
Reviewers
```

Announcements may contain attachments.

Users may:

```text
Read
```

but cannot reply.

---

# 31. Reporting Module

Admin and Head may export:

```text
Project Data
Review Results
Progress
Rankings
Student Data
Batch Data
```

Formats:

```text
Excel
PDF
```

Reports should be generated by the existing Web Application.

No separate reporting server is required.

---

# 32. Audit Module

Store only significant actions.

Examples:

```text
Evaluation Reopened
Marks Resubmitted
Result Released
Faculty Deactivated
Semester Activated
Academic Year Archived
```

Do not log ordinary page views or routine login/logout unless later required.

---

# 33. Database Architecture

Use one PostgreSQL database.

```text
Web Application
       │
       ▼
   PostgreSQL
```

Main logical areas:

```text
Identity
Academic Structure
Batch
Project
Milestones
Reviews
Evaluation
Disputes
Results
Ranking
Submission
Communication
Audit
```

Do not create separate databases per module.

---

# 34. Database Transaction Boundaries

Transactions are particularly important for:

```text
Batch creation
Batch finalisation
Reviewer reassignment
Evaluation submission
Evaluation reopening
Dispute resolution
Result release
Final submission approval
Semester transition
Academic Year archival
```

Example:

```text
BEGIN

Validate evaluation
Save marks
Create snapshot
Set status LOCKED
Record submission time

COMMIT
```

If any step fails:

```text
ROLLBACK
```

---

# 35. Database Integrity

Important rules should be enforced at multiple levels:

```text
UI Validation
+
Application Validation
+
Database Constraint
```

Example:

```text
One Student → one Batch per Semester
```

should have:

- UI prevention
- service-layer check
- database unique constraint

---

# 36. File Storage Architecture

Files should not be stored directly inside PostgreSQL unless necessary.

Use:

```text
Local File System
```

Example structure:

```text
/data/project-management/
│
├── review-files/
│   └── 2026-27/
│       └── semester-1/
│
├── final-submissions/
│
├── announcement-files/
│
└── exports/
```

PostgreSQL stores:

```text
File ID
Original File Name
Stored File Name
Path
Uploader
Upload Time
Version
Related Entity
```

---

# 37. Protected File Access

Do not expose the upload folder directly as a public web folder.

Use:

```text
Browser
   ↓
/files/{id}
   ↓
Application
   ↓
Permission Check
   ↓
File Storage
```

This ensures a Student cannot manually construct a URL for another Batch's private document.

---

# 38. File Naming

Physical file names should use generated identifiers.

Example:

```text
a8df41c9-42e8-4e7f.pdf
```

rather than:

```text
FinalReport.pdf
```

Original file names remain in the database for display.

---

# 39. Server Deployment

Minimum deployment:

```text
College Server
│
├── Reverse Proxy / Web Server
│
├── Web Application
│
├── PostgreSQL
│
├── File Storage
└── Logs
```

One physical or virtual machine is enough initially.

---

# 40. Recommended Deployment Layout

```mermaid
flowchart TD

    CLIENTS[College LAN Clients]

    subgraph SERVER[Single College Server]
        RP[Web Server / Reverse Proxy]
        APP[Academic Project Management Application]
        DB[(PostgreSQL)]
        FILES[(Protected File Storage)]
        SCHED[Scheduler]
        LOGS[(Logs)]
    end

    CLIENTS --> RP
    RP --> APP

    APP --> DB
    APP --> FILES
    APP --> LOGS

    SCHED --> APP
    SCHED --> DB
```

---

# 41. Reverse Proxy

A small reverse proxy such as:

```text
Nginx
```

may be placed in front of the application.

Responsibilities:

- serve incoming HTTP/HTTPS
- forward application requests
- enforce maximum request sizes if configured
- optional TLS
- access logging

The architecture still remains a single-server architecture.

---

# 42. Network Architecture

```text
College LAN/Wi-Fi
        │
        ▼
projects.college.local
        │
        ▼
College Server
```

Public internet access is unnecessary.

The system should not bind administrative database services to external networks.

PostgreSQL should preferably be accessible only from:

```text
localhost
```

or the internal application host.

---

# 43. Session Architecture

Use server-side authenticated sessions.

Session should store only necessary data such as:

```text
User ID
Login Time
Last Activity
```

Role/permission information should be verified from trusted server data.

Inactivity timeout:

```text
15 minutes
```

Multiple simultaneous login sessions are allowed.

---

# 44. Password Architecture

Passwords must never be stored as plaintext.

Store:

```text
Strong password hash
```

using a modern password-hashing algorithm supported by the chosen framework.

Workflow:

```text
Admin sets temporary password
        ↓
User logs in
        ↓
must_change_password = true
        ↓
User sets new password
```

---

# 45. Application Security

Minimum protections:

```text
Authentication
Authorization
CSRF protection
Secure password hashing
Input validation
Output escaping
Parameterized SQL / ORM
File-access authorization
Session expiry
Upload path protection
Audit of major actions
```

Because deployment is internal does not mean authentication can be weakened.

---

# 46. Upload Security

For every upload:

```text
Authenticate User
        ↓
Check Project/Batch Access
        ↓
Generate Internal File Name
        ↓
Store outside public web root
        ↓
Store metadata in PostgreSQL
```

The system does not need additional artificial application file-size/type restrictions unless the college later requests them.

Infrastructure limits may still exist.

---

# 47. Concurrency

For approximately 100 concurrent users:

```text
1 Application Instance
+
1 PostgreSQL Instance
```

is sufficient.

Important operations should use:

- database transactions
- unique constraints
- row locking where needed

Example:

Two Mentors attempt to allocate the same Student simultaneously.

Database-level protection should ensure only one succeeds.

---

# 48. Performance Strategy

Initially use:

```text
PostgreSQL indexes
Pagination
Efficient queries
Limited dashboard aggregates
Database connection pooling
```

No Redis cache is required initially.

Indexes should exist on common filters such as:

```text
academic_year_id
semester_project_id
section_offering_id
batch_id
student_id
faculty_id
review_id
status
```

---

# 49. Search

Global search can use PostgreSQL queries.

Search targets:

```text
Roll Number
Student Name
Batch Number
Problem Title
Faculty Name
```

No Elasticsearch or dedicated search engine is required.

---

# 50. Logging

Store application logs separately from the academic Audit Log.

## Application Log

For technical support:

```text
Errors
Warnings
Server failures
Unexpected exceptions
```

## Audit Log

For academic accountability:

```text
Who
Did What
To Which Record
When
```

They serve different purposes.

---

# 51. Error Handling

System errors should follow:

```text
Request
   ↓
Application Operation
   ↓
Error
   ↓
Rollback Transaction
   ↓
Technical Error Logged
   ↓
Safe User Message
```

User must not see:

```text
Stack Trace
Database Password
SQL Statement
Server File Path
```

---

# 52. Backup Architecture

The current requirement is manual full backup.

A complete backup contains:

```text
PostgreSQL Dump
+
Uploaded Files Folder
```

Example:

```text
backup/
├── database.sql
└── uploads/
```

Both are required for a complete restoration.

---

# 53. Export Architecture

Administrative export should be different from system backup.

## Export

Human-readable:

```text
Excel
PDF
```

## Backup

System recovery:

```text
Database Dump
File Storage Copy
```

Do not treat Excel export as a database backup.

---

# 54. Environment Configuration

Keep environment-specific settings outside application code.

Example:

```text
DATABASE_HOST
DATABASE_NAME
DATABASE_USER
DATABASE_PASSWORD

UPLOAD_PATH
SESSION_TIMEOUT
APP_SECRET

COLLEGE_NAME
```

Secrets must not be committed into source code.

---

# 55. Suggested Physical Directory Layout

```text
/opt/project-management/
│
├── application/
│
├── config/
│
├── logs/
│
└── scripts/

/var/lib/project-management/
│
└── uploads/

/var/lib/postgresql/
```

Exact paths can change according to the operating system and deployment policy.

---

# 56. Application Code Structure

A clean structure could be:

```text
app/
│
├── auth/
├── users/
├── academics/
├── batches/
├── projects/
├── milestones/
├── trl/
├── progress/
├── reviews/
├── rubrics/
├── evaluations/
├── disputes/
├── results/
├── rankings/
├── submissions/
├── files/
├── notifications/
├── announcements/
├── reports/
├── audit/
│
├── templates/
├── static/
└── common/
```

Modules should interact through service methods rather than directly modifying each other's database tables from controllers.

---

# 57. Request Processing Pattern

Use:

```text
HTTP Request
      ↓
Route / Controller
      ↓
Authentication
      ↓
Authorization
      ↓
Application Service
      ↓
Business Rule Validation
      ↓
Repository / ORM
      ↓
PostgreSQL
      ↓
Response
```

For files:

```text
Request
   ↓
Authorization
   ↓
File Service
   ↓
Protected File Storage
```

---

# 58. Example: Approve Milestone

```text
Mentor clicks Approve
        ↓
Milestone Controller
        ↓
Milestone Service
        ↓
Check Mentor owns Batch
        ↓
Check Project Active
        ↓
Check Milestone current
        ↓
Check preceding milestone
        ↓
Begin Transaction
        ↓
Set Approved
        ↓
Unlock next Milestone
        ↓
Commit
        ↓
Return Success
```

This pattern should be used for all important operations.

---

# 59. Example: Release Result

```text
Head selects Release
        ↓
Result Service
        ↓
Check all Mentor Evaluations
        ↓
Check all Reviewer Evaluations
        ↓
Check unresolved Challenges
        ↓
Begin Transaction
        ↓
Create Result Release
        ↓
Update ranking data
        ↓
Create notifications
        ↓
Commit
```

---

# 60. Example: Final Approval

```text
Mentor approves Final Submission
        ↓
Check submission exists
        ↓
Check no unresolved dispute
        ↓
Begin Transaction
        ↓
Approve Submission
        ↓
Complete Project
        ↓
Lock Project Data
        ↓
Freeze Ranking
        ↓
Commit
```

---

# 61. Architecture and State Model Integration

Every service operation must check the State Model.

For example:

```text
Evaluation = LOCKED
+
Edit requested
=
DENY
```

unless:

```text
Head has reopened Evaluation
```

Similarly:

```text
Batch = LOCKED
+
Change student requested
=
DENY
```

State rules therefore belong inside the application service layer.

---

# 62. Architecture and Permission Model Integration

Every action requires:

```text
Authenticated User
+
Required Role
+
Required Assignment
+
Required State
+
Business Rules
```

For example:

```text
Reviewer
+
Assigned to Batch
+
Review evaluation open
=
May evaluate
```

---

# 63. Architecture and Interface Integration

Interface screens should never access PostgreSQL directly.

Correct:

```text
UI
 ↓
Application Service
 ↓
Database
```

Incorrect:

```text
UI
 ↓
Direct SQL
```

All business rules remain server-side.

---

# 64. Availability

The system is an academic internal application rather than a high-availability public service.

Therefore initially:

```text
Single Server
Single PostgreSQL
Single Application
```

is acceptable.

No clustering or failover system is required.

---

# 65. Scalability Path

The architecture can later grow without initially deploying distributed infrastructure.

### Stage 1 — Current

```text
1 App
1 PostgreSQL
Local Files
```

### Stage 2 — If usage grows

```text
Reverse Proxy
2 App Instances
PostgreSQL
Shared Storage
```

### Stage 3 — Only if institution-wide scale demands it

Possible:

```text
External object storage
Redis
Background worker
Database replication
```

These should not be added now.

---

# 66. Technologies to Avoid Initially

Do not introduce the following unless a measured requirement appears:

```text
Microservices
Kubernetes
Docker Swarm
Kafka
RabbitMQ
Redis
Elasticsearch
GraphQL
Separate Authentication Server
Multiple Databases
Object Storage Cluster
API Gateway
Service Mesh
```

They would increase maintenance without solving a current problem.

---

# 67. Minimum Production Components

The complete system requires only:

```text
1. User Browser

2. Reverse Proxy / Web Server

3. Modular Monolith Web Application

4. PostgreSQL

5. Protected Local File Storage

6. Scheduler

7. Application Logs
```

That is the complete operational architecture.

---

# 68. Final Architecture Diagram

```mermaid
flowchart TB

    subgraph CLIENTS[College LAN / Wi-Fi]
        S[Students]
        M[Mentors]
        R[Reviewers]
        H[Head of Projects]
        A[Admin]
    end

    subgraph SERVER[College Local Server]

        RP[Reverse Proxy / Web Server]

        subgraph APP[Modular Monolith Web Application]
            AUTH[Authentication & RBAC]
            USERS[Users & Academic Structure]
            BATCH[Batch Management]
            PROJECT[Project / Milestone / TRL]
            REVIEW[Reviews & Rubrics]
            EVAL[Evaluations]
            DISPUTE[Milestone-TRL Disputes]
            RESULT[Results & Rankings]
            FINAL[Final Submission]
            COMM[Notifications & Announcements]
            REPORT[Reports & Audit]
        end

        DB[(PostgreSQL)]
        FS[(Protected Local File Storage)]
        JOB[Scheduled Job]
        LOG[(Application Logs)]
    end

    S --> RP
    M --> RP
    R --> RP
    H --> RP
    A --> RP

    RP --> APP

    APP --> DB
    APP --> FS
    APP --> LOG

    JOB --> DB
    JOB --> APP
```

---

# 69. Architecture Decision Summary

The architecture is deliberately conservative.

### Architecture Style

**Modular Monolith**

### Deployment

**Single College Server**

### Client

**Responsive Web Browser**

### Frontend

**Server-rendered UI with JavaScript enhancement**

### Backend

**Single Web Application**

### Database

**PostgreSQL**

### Documents

**Protected Local File Storage**

### Authentication

**Application-managed login and sessions**

### Authorization

**RBAC + assignment + state + business-rule validation**

### Background Processing

**Simple scheduler**

### Notifications

**In-app only**

### Search

**PostgreSQL**

### Reporting

**Application-generated Excel/PDF**

### Backup

**Manual PostgreSQL dump + file-storage copy**

### Network

**College LAN/Wi-Fi only**

---

# 70. Final Architectural Principle

The entire system can be understood as:

```text
Browser
   ↓
Single Web Application
   ├── Business Modules
   ├── Authentication
   ├── Permissions
   ├── Workflow Rules
   └── Reporting
         │
         ├── PostgreSQL
         └── Protected File Storage
```

This is the **least-complex complete architecture** that supports the full Academic Project Management System without removing any of the agreed functionality.
