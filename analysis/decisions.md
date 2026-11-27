# Academic Project Management System
## Implementation Decisions

Decisions taken after the baseline analysis documents. Where a decision changes
an earlier document, this file takes precedence.

---

# D-01 — Review 1 and Review 2 Rubric and Scoring

**Status:** Agreed (Semester I, Review 1 and Review 2)

### Rubric

One common rubric is used by both Mentor and Reviewer (BR-154, common option).

| Section | Criterion | Max |
|---|---|---:|
| M1 — Individual Evaluation (40%) | Operational Knowledge | 5 |
| | System Monitoring & Analysis | 10 |
| | Individual Contribution | 10 |
| | Presentation | 5 |
| | **M1 total** | **30** |
| M2 — Group Evaluation (60%) | Operational Performance | 5 |
| | Performance Monitoring & Evaluation | 10 |
| | Deployment Documentation | 10 |
| | Presentation | 5 |
| | **M2 total** | **30** |

### Formulas (per student, per evaluator)

```text
Total (out of 30)    = SUM(M1 criteria) × 0.4 + SUM(M2 criteria) × 0.6
Mentor score   (/4)  = (Mentor Total   / 30) × 4
Reviewer score (/6)  = (Reviewer Total / 30) × 6
Review score   (/10) = Mentor score + Reviewer score
```

Source: evaluation spreadsheet formulas
`=SUM(F:I)*0.4+SUM(J:M)*0.6`, `=(N/30)*4` (Mentor), `=(N/30)*6` (Reviewer).

### Schema impact

The logical schema needs:

- `rubrics.individual_weight_pct`, `rubrics.group_weight_pct`
  (check: sum = 100)
- `reviews.mentor_score_max`, `reviews.reviewer_score_max`
  (here 4 and 6)

These replace the "Mentor–Reviewer score weightage" configuration item (SRS §37)
for reviews that use this scheme.

### Open points

1. **Absent student (AB):** confirmed by D-06 — M1 is not awarded, so
   Total = SUM(M2) × 0.6 (Mentor max 2.4 → 2, Reviewer max 3.6 → 4 after rounding).
2. **Rounding:** resolved by D-06 — each evaluator score is rounded half-up to a whole number.
3. How review scores combine into the final ranking — see D-02.
4. **Review-wise ranking:** BR-236/237 rank on a whole-number rounded score.
   With review scores out of 10, rounding to whole numbers would create many
   ties. To confirm whether review-wise rankings use the 2-decimal score.

---

# D-02 — Review 3 (Tentative)

**Status:** Tentative

- Review 3 is evaluated by the **Reviewer only**. There is **no Mentor evaluation**.
- Review 3 is marked **out of 80**.
- Review 3 temporarily uses the **same rubric as D-01** (M1 Individual 40%,
  M2 Group 60%, Total out of 30):

```text
Review 3 score (/80) = (Reviewer Total / 30) × 80
```

| Review | Mentor | Reviewer | Marks |
|---|---:|---:|---:|
| Review 1 | 4 | 6 | 10 |
| Review 2 | 4 | 6 | 10 |
| Review 3 | — | 80 | 80 |
| **Total** | | | **100** |

### Schema / rule impact

- A review must be able to have **no Mentor evaluation**
  (`reviews.mentor_score_max = 0` or a `mentor_evaluation_required` flag).
- Result-release readiness (BR-215) and the Head's pending-evaluation counts
  must then require only Reviewer evaluations for that review.
- BR-123/BR-154 assume both evaluators; they need an exception for this case.

### Open points

1. Review 3 rubric is temporary — may be replaced by a dedicated final-review rubric.
2. Whether the review-marks part of the final ranking is simply
   Review 1 + Review 2 + Review 3 = 100.

---

# D-03 — Resolved Document Inconsistencies (Tentative)

**Status:** Tentative — chosen so implementation can start; confirm or change.

| # | Inconsistency | Decision |
|---|---|---|
| 1 | SRS §3 orders the hierarchy *Academic Year → Year → Semester*, while BR-11 and SRS §51 use *Academic Year → Semester → Year*. | Use **Academic Year → Semester → Year → Branch → Section → Batch** (BR-11, BR-276) for navigation and context. A student's own placement is still stored as Year + Semester + Branch + Section. |
| 2 | SRS §4 says a new academic year can be **created** only after the previous one is archived; BR-07/BR-08 only block **activation** and allow a Draft. | A new academic year may be **created as Draft** at any time (one Draft at most). **Activation** is blocked until the previous year is archived (BR-07). |
| 3 | SRS §15 treats *Overdue* as a display state; BR-89 lists it as a milestone status. | Stored milestone status is only **Pending / Approved**. **Overdue** is derived at display time (Pending and deadline passed, including extensions). |

---

# D-04 — Attendance and When Evaluation Opens

**Status:** Agreed

- **Attendance:** the Reviewer marks students absent (AB) at the review. The Mentor
  may or may not mark the same student AB; each evaluator's AB applies only to
  their own evaluation. The Mentor's form shows which students the Reviewer marked
  AB (information only, never the Reviewer's marks).
  This replaces the single per-review `student_review_attendance` record
  (Logical Schema §39) with absence recorded per evaluation.
- **Evaluation opens** as soon as the review schedule is published; evaluators do
  not wait for the session date. Submission closes at the evaluation deadline
  unless the Head extends it or reopens an evaluation.

---

# D-05 — Ranking Calculation

**Status:** Agreed (review component); tentative (TRL and milestone scales)

Per student, per semester:

```text
Review %    = Σ review scores / Σ review maxima × 100     (released reviews only)
TRL %       = (TRL − 1) / 8 × 100                          (TRL 1 → 0%, TRL 9 → 100%)
Milestone % = approved milestones / total milestones × 100 (each milestone equal, BR-98)
Final score = Review % × review weight + TRL % × TRL weight + Milestone % × milestone weight
              (weights from Semester Setup, total 100%; shown rounded to a whole number, BR-236)
```

- With an unresolved Milestone/TRL challenge, TRL % and Milestone % count 0 (BR-208).
- A review score is the Mentor score + the Reviewer score (D-01, D-02); an absent
  student's score is the Group part only (BR-170).
- **Review-wise rankings** use the review score to 2 decimals; **final rankings** use the
  rounded whole-number score (BR-236/237).
- **Ties:** students — higher Individual-section marks; Batches — higher Group-section
  marks; then the same rank. Dense ranking 1, 1, 2 … (BR-238..BR-244).
- **Batch score** = average of its members' scores (absent members included, BR-241).
- Only Sections whose results are released take part; the rank is across the whole
  semester and filters never change it (BR-225..BR-227, BR-247).
- Challenge interpretations from Step 11 confirmed: the "Milestone value" is the highest
  approved milestone; after resolution the Mentor continues normal progress.

---

# D-06 — Rounding, Absence, Publication by Section, Discarding a Draft Year

**Status:** Agreed (2026-10-04)

1. **Rounding.** Each evaluator's score is rounded **half-up to a whole number**, then the
   Mentor and Reviewer scores are added (Excel `ROUND(x,0)` on each score cell).
   Examples: 3.13 → 3, 4.5 → 5, 71.47 → 71. The precision is a per-review setting
   (whole / 1 / 2 decimals, default whole) and is fixed once the review is published.
2. **Absent student.** Confirmed: the score is the Group part only (Total = SUM(M2) × 0.6),
   then rounded as above.
3. **Publication by Section.** The Head publishes a review **Section by Section**, as each
   Section becomes ready (Batches finalised, every Batch in a session, every Batch with a
   Reviewer when the Reviewer evaluates). The first publication fixes the rubric and scoring
   for all Sections. Evaluation, document upload, challenges, notifications, Batch locking
   and result release work per published Section. Replaces the single review-wide
   publication of BR-137/BR-145.
4. **Discarding a Draft year.** The Head of Projects (or Admin) may discard an academic year
   that is still a Draft. Its semesters, milestones, checklist, ranking settings, reviews,
   rubrics and TRL descriptions are deleted; the action is audited. An activated year is
   never deleted (it is archived).

---

# D-07 — Completed Semester Is Read-Only

**Status:** Agreed (2026-10-04)

BR-06 and BR-115 conflicted. **BR-06 wins:** once a semester is completed, its project
records are read-only — problem definition and proposals, milestone notes, progress
entries and their comments, and the discussion. Editing a progress entry is allowed while
the semester is being configured or is active, even after the project itself is completed
(BR-109, BR-110). An archived year stays read-only as before (BR-273).

---

# D-08 — Assistant (Chatbot)

**Status:** Agreed (2026-10-04)

- An in-app assistant answers questions for **every role from the start**. No MCP server: external
  assistants such as Claude Desktop are not needed (decided 2026-10-04). The tool layer is kept
  separate from the chat loop, so one could still be added later.
- Language model: **Sarvam `sarvam-105b`** (OpenAI-style chat completions with tool calls). Questions
  may be asked in Indian languages. Student names and marks needed for an answer are sent to Sarvam.
- **Read-only.** Eight tools wrap existing services: my_tasks, find_projects, project_status,
  review_status, pending_evaluations, results, ranking, explain_rule. Each runs as the signed-in
  user through the same permission checks as the pages; nothing is visible that the pages hide.
- The ranking formula and weightages (D-05, UC-16, BR-230..BR-234) and ranking percentage breakdowns
  are given to the Head and Admin only (BR-245).
- Every question is audited; per-user daily limits apply; the Admin can switch the assistant off.
