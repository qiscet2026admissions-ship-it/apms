# Academic Project Management System
## Logical Relational Database Schema

---

# 1. Purpose

This document converts the approved domain model into a relational database structure.

It defines:

**Tables → Primary Keys → Foreign Keys → Unique Constraints → Check Constraints → Important Indexes**

The schema remains mostly database-engine independent. PostgreSQL-specific SQL can be generated in the next stage.

---

# 2. Naming Convention

Recommended database naming:

```text
lowercase_snake_case
```

Examples:

```text
academic_years
semester_projects
section_offerings
mentor_assignments
reviewer_assignments
evaluation_scores
```

Primary keys shall normally follow:

```text
<table_name_singular>_id
```

Example:

```text
student_id
batch_id
review_id
```

---

# 3. users

Stores common login and profile information.

| Column | Type | Rule |
|---|---|---|
| user_id | BIGINT | PK |
| login_id | VARCHAR(100) | NOT NULL, UNIQUE |
| password_hash | VARCHAR(255) | NOT NULL |
| full_name | VARCHAR(200) | NOT NULL |
| email | VARCHAR(200) | NULL |
| phone | VARCHAR(30) | NULL |
| profile_photo_path | VARCHAR(500) | NULL |
| account_active | BOOLEAN | NOT NULL DEFAULT TRUE |
| must_change_password | BOOLEAN | NOT NULL DEFAULT TRUE |
| created_at | TIMESTAMP | NOT NULL |
| updated_at | TIMESTAMP | NOT NULL |

### Index

```text
UNIQUE(login_id)
INDEX(full_name)
```

---

# 4. roles

| Column | Type | Rule |
|---|---|---|
| role_id | SMALLINT | PK |
| role_code | VARCHAR(30) | UNIQUE, NOT NULL |
| role_name | VARCHAR(100) | NOT NULL |

Expected role codes:

```text
ADMIN
HEAD_PROJECTS
MENTOR
REVIEWER
STUDENT
```

---

# 5. user_roles

Supports multiple roles for one faculty member.

| Column | Type | Rule |
|---|---|---|
| user_role_id | BIGINT | PK |
| user_id | BIGINT | FK → users |
| role_id | SMALLINT | FK → roles |
| assigned_at | TIMESTAMP | NOT NULL |

### Constraint

```text
UNIQUE(user_id, role_id)
```

---

# 6. departments

| Column | Type | Rule |
|---|---|---|
| department_id | BIGINT | PK |
| department_code | VARCHAR(30) | UNIQUE, NOT NULL |
| department_name | VARCHAR(200) | NOT NULL |
| active | BOOLEAN | NOT NULL DEFAULT TRUE |

---

# 7. branches

| Column | Type | Rule |
|---|---|---|
| branch_id | BIGINT | PK |
| department_id | BIGINT | FK → departments |
| branch_code | VARCHAR(30) | UNIQUE, NOT NULL |
| branch_name | VARCHAR(200) | NOT NULL |
| active | BOOLEAN | NOT NULL DEFAULT TRUE |

### Index

```text
INDEX(department_id)
```

---

# 8. year_definitions

| Column | Type | Rule |
|---|---|---|
| year_id | SMALLINT | PK |
| year_number | SMALLINT | UNIQUE, NOT NULL |
| display_name | VARCHAR(30) | NOT NULL |

Example:

```text
1 | I Year
2 | II Year
3 | III Year
4 | IV Year
```

---

# 9. sections

| Column | Type | Rule |
|---|---|---|
| section_id | SMALLINT | PK |
| section_code | VARCHAR(20) | UNIQUE, NOT NULL |
| display_name | VARCHAR(50) | NOT NULL |
| active | BOOLEAN | NOT NULL DEFAULT TRUE |

Examples:

```text
I
II
III
IV
```

---

# 10. students

Stores the permanent student identity and current academic placement.

| Column | Type | Rule |
|---|---|---|
| student_id | BIGINT | PK |
| user_id | BIGINT | FK → users, UNIQUE |
| roll_number | VARCHAR(100) | UNIQUE, NOT NULL |
| branch_id | BIGINT | FK → branches |
| current_year_id | SMALLINT | FK → year_definitions, NULL |
| current_semester_no | SMALLINT | NULL |
| current_section_id | SMALLINT | FK → sections, NULL |
| student_status | VARCHAR(30) | NOT NULL |

### Check

```text
student_status IN (
 'ACTIVE',
 'DETAINED',
 'DISCONTINUED',
 'PASSED_OUT',
 'INACTIVE'
)
```

Where present:

```text
current_semester_no >= 1
```

Historical project participation shall be maintained through `student_enrollments`.

---

# 11. faculty

| Column | Type | Rule |
|---|---|---|
| faculty_id | BIGINT | PK |
| user_id | BIGINT | FK → users, UNIQUE |
| employee_id | VARCHAR(100) | UNIQUE, NOT NULL |
| department_id | BIGINT | FK → departments |
| faculty_status | VARCHAR(30) | NOT NULL |

### Check

```text
faculty_status IN (
 'ACTIVE',
 'INACTIVE',
 'RETIRED',
 'LEFT_INSTITUTION'
)
```

---

# 12. academic_years

| Column | Type | Rule |
|---|---|---|
| academic_year_id | BIGINT | PK |
| academic_year_name | VARCHAR(20) | UNIQUE, NOT NULL |
| start_year | SMALLINT | NOT NULL |
| end_year | SMALLINT | NOT NULL |
| status | VARCHAR(20) | NOT NULL |
| activated_at | TIMESTAMP | NULL |
| archived_at | TIMESTAMP | NULL |
| created_by | BIGINT | FK → users |
| created_at | TIMESTAMP | NOT NULL |

### Checks

```text
end_year = start_year + 1
```

```text
status IN ('DRAFT', 'ACTIVE', 'ARCHIVED')
```

Only one record may have `ACTIVE` status. This should be enforced using a database-specific constraint/index in the physical schema.

---

# 13. semester_projects

One Academic Year must contain two project semesters.

| Column | Type | Rule |
|---|---|---|
| semester_project_id | BIGINT | PK |
| academic_year_id | BIGINT | FK → academic_years |
| semester_no | SMALLINT | NOT NULL |
| project_no | SMALLINT | NOT NULL |
| status | VARCHAR(30) | NOT NULL |
| activated_at | TIMESTAMP | NULL |
| completed_at | TIMESTAMP | NULL |

### Constraints

```text
UNIQUE(academic_year_id, semester_no)
```

```text
semester_no IN (1,2)
```

```text
project_no IN (1,2)
```

Expected mapping:

```text
Semester 1 → Project 1
Semester 2 → Project 2
```

---

# 14. section_offerings

Represents one operational academic cohort.

| Column | Type | Rule |
|---|---|---|
| section_offering_id | BIGINT | PK |
| semester_project_id | BIGINT | FK → semester_projects |
| year_id | SMALLINT | FK → year_definitions |
| branch_id | BIGINT | FK → branches |
| section_id | SMALLINT | FK → sections |
| batch_formation_status | VARCHAR(30) | NOT NULL |
| finalised_at | TIMESTAMP | NULL |
| locked_at | TIMESTAMP | NULL |

### Unique Constraint

```text
UNIQUE(
 semester_project_id,
 year_id,
 branch_id,
 section_id
)
```

### Status Check

```text
batch_formation_status IN (
 'OPEN',
 'FINALISED',
 'LOCKED'
)
```

---

# 15. student_enrollments

Stores participation of students in a particular Semester Project cohort.

| Column | Type | Rule |
|---|---|---|
| enrollment_id | BIGINT | PK |
| student_id | BIGINT | FK → students |
| section_offering_id | BIGINT | FK → section_offerings |
| eligibility_status | VARCHAR(30) | NOT NULL |
| enrolled_at | TIMESTAMP | NOT NULL |

### Constraints

```text
UNIQUE(student_id, section_offering_id)
```

Recommended eligibility values:

```text
ELIGIBLE
INELIGIBLE
```

---

# 16. mentor_assignments

| Column | Type | Rule |
|---|---|---|
| mentor_assignment_id | BIGINT | PK |
| section_offering_id | BIGINT | FK → section_offerings |
| faculty_id | BIGINT | FK → faculty |
| assigned_by | BIGINT | FK → users |
| assigned_at | TIMESTAMP | NOT NULL |
| active | BOOLEAN | NOT NULL DEFAULT TRUE |

### Constraint

```text
UNIQUE(section_offering_id, faculty_id)
```

---

# 17. batches

| Column | Type | Rule |
|---|---|---|
| batch_id | BIGINT | PK |
| section_offering_id | BIGINT | FK → section_offerings |
| mentor_assignment_id | BIGINT | FK → mentor_assignments |
| batch_number | INTEGER | NOT NULL |
| batch_leader_student_id | BIGINT | FK → students, NULL |
| formation_status | VARCHAR(30) | NOT NULL |
| finalised_at | TIMESTAMP | NULL |
| locked_at | TIMESTAMP | NULL |
| created_at | TIMESTAMP | NOT NULL |

### Constraint

```text
UNIQUE(section_offering_id, batch_number)
```

### Status

```text
formation_status IN (
 'FORMING',
 'FINALISED',
 'LOCKED'
)
```

Batch-size validation of 2–6 students should be enforced by application/service logic or database trigger because it depends on rows in `batch_members`.

---

# 18. batch_members

| Column | Type | Rule |
|---|---|---|
| batch_member_id | BIGINT | PK |
| batch_id | BIGINT | FK → batches |
| enrollment_id | BIGINT | FK → student_enrollments |
| joined_at | TIMESTAMP | NOT NULL |

### Critical Constraint

```text
UNIQUE(enrollment_id)
```

This prevents a student from belonging to multiple Batches in the same Semester Project enrollment context.

### Additional Constraint

```text
UNIQUE(batch_id, enrollment_id)
```

---

# 19. batch_finalisation_confirmations

| Column | Type | Rule |
|---|---|---|
| confirmation_id | BIGINT | PK |
| section_offering_id | BIGINT | FK |
| mentor_assignment_id | BIGINT | FK |
| confirmed | BOOLEAN | NOT NULL |
| confirmed_at | TIMESTAMP | NULL |

### Constraint

```text
UNIQUE(
 section_offering_id,
 mentor_assignment_id
)
```

---

# 20. projects

One Batch has one semester Project.

| Column | Type | Rule |
|---|---|---|
| project_id | BIGINT | PK |
| batch_id | BIGINT | FK → batches, UNIQUE |
| approved_title | VARCHAR(500) | NULL |
| approved_problem_description | TEXT | NULL |
| approved_objectives | TEXT | NULL |
| approved_scope | TEXT | NULL |
| current_trl | SMALLINT | NOT NULL DEFAULT 1 |
| status | VARCHAR(30) | NOT NULL |
| completed_at | TIMESTAMP | NULL |

### Checks

```text
current_trl BETWEEN 1 AND 9
```

```text
status IN (
 'ACTIVE',
 'FINAL_SUBMISSION',
 'COMPLETED'
)
```

---

# 21. project_definition_changes

| Column | Type | Rule |
|---|---|---|
| change_id | BIGINT | PK |
| project_id | BIGINT | FK → projects |
| proposed_by | BIGINT | FK → users |
| field_name | VARCHAR(50) | NOT NULL |
| previous_value | TEXT | NULL |
| proposed_value | TEXT | NOT NULL |
| decision | VARCHAR(20) | NOT NULL |
| reviewed_by | BIGINT | FK → users, NULL |
| decision_at | TIMESTAMP | NULL |
| proposed_at | TIMESTAMP | NOT NULL |

### Check

```text
decision IN ('PENDING','APPROVED','REJECTED')
```

---

# 22. milestone_definitions

| Column | Type | Rule |
|---|---|---|
| milestone_definition_id | BIGINT | PK |
| semester_project_id | BIGINT | FK |
| sequence_no | INTEGER | NOT NULL |
| milestone_name | VARCHAR(300) | NOT NULL |
| description | TEXT | NULL |
| default_deadline | TIMESTAMP | NOT NULL |
| active | BOOLEAN | NOT NULL DEFAULT TRUE |

### Constraint

```text
UNIQUE(semester_project_id, sequence_no)
```

---

# 23. milestone_progress

| Column | Type | Rule |
|---|---|---|
| milestone_progress_id | BIGINT | PK |
| project_id | BIGINT | FK |
| milestone_definition_id | BIGINT | FK |
| status | VARCHAR(20) | NOT NULL |
| effective_deadline | TIMESTAMP | NOT NULL |
| student_note | TEXT | NULL |
| approved_by | BIGINT | FK → faculty, NULL |
| approved_at | TIMESTAMP | NULL |

### Constraint

```text
UNIQUE(project_id, milestone_definition_id)
```

### Status

```text
status IN ('PENDING','APPROVED')
```

`OVERDUE` should be calculated rather than stored:

```text
effective_deadline < CURRENT_TIMESTAMP
AND status = 'PENDING'
```

---

# 24. milestone_deadline_extensions

| Column | Type | Rule |
|---|---|---|
| extension_id | BIGINT | PK |
| milestone_definition_id | BIGINT | FK |
| project_id | BIGINT | FK → projects, NULL |
| new_deadline | TIMESTAMP | NOT NULL |
| set_by | BIGINT | FK → users |
| set_at | TIMESTAMP | NOT NULL |

`project_id = NULL` indicates a global extension.

---

# 25. progress_logs

| Column | Type | Rule |
|---|---|---|
| progress_log_id | BIGINT | PK |
| project_id | BIGINT | FK |
| mentor_faculty_id | BIGINT | FK → faculty |
| work_completed | TEXT | NOT NULL |
| pending_work | TEXT | NOT NULL |
| issues_blockers | TEXT | NULL |
| next_action | TEXT | NOT NULL |
| created_at | TIMESTAMP | NOT NULL |
| updated_at | TIMESTAMP | NOT NULL |

---

# 26. progress_comments

| Column | Type | Rule |
|---|---|---|
| progress_comment_id | BIGINT | PK |
| progress_log_id | BIGINT | FK |
| author_user_id | BIGINT | FK → users |
| comment_text | TEXT | NOT NULL |
| created_at | TIMESTAMP | NOT NULL |
| updated_at | TIMESTAMP | NOT NULL |

Users may edit/delete only their own comments through application permission checks.

---

# 27. project_discussions

| Column | Type | Rule |
|---|---|---|
| discussion_id | BIGINT | PK |
| project_id | BIGINT | FK |
| author_user_id | BIGINT | FK |
| message_text | TEXT | NOT NULL |
| created_at | TIMESTAMP | NOT NULL |

Discussion records should not expose normal update/delete operations after creation.

---

# 28. venues

| Column | Type | Rule |
|---|---|---|
| venue_id | BIGINT | PK |
| venue_name | VARCHAR(200) | NOT NULL |
| location_description | VARCHAR(500) | NULL |
| active | BOOLEAN | NOT NULL DEFAULT TRUE |

---

# 29. reviews

| Column | Type | Rule |
|---|---|---|
| review_id | BIGINT | PK |
| semester_project_id | BIGINT | FK |
| review_number | INTEGER | NOT NULL |
| review_name | VARCHAR(100) | NOT NULL |
| evaluation_deadline | TIMESTAMP | NULL |
| expected_trl | SMALLINT | NULL |
| status | VARCHAR(30) | NOT NULL |
| published_at | TIMESTAMP | NULL |

### Constraint

```text
UNIQUE(semester_project_id, review_number)
```

### Expected TRL Check

```text
expected_trl IS NULL
OR expected_trl BETWEEN 1 AND 9
```

---

# 30. review_sessions

| Column | Type | Rule |
|---|---|---|
| review_session_id | BIGINT | PK |
| review_id | BIGINT | FK |
| section_offering_id | BIGINT | FK |
| review_date | DATE | NOT NULL |
| start_time | TIME | NOT NULL |
| end_time | TIME | NOT NULL |
| venue_id | BIGINT | FK → venues |
| status | VARCHAR(20) | NOT NULL |

### Checks

```text
end_time > start_time
```

```text
status IN ('SCHEDULED','CANCELLED','COMPLETED')
```

Mentor, Reviewer and venue overlap checks require transactional/service validation or database exclusion constraints in PostgreSQL.

---

# 31. review_batch_sessions

| Column | Type | Rule |
|---|---|---|
| review_batch_session_id | BIGINT | PK |
| review_session_id | BIGINT | FK |
| batch_id | BIGINT | FK |

### Constraint

```text
UNIQUE(review_session_id, batch_id)
```

A Batch should normally belong to only one session for the same Review.

---

# 32. reviewer_assignments

| Column | Type | Rule |
|---|---|---|
| reviewer_assignment_id | BIGINT | PK |
| review_id | BIGINT | FK |
| batch_id | BIGINT | FK |
| reviewer_faculty_id | BIGINT | FK → faculty |
| assigned_by | BIGINT | FK → users |
| assigned_at | TIMESTAMP | NOT NULL |
| active | BOOLEAN | NOT NULL DEFAULT TRUE |

### Constraint

```text
UNIQUE(review_id, batch_id)
```

Application/database validation must ensure:

```text
reviewer_faculty_id != Batch Mentor faculty_id
```

---

# 33. rubrics

| Column | Type | Rule |
|---|---|---|
| rubric_id | BIGINT | PK |
| review_id | BIGINT | FK |
| evaluator_type | VARCHAR(20) | NOT NULL |
| rubric_name | VARCHAR(200) | NOT NULL |
| status | VARCHAR(20) | NOT NULL |

### Checks

```text
evaluator_type IN ('COMMON','MENTOR','REVIEWER')
```

```text
status IN ('DRAFT','PUBLISHED','LOCKED')
```

---

# 34. rubric_criteria

| Column | Type | Rule |
|---|---|---|
| criterion_id | BIGINT | PK |
| rubric_id | BIGINT | FK |
| sequence_no | INTEGER | NOT NULL |
| criterion_name | VARCHAR(500) | NOT NULL |
| criterion_type | VARCHAR(20) | NOT NULL |
| max_marks | INTEGER | NOT NULL |

### Constraints

```text
UNIQUE(rubric_id, sequence_no)
```

```text
criterion_type IN ('GROUP','INDIVIDUAL')
```

```text
max_marks >= 0
```

---

# 35. review_document_requirements

| Column | Type | Rule |
|---|---|---|
| requirement_id | BIGINT | PK |
| review_id | BIGINT | FK |
| document_name | VARCHAR(300) | NOT NULL |
| required | BOOLEAN | NOT NULL DEFAULT TRUE |
| sequence_no | INTEGER | NOT NULL |

### Constraint

```text
UNIQUE(review_id, sequence_no)
```

---

# 36. file_records

Stores metadata for physical files.

| Column | Type | Rule |
|---|---|---|
| file_id | BIGINT | PK |
| original_file_name | VARCHAR(500) | NOT NULL |
| stored_file_name | VARCHAR(500) | NOT NULL |
| storage_path | VARCHAR(1000) | NOT NULL |
| mime_type | VARCHAR(200) | NULL |
| file_size_bytes | BIGINT | NULL |
| uploaded_by | BIGINT | FK → users |
| uploaded_at | TIMESTAMP | NOT NULL |

Physical files should remain outside the relational database unless there is a specific requirement to store binary data inside the DB.

---

# 37. review_submissions

| Column | Type | Rule |
|---|---|---|
| review_submission_id | BIGINT | PK |
| review_id | BIGINT | FK |
| batch_id | BIGINT | FK |
| requirement_id | BIGINT | FK |
| current_file_version_id | BIGINT | NULL |

### Constraint

```text
UNIQUE(review_id, batch_id, requirement_id)
```

---

# 38. file_versions

| Column | Type | Rule |
|---|---|---|
| file_version_id | BIGINT | PK |
| review_submission_id | BIGINT | FK |
| file_id | BIGINT | FK → file_records |
| version_no | INTEGER | NOT NULL |
| uploaded_by | BIGINT | FK → users |
| uploaded_at | TIMESTAMP | NOT NULL |

### Constraint

```text
UNIQUE(review_submission_id, version_no)
```

---

# 39. student_review_attendance

| Column | Type | Rule |
|---|---|---|
| attendance_id | BIGINT | PK |
| review_id | BIGINT | FK |
| batch_member_id | BIGINT | FK |
| attendance_status | VARCHAR(10) | NOT NULL |

### Constraint

```text
UNIQUE(review_id, batch_member_id)
```

### Check

```text
attendance_status IN ('PRESENT','AB')
```

---

# 40. evaluations

| Column | Type | Rule |
|---|---|---|
| evaluation_id | BIGINT | PK |
| review_id | BIGINT | FK |
| batch_id | BIGINT | FK |
| evaluator_faculty_id | BIGINT | FK |
| evaluator_type | VARCHAR(20) | NOT NULL |
| rubric_id | BIGINT | FK |
| status | VARCHAR(20) | NOT NULL |
| overall_remark | TEXT | NULL |
| original_draft_creator_id | BIGINT | FK → users |
| final_submitter_id | BIGINT | FK → users, NULL |
| submitted_at | TIMESTAMP | NULL |
| locked_at | TIMESTAMP | NULL |

### Constraint

```text
UNIQUE(review_id, batch_id, evaluator_type)
```

### Checks

```text
evaluator_type IN ('MENTOR','REVIEWER')
```

```text
status IN (
 'DRAFT',
 'SUBMITTED',
 'REOPENED',
 'LOCKED'
)
```

---

# 41. evaluation_scores

| Column | Type | Rule |
|---|---|---|
| evaluation_score_id | BIGINT | PK |
| evaluation_id | BIGINT | FK |
| criterion_id | BIGINT | FK |
| batch_member_id | BIGINT | FK, NULL |
| score | INTEGER | NULL |
| is_ab | BOOLEAN | NOT NULL DEFAULT FALSE |

For Group criteria:

```text
batch_member_id = NULL
```

For Individual criteria:

```text
batch_member_id != NULL
```

Application validation shall enforce:

```text
0 <= score <= criterion.max_marks
```

If `is_ab = TRUE`, score shall normally be NULL.

---

# 42. evaluation_submission_snapshots

| Column | Type | Rule |
|---|---|---|
| snapshot_id | BIGINT | PK |
| evaluation_id | BIGINT | FK |
| review_submission_id | BIGINT | FK |
| file_version_id | BIGINT | FK |

### Constraint

```text
UNIQUE(
 evaluation_id,
 review_submission_id
)
```

This records the exact file version evaluated.

---

# 43. milestone_trl_challenges

| Column | Type | Rule |
|---|---|---|
| challenge_id | BIGINT | PK |
| review_id | BIGINT | FK |
| project_id | BIGINT | FK |
| reviewer_assignment_id | BIGINT | FK |
| status | VARCHAR(20) | NOT NULL |
| resolution_deadline | TIMESTAMP | NULL |
| final_milestone_definition_id | BIGINT | FK, NULL |
| final_trl | SMALLINT | NULL |
| resolved_at | TIMESTAMP | NULL |

### Checks

```text
status IN ('UNRESOLVED','RESOLVED')
```

```text
final_trl IS NULL
OR final_trl BETWEEN 1 AND 9
```

Normally only one unresolved challenge should exist for the same Project and Review.

---

# 44. milestone_trl_proposals

| Column | Type | Rule |
|---|---|---|
| proposal_id | BIGINT | PK |
| challenge_id | BIGINT | FK |
| proposed_by_faculty_id | BIGINT | FK |
| proposed_milestone_definition_id | BIGINT | FK |
| proposed_trl | SMALLINT | NOT NULL |
| proposed_at | TIMESTAMP | NOT NULL |
| active | BOOLEAN | NOT NULL DEFAULT TRUE |

### Check

```text
proposed_trl BETWEEN 1 AND 9
```

The application shall maintain only one current active proposal per participant while retaining proposal history if desired.

---

# 45. result_releases

| Column | Type | Rule |
|---|---|---|
| result_release_id | BIGINT | PK |
| review_id | BIGINT | FK |
| section_offering_id | BIGINT | FK |
| released | BOOLEAN | NOT NULL DEFAULT FALSE |
| released_by | BIGINT | FK → users, NULL |
| released_at | TIMESTAMP | NULL |

### Constraint

```text
UNIQUE(review_id, section_offering_id)
```

Release validation must ensure:

```text
all required evaluations submitted
AND no unresolved blocking challenge
```

---

# 46. ranking_configurations

| Column | Type | Rule |
|---|---|---|
| ranking_configuration_id | BIGINT | PK |
| semester_project_id | BIGINT | FK, UNIQUE |
| review_component_weight | INTEGER | NOT NULL |
| trl_weight | INTEGER | NOT NULL |
| milestone_weight | INTEGER | NOT NULL |
| review_combination_method | VARCHAR(100) | NULL |

### Checks

```text
review_component_weight BETWEEN 0 AND 100
trl_weight BETWEEN 0 AND 100
milestone_weight BETWEEN 0 AND 100
```

```text
review_component_weight
+ trl_weight
+ milestone_weight
= 100
```

---

# 47. review_weights

Supports a variable number of reviews.

| Column | Type | Rule |
|---|---|---|
| review_weight_id | BIGINT | PK |
| ranking_configuration_id | BIGINT | FK |
| review_id | BIGINT | FK |
| weight | INTEGER | NOT NULL |

### Constraint

```text
UNIQUE(
 ranking_configuration_id,
 review_id
)
```

The rule governing the total of all Review weights will be finalised with the review-combination formula.

---

# 48. final_submission_checklist_items

| Column | Type | Rule |
|---|---|---|
| checklist_item_id | BIGINT | PK |
| semester_project_id | BIGINT | FK |
| item_name | VARCHAR(300) | NOT NULL |
| required | BOOLEAN | NOT NULL DEFAULT TRUE |
| sequence_no | INTEGER | NOT NULL |

### Constraint

```text
UNIQUE(semester_project_id, sequence_no)
```

---

# 49. semester_submission_settings

Stores semester-wide final submission deadline.

| Column | Type | Rule |
|---|---|---|
| semester_submission_setting_id | BIGINT | PK |
| semester_project_id | BIGINT | FK, UNIQUE |
| submission_deadline | TIMESTAMP | NOT NULL |

---

# 50. final_submissions

| Column | Type | Rule |
|---|---|---|
| final_submission_id | BIGINT | PK |
| project_id | BIGINT | FK, UNIQUE |
| status | VARCHAR(20) | NOT NULL |
| submitted_by | BIGINT | FK → users, NULL |
| submitted_at | TIMESTAMP | NULL |
| is_late | BOOLEAN | NOT NULL DEFAULT FALSE |
| mentor_comment | TEXT | NULL |
| approved_by_faculty_id | BIGINT | FK, NULL |
| approved_at | TIMESTAMP | NULL |

### Status

```text
SUBMITTED
RETURNED
RESUBMITTED
APPROVED
```

---

# 51. final_submission_files

| Column | Type | Rule |
|---|---|---|
| final_submission_file_id | BIGINT | PK |
| final_submission_id | BIGINT | FK |
| checklist_item_id | BIGINT | FK |
| file_id | BIGINT | FK → file_records |

### Constraint

```text
UNIQUE(
 final_submission_id,
 checklist_item_id
)
```

Replacing a file before final approval updates this association to the latest file.

After approval, modification is blocked.

---

# 52. ranking_snapshots

Created when final ranking freezes.

| Column | Type | Rule |
|---|---|---|
| ranking_snapshot_id | BIGINT | PK |
| semester_project_id | BIGINT | FK |
| ranking_type | VARCHAR(20) | NOT NULL |
| frozen_at | TIMESTAMP | NOT NULL |

### Constraint

```text
UNIQUE(
 semester_project_id,
 ranking_type
)
```

### Check

```text
ranking_type IN ('STUDENT','BATCH')
```

---

# 53. student_ranking_results

| Column | Type | Rule |
|---|---|---|
| student_ranking_result_id | BIGINT | PK |
| ranking_snapshot_id | BIGINT | FK |
| student_id | BIGINT | FK |
| batch_id | BIGINT | FK |
| final_score | INTEGER | NOT NULL |
| individual_component_score | INTEGER | NOT NULL |
| rank_position | INTEGER | NOT NULL |

### Constraint

```text
UNIQUE(ranking_snapshot_id, student_id)
```

---

# 54. batch_ranking_results

| Column | Type | Rule |
|---|---|---|
| batch_ranking_result_id | BIGINT | PK |
| ranking_snapshot_id | BIGINT | FK |
| batch_id | BIGINT | FK |
| final_score | INTEGER | NOT NULL |
| group_component_score | INTEGER | NOT NULL |
| rank_position | INTEGER | NOT NULL |

### Constraint

```text
UNIQUE(ranking_snapshot_id, batch_id)
```

---

# 55. notifications

| Column | Type | Rule |
|---|---|---|
| notification_id | BIGINT | PK |
| user_id | BIGINT | FK |
| notification_type | VARCHAR(50) | NOT NULL |
| title | VARCHAR(300) | NOT NULL |
| message | TEXT | NOT NULL |
| related_entity_type | VARCHAR(100) | NULL |
| related_entity_id | BIGINT | NULL |
| created_at | TIMESTAMP | NOT NULL |
| read_at | TIMESTAMP | NULL |
| cleared_at | TIMESTAMP | NULL |

### Index

```text
INDEX(user_id, read_at)
```

---

# 56. announcements

| Column | Type | Rule |
|---|---|---|
| announcement_id | BIGINT | PK |
| created_by | BIGINT | FK → users |
| title | VARCHAR(300) | NOT NULL |
| message | TEXT | NOT NULL |
| attachment_file_id | BIGINT | FK → file_records, NULL |
| active | BOOLEAN | NOT NULL DEFAULT TRUE |
| created_at | TIMESTAMP | NOT NULL |
| updated_at | TIMESTAMP | NOT NULL |

---

# 57. announcement_targets

| Column | Type | Rule |
|---|---|---|
| announcement_target_id | BIGINT | PK |
| announcement_id | BIGINT | FK |
| target_type | VARCHAR(30) | NOT NULL |
| target_id | BIGINT | NULL |

Possible targets:

```text
ALL
BRANCH
SECTION
MENTOR
REVIEWER
```

---

# 58. announcement_reads

| Column | Type | Rule |
|---|---|---|
| announcement_read_id | BIGINT | PK |
| announcement_id | BIGINT | FK |
| user_id | BIGINT | FK |
| read_at | TIMESTAMP | NOT NULL |

### Constraint

```text
UNIQUE(announcement_id, user_id)
```

---

# 59. audit_logs

| Column | Type | Rule |
|---|---|---|
| audit_id | BIGINT | PK |
| user_id | BIGINT | FK → users |
| action_code | VARCHAR(100) | NOT NULL |
| entity_type | VARCHAR(100) | NOT NULL |
| entity_id | BIGINT | NULL |
| old_value | TEXT/JSON | NULL |
| new_value | TEXT/JSON | NULL |
| created_at | TIMESTAMP | NOT NULL |

### Recommended Indexes

```text
INDEX(user_id, created_at)
INDEX(entity_type, entity_id)
INDEX(action_code)
```

---

# 60. Important Foreign-Key Delete Policy

Academic/project data should generally **not use cascading physical deletion**.

Recommended behaviour:

| Parent | Child | Delete Behaviour |
|---|---|---|
| Academic Year | Semester Project | RESTRICT |
| Semester Project | Section Offering | RESTRICT |
| Section Offering | Batch | RESTRICT |
| Batch | Project | RESTRICT |
| Review | Evaluation | RESTRICT |
| Evaluation | Scores | RESTRICT |
| User | Academic records | RESTRICT |
| File metadata | Submitted evidence | RESTRICT |

Most removal operations should use status flags rather than DELETE.

---

# 61. Important Indexes

Besides primary and unique indexes, add indexes on high-use foreign keys and filters.

```text
students(branch_id, current_year_id, current_section_id)

student_enrollments(section_offering_id)

mentor_assignments(section_offering_id, active)

batches(section_offering_id, mentor_assignment_id)

batch_members(batch_id)

projects(batch_id, status)

milestone_progress(project_id, status)

reviews(semester_project_id, review_number)

review_sessions(review_id, section_offering_id)

reviewer_assignments(reviewer_faculty_id, review_id)

evaluations(review_id, batch_id, status)

evaluation_scores(evaluation_id)

milestone_trl_challenges(project_id, status)

result_releases(review_id, section_offering_id)

notifications(user_id, read_at)

audit_logs(entity_type, entity_id)
```

---

# 62. Important Transaction Boundaries

The following operations should execute within database transactions:

```text
Batch creation + member allocation

Batch finalisation

Mentor/Reviewer reassignment

Evaluation final submission

Evaluation reopening/resubmission

Milestone/TRL challenge resolution

Section result release

Final submission approval

Ranking freeze

Semester transition

Academic-year archiving
```

This prevents partial updates from leaving the system in an invalid state.

---

# 63. Derived Values

The following should normally be calculated rather than redundantly stored:

### Batch Size

```text
COUNT(batch_members)
```

### Milestone Overdue

```text
effective_deadline < CURRENT_TIMESTAMP
AND status = 'PENDING'
```

### Milestone Progress

```text
approved_milestones
/
configured_milestones
× 100
```

### TRL Progress

```text
current_trl / 9 × 100
```

### Evaluation Total

```text
SUM(applicable evaluation_scores)
```

### Ranking Availability

Calculated according to Section result-release state.

### Final Ranking

Calculated dynamically until frozen.

---

# 64. Database-Enforced vs Application-Enforced Rules

Some rules map directly to database constraints.

### Database-Enforced Examples

```text
Unique Roll Number
Unique Employee ID
Unique Batch Number within SectionOffering
Unique Reviewer per Batch per Review
TRL between 1 and 9
Ranking component total = 100
Whole-number marks
One Batch membership per Enrollment
```

Other rules require transactional application/service validation.

### Application-Enforced Examples

```text
Batch size 2–6
All Section students assigned before finalisation
All Mentors confirm Batch finalisation
Semester II cannot start before Semester I completion
Mentor cannot review own Batch
Milestone sequence enforcement
Review schedule overlap detection
Rubric lock after first evaluation
Result release readiness
Milestone/TRL agreement workflow
Final project completion checks
Academic-year archive readiness
```

---

# 65. Relational Core

The most important relational path is:

```text
academic_years
    ↓
semester_projects
    ↓
section_offerings
    ↓
batches
    ↓
projects
```

Student membership follows:

```text
students
    ↓
student_enrollments
    ↓
batch_members
    ↓
batches
```

Review evaluation follows:

```text
reviews
   ↓
reviewer_assignments
   ↓
evaluations
   ↓
evaluation_scores
```

Milestone management follows:

```text
semester_projects
   ↓
milestone_definitions
   ↓
milestone_progress
   ↓
projects
```

Result release follows:

```text
review
 +
section_offering
   ↓
result_release
```

---

# 66. Schema Status

The logical relational model is now sufficiently defined to proceed to physical database implementation.

The next stage should be:

**PostgreSQL Physical Schema**

That stage will create actual SQL containing:

```text
CREATE TABLE
PRIMARY KEY
FOREIGN KEY
CHECK
UNIQUE
INDEX
partial unique indexes
constraints
triggers where necessary
```

It should also define the database mechanisms for the harder rules such as:

```text
one active academic year
review scheduling conflicts
one unresolved Milestone/TRL challenge
ranking configuration validation
archive protection
```
