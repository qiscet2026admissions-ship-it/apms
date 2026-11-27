# APMS — Open Tickets

Found while taking **IV Year · ECE · Section I** (60 students, 12 Batches) through a full Semester I by hand in the
browser on 07 Oct 2026: Mentors → Batches → problems → Reviews 1–3 → evaluations → a Milestone/TRL issue → results →
milestones and TRL → final submission. Logins used: Head `EMP1021`, Admin `EMP0001`, Mentors `EMP2006` and `EMP2016`,
Leaders `22ECA01`, `22ECA06`, …

Priority: **P1** wrong behaviour or blocks a task · **P2** slows users down a lot · **P3** polish.
Paths are relative to `backend/`. Change **Status** as tickets move: Open → In progress → Done.
Plan and tests for each ticket: [TICKETS-PLAN.md](TICKETS-PLAN.md) · run them with `pytest -m ticket`.

| ID | Pri | Area | Title | Status |
|---|---|---|---|---|
| [T-01](#t-01) | P1 | Reviews | Marks and results are possible before the review session takes place | Done |
| [T-02](#t-02) | P1 | Dashboard | Head is not told that Sections have no Mentor | Done |
| [T-03](#t-03) | P1 | Final submission | "Approve and Complete Project" offered when it will be refused | Done |
| [T-04](#t-04) | P1 | Evaluations | Opening an evaluation form creates a Draft | Done |
| [T-05](#t-05) | P2 | Mentors | Mentors page: no filter, 200 rows, jumps to top after each Add | Done |
| [T-06](#t-06) | P2 | Mentors, Reviewers | Person dropdowns preselect the first name, show no ID, not grouped | Done |
| [T-07](#t-07) | P2 | Milestones | Milestones approved one click at a time; no bulk approval | Done |
| [T-08](#t-08) | P2 | Evaluations | No "Next Batch" after submitting an evaluation | Done |
| [T-09](#t-09) | P2 | Dashboard | "Final submission to review" opens the wrong tab | Done |
| [T-10](#t-10) | P3 | Issues | "Challenge Milestone / TRL" entry is labelled just "Open" | Done |
| [T-11](#t-11) | P2 | Batches | Choosing a Leader does not tick the student; an error clears every tick | Done |
| [T-12](#t-12) | P2 | Projects | Students propose a problem one field at a time | Done |
| [T-13](#t-13) | P2 | Reviews | No way to copy the document checklist from another review | Done |
| [T-14](#t-14) | P3 | Results | Separate rubrics list every criterion twice, half the cells blank | Done |
| [T-15](#t-15) | P3 | Reviews | Review list says "Rubric: 2 to fix" for non-rubric problems | Done |
| [T-16](#t-16) | P3 | Dashboard | Completed review's session still under "Upcoming Review Sessions" | Done |
| [T-17](#t-17) | P3 | Wording | Stale and off-style messages | Done |
| [T-18](#t-18) | P3 | Accessibility | Session form labels are not linked to their inputs | Done |
| [T-19](#t-19) | P3 | Projects | Clicking a row in the Projects list does nothing | Done |
| [T-20](#t-20) | P1 | Reviews | A Section that forms Batches after a review completed can never be reviewed | Done |
| [T-21](#t-21) | P3 | Projects | "Next Batch" disappears once a project is completed | Done |

---

## T-01
**Marks and results are possible before the review session takes place** · P1 · Reviews · Done (07 Oct 2026)

- **Where:** `/evaluations/<review>/<batch>/<kind>/`, `/results/` · `apps/evaluations/policies.py` (`_review_running`),
  `apps/results/services.py` (`readiness`)
- **Observed:** Review 1's only session is Wed 14 Oct 10:00. On 07 Oct both Mentors submitted every evaluation and the
  Head released the results. Batches also lock only when the session starts, so in this order the Batches were still
  open while results were already public.
- **Expected:** decide the rule. Suggested: a Batch can be evaluated only once its own session has started, and
  release is blocked while any of the Section's Batches has a session still in the future.
- **Reproduce:** publish a review with a session next week → evaluate as Mentor and Reviewer → release as Head.
- **Decided (07 Oct 2026):** marks open only when the Batch's presentation starts.
- **Done:** `evaluation.edit` checks `reviews.scheduling.marking_closed(review, batch)`; a Batch with no session
  counts as not started. The form shows "Marks open when Batch 3's Review 1 session starts (Wed 14 Oct, 10:00).";
  release lists "N Batches have not had their Review 1 session yet.". Test shortcut `mark_published` now gives every
  Batch a session that started yesterday; review-cycle tests use past sessions.

## T-02
**Head is not told that Sections have no Mentor** · P1 · Dashboard · Done (07 Oct 2026)

- **Where:** `/` (Head) · `apps/dashboard/services.py` (`head_attention`, stat tiles in `head`)
- **Observed:** with 200 Year × Branch × Section groups of Active students and 1 with Mentors, the dashboard showed
  "Sections 0" and Needs Attention said nothing about Mentors. `head_attention` only checks Sections that already
  have an offering, and offerings are created on the first Mentor assignment.
- **Expected:** "199 Sections have students but no Mentor" linking to the Mentors page (filtered once T-05 adds
  filters). "Sections" should count Sections with students in the active semester, not only ones with Batches.
- **Also:** "Batches not finalised in 1 Section." does not name the Section.
- **Done:** Dashboard says "N Sections have students but no Mentor." (links to the Mentors page filtered to them); the Sections tile counts Sections with students; a single unfinalised Section is named.

## T-03
**"Approve and Complete Project" offered when it will be refused** · P1 · Final submission · Done (07 Oct 2026)

- **Where:** `/projects/<id>/?tab=final` (Mentor) · `apps/submissions/services.py` (`approve`), final tab template
- **Observed:** Batch 3's agreed issue moved it back to M6. The Final Submission tab still showed
  "Approve and Complete Project"; clicking gave "Approve M7 first; the final milestone follows the others."
  with no link to the Milestones tab.
- **Expected:** show what blocks approval before the click (e.g. "Approve M7 first" with a link to Milestones) and
  disable the button, or approve the remaining milestones as part of completing the project if that is the intent.
- **Done:** `submissions.approval_problems()`; the Final Submission tab lists them, links to Milestones and disables the button.

## T-04
**Opening an evaluation form creates a Draft** · P1 · Evaluations · Done (07 Oct 2026)

- **Where:** `/evaluations/…` · `apps/evaluations/views.py` (`evaluation_form` calls `services.get_or_start` on GET),
  `apps/evaluations/services.py:65`
- **Observed:** Reviewer opened Batch 3's form only to find the challenge link, entered nothing; the worklist then
  showed **Draft / Continue** instead of **Pending / Evaluate**, and progress counts treat it as started.
- **Expected:** create the evaluation on the first save or submit, not on viewing.
- **Done:** Viewing shows an unsaved evaluation (`find_or_new`); the first save or submit starts it.

## T-05
**Mentors page: no filter, 200 rows, jumps to top after each Add** · P2 · Mentors · Done (07 Oct 2026)

- **Where:** `/mentors/` · `apps/batches/views.py` (`mentor_assignment`), `templates/batches/mentor_assignment.html`
- **Observed:** one table of 200 rows (11,700 px). IV ECE Section I was 10,460 px down. After **Add**, the page
  reloads at the top, so adding a second Mentor means scrolling back down. The message "Dr. Priya R assigned." does
  not say to which Section.
- **Expected:** Year / Branch filters (and "Without a Mentor only"), keep the filter and scroll position after Add
  (redirect with the query string and `#row` anchor), and name the Section in the message.
- **Done:** Year / Branch / "Without a Mentor only" filters; after Add or Remove the page returns to the same row (kept in view even if now filtered out); messages name the Section.

## T-06
**Person dropdowns preselect the first name, show no ID, not grouped** · P2 · Mentors, Reviewers · Done (07 Oct 2026)

- **Where:** `/mentors/`, `/reviews/reviewers/` · `templates/batches/mentor_assignment.html`,
  `templates/reviews/reviewer_assignment.html`
- **Observed:** every row's dropdown starts on "Dr. S. Rao (CSE)" / "Dr. A. Kumar (CSE)", so a careless Add assigns
  that person. Options are in database order; people are told apart only by department, never by employee ID.
- **Expected:** blank "Choose…" option that is required; group by department (`<optgroup>`), with the Section's own
  department first; show `Name · EMP2006`.
- **Also found while writing tests:** posting the form with no person chosen crashes with a 500
  (`ValueError: Field 'id' expected a number but got ''` from `get_object_or_404`). Should say "Choose a Mentor."
- **Done:** Shared `includes/faculty_select.html`: "Choose…" first and required, grouped by department (the Section's first), "Name · EMP…". Blank choice says "Choose a Mentor." / "Choose a Reviewer." instead of a 500.

## T-07
**Milestones approved one click at a time; no bulk approval** · P2 · Milestones · Done (07 Oct 2026)

- **Where:** `/projects/<id>/?tab=milestones` · `apps/projects/services.py` (`approve_milestone`)
- **Observed:** M1→M7 is seven separate Approve clicks with a page reload each. Each Mentor needed 54
  Approve/Update clicks for 6 Batches, plus going back to My Batches for every project.
- **Expected:** "Approve up to M_n" in one action on the project, and a Section view where a Mentor approves a
  milestone for several Batches at once. Add previous / next Batch links on the project page.
- **Done:** "Approve up to here" (`approve_milestones_up_to`, one notice); Previous / Next Batch links on the project page.

## T-08
**No "Next Batch" after submitting an evaluation** · P2 · Evaluations · Done (07 Oct 2026)

- **Where:** `/evaluations/…` · `apps/evaluations/views.py` (`evaluation_form` redirects to itself)
- **Observed:** after **Submit Evaluation** the locked form reloads. To mark the next Batch the evaluator goes back
  to Evaluations and finds the row: 12 round trips per evaluator per review here.
- **Expected:** after submit, go to the next pending evaluation in the worklist (or show "Next: Batch 4 →").
- **Done:** After submit, the next open evaluation in the worklist opens ("Next: Review 1 · Batch 4"); when none is left, the worklist.

## T-09
**"Final submission to review" opens the wrong tab** · P2 · Dashboard · Done (07 Oct 2026)

- **Where:** Mentor dashboard Needs Attention · `apps/dashboard/services.py:314–316`
- **Observed:** "Batch 1: Final submission to review." opens `/projects/1/` (Overview). "Problem change to review"
  likewise lands on Overview.
- **Expected:** link to `?tab=final` and `?tab=problem` respectively.
- **Done:** Dashboard items open `?tab=problem` / `?tab=final`.

## T-10
**"Challenge Milestone / TRL" entry is labelled just "Open"** · P3 · Issues · Done (07 Oct 2026)

- **Where:** `/projects/<id>/` (assigned Reviewer), `/issues/` · `templates/projects/detail.html:11`,
  `apps/disputes/services.py` (`reviewer_action_note`)
- **Observed:** the project page does offer it — a note "You review this Batch. If its Milestone or TRL look wrong,
  you can challenge them." — but its button reads **Open**, so it was missed during the walkthrough; the evaluation
  form's "Challenge Milestone / TRL" link was used instead. The Issues page has no hint either.
  *(Corrected 07 Oct: first written as "no entry on the project page".)*
- **Expected:** the button reads "Challenge Milestone / TRL" (notes can carry their own link text), and the empty
  Issues page says that Reviewers raise issues from the project or evaluation page.
- **Done:** Button reads "Challenge Milestone / TRL"; the empty Issues page says where issues are raised.

## T-11
**Choosing a Leader does not tick the student; an error clears every tick** · P2 · Batches · Done (07 Oct 2026)

- **Where:** `/batches/section/<id>/` · `templates/batches/board.html:17`, `apps/batches/views.py` (`board`)
- **Observed:** picking a Leader without ticking that student gives "Choose a Batch Leader from the selected
  students." and the redirect clears all ticked students, so the Batch is selected again from scratch. There is no
  search box among the 60 students.
- **Expected:** choosing Leader ticks the student; keep the selection on error (re-render instead of redirect);
  message "The Leader must be one of the ticked students."; a filter box above the list.
- **Done:** "Choose a Batch Leader." / "The Leader must be one of the ticked students."; an error keeps ticks, Leader and number; filter box; choosing a Leader ticks the student.

## T-12
**Students propose a problem one field at a time** · P2 · Projects · Done (07 Oct 2026)

- **Where:** `/projects/<id>/?tab=problem` (student) · `apps/projects/forms.py` (`ProposalForm`)
- **Observed:** "Propose a change" takes one field (title, description, objectives or scope) per proposal; a whole
  problem needs four proposals and four Mentor approvals.
- **Expected:** while no problem is defined, students propose all four fields in one form, approved together.
- **Done:** With no problem yet, students propose all four fields at once (`propose_problem`, one notice); the Mentor gets "Approve all" / "Reject all" (`decide_all`).

## T-13
**No way to copy the document checklist from another review** · P2 · Reviews · Done (07 Oct 2026)

- **Where:** `/reviews/<id>/` "Documents students upload" · `apps/reviews/views.py` (`review_detail`)
- **Observed:** Review 2 and 3 checklists were retyped. (Reviewers can be copied from another review; documents
  cannot. "Copy of Review N" only exists when adding a review.)
- **Expected:** "Copy from Review N" on the documents card while the review is in configuration.
- **Done:** "Copy from Review N" on the documents card (`reviews.copy_documents`).

## T-14
**Separate rubrics list every criterion twice, half the cells blank** · P3 · Results · Done (07 Oct 2026)

- **Where:** `/projects/<id>/?tab=results` · `apps/results/services.py` (`batch_results`)
- **Observed:** Review 1 uses separate Mentor and Reviewer rubrics with the same criteria; the student's table has
  16 rows — 8 with only a Mentor mark, 8 with only a Reviewer mark.
- **Expected:** one row per section + criterion name with both columns filled when names match; otherwise a
  table per evaluator.
- **Done:** Results lines are matched by section code, kind and criterion name, so matching criteria share a row.

## T-15
**Review list says "Rubric: 2 to fix" for non-rubric problems** · P3 · Reviews · Done (07 Oct 2026)

- **Where:** `/reviews/` · `templates/reviews/list.html:23`
- **Observed:** "2 to fix" under **Rubric** for every review; the two problems were the missing deadline and
  document checklist.
- **Expected:** rename the column (e.g. "Set-up") or count only rubric problems there and show the others
  separately.
- **Done:** Column renamed "Set-up".

## T-16
**Completed review's session still under "Upcoming Review Sessions"** · P3 · Dashboard · Done (07 Oct 2026)

- **Where:** Head dashboard · `apps/dashboard/services.py:50` (`_upcoming_sessions`)
- **Observed:** after Review 1 was released and Completed, its 14 Oct session still appeared as upcoming.
- **Expected:** leave out sessions of completed reviews (largely disappears once T-01 is settled).
- **Done:** Upcoming sessions leave out completed reviews.

## T-17
**Stale and off-style messages** · P3 · Wording · Done (07 Oct 2026)

- `templates/evaluations/form.html:8` — a submitted, locked evaluation still says "Missing: … **You can still
  evaluate.**" Show it only while the evaluation is editable.
- Evaluation form **Files** card — an optional document that is missing ("Circuit diagram · missing") uses the
  warning orange like a required one. Use muted text for optional ones.
- `templates/disputes/detail.html:57,62`, `apps/disputes/views.py:82` — "Resolution deadline" / "Resolution
  deadline saved." Use **"Resolve by"** as the Issues list does (UI copy rule).
- Batch 3's project keeps showing "Milestone/TRL agreed in Review 2: M6 · TRL 4. Open" as a page alert after the
  project is completed; drop it, or show it in the project's history instead.
- **Done:** "You can still evaluate." only while editable; optional missing documents muted; "Resolve by" / "Resolve-by date saved."; no issue note on completed projects.

## T-18
**Session form labels are not linked to their inputs** · P3 · Accessibility · Done (07 Oct 2026)

- **Where:** `/reviews/sessions/` · `templates/reviews/_session_fields.html`
- **Observed:** `<label>` for Date, Start, Minutes and Venue has no `for`; clicking a label does nothing and screen
  readers announce unnamed fields.
- **Expected:** `for="{{ form.date.id_for_label }}"` etc. The form appears once per Section and per edited session,
  so give each form instance its own id prefix to avoid duplicate ids.
- **Done:** Labels have `for`; new-session and edit forms use their own id prefixes.

## T-19
**Clicking a row in the Projects list does nothing** · P3 · Projects · Done (07 Oct 2026)

- **Where:** `/projects/` (My Batches) · projects list template
- **Observed:** only the small "Batch N" link opens a project; the rest of the row is inert.
- **Expected:** make the whole row open the project (stretched link).
- **Done:** Whole row opens the project (`stretched-link`).


## T-20
**A Section that forms Batches after a review completed can never be reviewed** · P1 · Reviews · Done (07 Oct 2026)

- **Found in:** the re-walk with IV EEE Section II on 07 Oct.
- **Observed:** Reviews 1–3 were Completed once IV ECE Section I's results were released (it was the only Section
  with Batches). IV EEE Section II then formed its Batches, but Sessions showed no "Add Session" form, Reviewers and
  Publish were refused ("Review 1 is completed."), and the page did not say why.
- **Done:** `batches.formation_finalised` hook; `results.reopen_for_late_section` sets a completed review back to
  Published for a Section without released results (audited as `review.reopen_for_section`). Released Sections keep
  their results. Tests: `results/tests/test_late_section.py` (3). Dev data: the EEE Mentors reopened and re-confirmed
  their Batches through the page to apply it.

## T-21
**"Next Batch" disappears once a project is completed** · P3 · Projects · Done (07 Oct 2026)

- **Found in:** the re-walk — after "Approve and Complete Project" the Mentor had no link to the next Batch
  (T-07 showed the links only to users who could still approve milestones).
- **Done:** links shown to the Batch's own Mentor, the Head and Admin regardless of project state. Test:
  `projects/tests/test_tickets.py::test_t07_next_batch_link_stays_after_the_project_is_completed`.

---

### Closed during the walkthrough
- **500 for students right after a results release** (dev only) — PostgreSQL "too many clients": `runserver` keeps a
  connection per request thread for 60 s against the dev limit of 20. Fixed by `CONN_MAX_AGE = 0` in
  `config/settings/dev.py`. Production (gunicorn, fixed threads) unaffected.
