# Coordinators for review schedules and evaluation follow-up

**18 December 2026 · Design agreed in interview, awaiting approval**

Some Mentors, on the login they already have, prepare review timetables for the programme years the Head of Projects assigns them, and chase marks that are late in those years. The Head keeps both jobs for every year. The Head is the only person who publishes a Section, changes the evaluation deadline, or reopens a submitted evaluation.

## Why

The Head of Projects currently builds every sitting, names every Reviewer, and chases every late mark sheet. The college wants extra hands per programme year, without giving those Mentors the rest of the Head's job and without letting them release a schedule or change a deadline.

## Goals

- The Head assigns any active Mentor to one or more of I Year, II Year, III Year, and IV Year. Several Mentors may share a year. The assignment stands until the Head removes it, including into the next semester.
- On an unpublished Section of an assigned year, a coordinator can add, change, and cancel sittings, and can name Reviewers, including for a Batch they mentor.
- The Head can still do all of that, for every year, and can still change a Section after publishing it.
- After the deadline, a coordinator can see who in their years has not entered marks, Mentor and Reviewer, and send one reminder to those people.
- A coordinator sees this work in the Mentor menu. There is no new role and no role switch.

## Non-goals

- Publishing a Section, copying Reviewers from another review, creating venues, editing rubrics, allocating Mentors, milestones, results, or rankings.
- Changing the evaluation deadline, reopening a submitted evaluation, or reading another faculty member's marks.
- Reminding anyone about milestone approvals. The Head's dashboard Remind still does that. The coordinator's button is marks only.
- A new evaluations dashboard. The monitor is the review's existing Evaluations page.
- A coordinator for a branch, a Section, or one review only. The unit is the programme year (`YearDefinition`).
- A limit of one coordinator per year.
- A new "please publish" message. The Head's existing scheduling board already shows a Section as ready when its sittings and Reviewers are filled.
- Changing clash rules, the rule that a Batch's own Mentor is never its Reviewer, or the rule that the first Section published freezes that review's marks and rubric for every year.
- An unpublish action. None exists today.
- A coordinator dashboard, and updates to the Mentor playbook.

## Anti-goals

- A coordinator changes a Section the Head has already published.
- A coordinator publishes, and that publication freezes marks and rubric for years they were not assigned.
- A coordinator edits a year they are not assigned, or a Batch outside their years through "same Reviewer for this Mentor" or "copy from another review."
- A reminder goes to someone outside the coordinator's years, or to someone whose marks are already in, or a second time the same day.
- A new login, or the Head of Projects login also becoming a Mentor.

## Approaches

| Approach | Trade-off | Outcome |
| --- | --- | --- |
| **1. A year duty on the Mentor login** | Uses Sessions, Reviewers, and the review's Evaluations page, with a year limit. No switcher. | **Chosen** |
| 2. A Coordinator role in the role switcher | Same rules, but Rao switches roles to leave a Batch and open the timetable. | Rejected. The work sits on the Mentor login. |
| 3. Editors named on each review | Matches a single semester's draft, and fights a duty that lasts until the Head removes it. | Ruled out |
| 4. The Head's dashboard Remind, limited to his years | That button also chases milestone approvals and reaches Mentors only. | Ruled out. Late marks are reminded from the Evaluations list, and Reviewers are included. |

## What was agreed

Rao is a Mentor. The Head adds him to IV Year. Meena and Kumar can be on IV Year too. Rao can also be on III Year. He stays until the Head takes him off.

Rao opens Review 1 as himself, on the Mentor menu. He sees every IV Year Section of that semester, every branch, including Sections he does not mentor. III Year is absent unless he is assigned III Year.

```
Mentor menu → Sessions          Review 1
IV Year · CSE · Section A       not published
  Date, time, venue, Batches    editable
  Cancel                        editable
Mentor menu → Reviewers
  Batch 12 (Rao's own Batch)    Rao picks Meena
  Rao's name                    not in the list
Publish                         not on Rao's screen
```

The Head publishes CSE Section A. That Section's sittings and Reviewers lock for Rao, Meena, and Kumar. The Head can still change them, and those changes still notify people as they do today. Another IV Year Section that the Head has not published stays editable for all three. If Meena saves over Rao's sitting, her save is the one kept. The audit log already records who saved.

Rao picks a venue that already exists. The Head adds venues.

A Batch's own Mentor is still never offered as its Reviewer. Rao may name Meena for Batch 12.

## Pending evaluations

The Head publishes the Section. The deadline passes. Rao opens Review 1, then Evaluations. This is the page the Head already uses (`evaluations:progress`), not the Evaluations item that lists Rao's own forms.

```
Review 1 · Evaluations
IV Year · CSE · All Sections          Pending 40
[Remind overdue]

Batch 12
  Mentor    Rao      Submitted
  Reviewer  Meena    Not started
Batch 13
  Mentor    Kumar    Not started
  Reviewer  Shah     Submitted
```

He presses Remind overdue. APMS names Meena and Kumar. He presses Send. Each gets a message that their Review 1 marks are late, that Rao sent it, and the message opens their mark form. Rao and Shah are left out because their marks are in. Someone reminded since yesterday morning is named in the preview and skipped.

The year filter lists only years he coordinates. All Years means all of those. Branch and Section narrow the button the same way they narrow the list. III Year is absent unless he is assigned it.

Change deadline and Reopen are absent. A Mentor who coordinates nothing still cannot open this page.

## Rules

1. **Who.** An active faculty member who holds Mentor. They need not already mentor a Section in that year. Head and Admin make and remove the assignment. A Mentor cannot assign themselves.
2. **What they edit.** For a Section whose programme year is one of theirs, and which this review has not published: create or change a sitting (date, time, venue, which Batches of that Section), cancel a sitting, and set each Batch's Reviewer.
3. **When it locks.** Publication is per Section, as today. After `SectionPublication` exists for that Section, coordinator writes are refused. The refusal tells them the Head of Projects can still change it. Other unpublished Sections of their year stay editable, even when the review has left Setting up because some other Section was published first.
4. **Head and Admin.** Unchanged. They schedule, assign Reviewers, manage venues, and publish every Section, including after publication. The first publication still freezes the review's scoring and rubric for every Section.
5. **Shared year.** Any coordinator of that year may save. The later save wins. No claim or warning beyond the audit record that already exists.
6. **Own Batch.** The coordinator may choose a colleague as Reviewer of a Batch they mentor. Choosing themselves still fails with the existing message.
7. **Whole-review writes.** "Same Reviewer for all of this Mentor's Batches" (`assign_by_mentor`) covers only Batches in the actor's years that are not yet published. Batches outside that set are left as they are. Copying Reviewers from another review stays a Head and Admin action. A coordinator does not see that control, and a direct post is refused.
8. **Seeing Sections.** A coordinator's Section list on Sessions, Reviewers, and the review's Sections tab is the Sections they already work in, plus every Section of their assigned years in that review's semester. A Mentor with no coordinator assignment sees exactly the Sections they see today.
9. **Menu.** Sessions and Reviewers appear under My work on the Mentor menu only while the signed-in user has at least one active year assignment. They use the existing `reviews:sessions` and `reviews:reviewer_assignment` pages. Reviews stays as it is.
10. **Appointment screen.** Head menu, Set up, next to Mentors. One group per programme year. Add and remove. Removing deactivates the row. Adding the same person again reactivates it. The duty has no semester. It applies to whichever semester is open.
11. **Venues, publish, rubric.** `venue.manage`, `review.publish`, and `review.configure` stay with Head and Admin. `can(user, "review.schedule", review)` and `can(user, "review.assign_reviewers", review)` stay false for a coordinator, so the Head-only buttons on those pages stay off. Per-Section edit is a separate check, used by the service functions and by the buttons on one Section.
12. **Existing gates.** Archived years, a semester that is no longer editable, and a completed review still block everyone, including coordinators.
13. **Clashes.** Unchanged. A sitting that overlaps the same Mentor, Reviewer, or venue is refused.
14. **Notices.** A coordinator cannot edit a published Section, so coordinator saves do not send the reschedule notice. The Head's edits after publication still do.
15. **Who is overdue.** For a Batch in the year, branch, and Section on screen: the Section is published, the sitting has started, and the effective deadline has passed. The effective deadline is the review's evaluation deadline, or the reopen date when the Head has reopened that sheet. Not started and in progress both count. Submitted does not. Mentor and Reviewer are separate. A missing Reviewer has nobody to remind. The Pending / Submitted / Not scheduled chip does not change this set.
16. **The reminder.** One button, then a preview, then Send. The preview names every person the button would reach. The note's first line names the coordinator. The rest uses the Head's words (`Reminder: {review} evaluation is past its deadline`) and opens that person's form. It does not mention milestones.
17. **Once a day.** The send uses `reminders.evaluation_key(review, batch, kind)` and the existing 24-hour history. A Mentor reminder shares the Head's manual reminder for that Batch. A Reviewer reminder has its own key. The automatic note the day before is unchanged and stays on its own once-only send.
18. **Marks stay private.** The page shows the name and whether the marks are in. It does not give a new way to open someone else's sheet. `evaluation.view` is unchanged. Deadline and reopen stay on `review.extend_evaluation` and `evaluation.reopen`. The progress page must open for a coordinator without granting those two.

## How the checks sit

`save_session`, `cancel_session`, and `assign_reviewer` are the gates. Every screen that writes a sitting or a Reviewer already calls them, including the Section panel on the review page.

A write is allowed when the actor passes the existing Head or Admin permission, or when all of these are true:

- the actor's faculty record is an active coordinator of the Section's `YearDefinition`
- the review is not published for that Section
- the semester is still editable and the review is not completed

The year check and the published check belong on the Section, not on the review. One flag for the whole review would let a IV Year coordinator edit III Year, or edit a Section the Head has published.

## Data

One assignment row: faculty, programme year, who assigned them, when, and active. Unique on faculty plus year. Deactivate rather than delete, matching Mentor assignment. The builder chooses the model name and the app. Prefer `apps.batches`, beside `MentorAssignment`, because this is Head staffing and the screen sits with Mentors.

Record assign and remove in the audit log.

## What the builder decides

- Model and permission helper names, and the wording of the refusal, in the voice of the existing `ActionNotAllowed` messages.
- How the Mentor menu hides Sessions and Reviewers. The items are absent, not merely disabled, until the user has an active assignment.
- Empty copy when a coordinator's year has no Sections in the open semester.
- Showing the employee id when two Mentors on the appointment screen share a name. The Reviewer dropdown already does this.
- The preview layout. Reuse the Head's remind preview: who will get a message, who was reminded in the last 24 hours, then Send.

## Tests

- A IV Year coordinator saves a sitting and a Reviewer on an unpublished IV Year Section they do not mentor.
- The same person is refused on a III Year Section, and refused on that IV Year Section after the Head publishes it. The Head can still change the published Section.
- They are refused for publish, venue create, and copy-reviewers.
- They can name a colleague for a Batch they mentor, and cannot name themselves.
- A second coordinator of IV Year can save over the first. The audit actor is the second.
- `assign_by_mentor` does not change a Batch outside the coordinator's years or on a published Section.
- A Mentor with no assignment is refused, and their Section list is unchanged.
- Removing the assignment makes the next save fail. Adding them to the year again makes it succeed.
- The assignment still applies in a later semester without a new row.
- Sessions and Reviewers are in the Mentor menu only while the assignment is active.
- A IV Year coordinator opens Review 1's Evaluations page and sees IV Year Batches only. A III Year Batch he mentors is absent there. His own Evaluations worklist still lists that Batch.
- Remind overdue reaches a Reviewer and a Mentor in the filtered Sections whose sitting has started and whose deadline has passed, and skips anyone whose marks are in.
- The preview shows a person reminded earlier that day, and Send does not message them again. A reminder the Head already sent the Mentor counts toward those 24 hours.
- The same button does not message a Batch outside the year, branch, and Section filters, and does not message anyone before the deadline.
- The coordinator's page has no deadline control and no Reopen. Posting either is refused. The Head's page still has both.
- The reminder records that the coordinator sent it. Opening the link does not show them another faculty member's marks.
