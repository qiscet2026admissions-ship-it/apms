# Outside events

**19 December 2026 · Approved**

A student records an event outside the college before it happens. The Batch's Mentor approves, then the Head of Department for each credited student's branch. After that, the event and the names stay locked. The student later stores one result for the whole row. A finished competition still uses Add achievement, and the Mentor still verifies that proof.

## Why

The college needs a list of who is going to an event outside the college, and a place to store the result afterwards. Achievements can record a competition only after the date, and only with proof, and only the Mentor verifies it. That is the right path for a result the student already holds. It cannot hold a future event, and it does not ask the Head of Department.

## Goals

- A student files an outside event for themselves, or for members of one Batch they belong to.
- The Mentor of that Batch approves or sends it back. The Head of Department for each credited branch then approves or sends it back.
- After both yeses, the title, organiser, level, date, and names stay as approved, including when the trip does not happen.
- The student who filed it stores one result and a proof file or a link on or after the event date, and may correct those two later.
- A Winner or Runner-up on that row counts in the achievement win total. The row stays marked as an outside event and is not labeled Verified.

## Non-goals

- Changing Add achievement, papers, patents, or the Mentor's verification of a finished competition.
- A team drawn from two Batches on one row. That is two filings and two results.
- Naming students outside the Batch, or outside the college.
- Proof, a result, or a description on the first submit.
- A second approval of the result.
- Withdrawal after the Head of Department has approved.
- Project-hour attendance, review absence, or permission to leave the campus.
- A new role, a new sidebar item for students or Mentors, or a new visual style.
- The Head of Projects approving these rows. They can read them with the other achievements.

## Anti-goals

- A past event skips the Mentor's proof check by being filed as an outside event.
- An outside event sits in the Mentor's To verify queue and is verified with the proof button.
- A win is labeled Verified when nobody checked the certificate.
- One Head of Department's yes speaks for a student in another branch.
- The student edits the title or the names after approval.
- The Head of Department receives the full Achievements list, reports, or verify actions.

## Approaches

| Approach | Trade-off | Outcome |
| --- | --- | --- |
| **1. A marked competition row, entered from its own button** | Reuses the achievement table, detail page, Batch switch, and win total. Add achievement stays a separate submit with today's rules. | **Chosen** |
| 2. Every competition becomes Attending first | One path, and a finished result waits on the Head of Department before it can be typed. | Rejected |
| 3. A new list beside Achievements | The win total and the Batch tab would need a second reader, and the same event could be typed twice. | Rejected |

## What was agreed

The student writes both moments. The first submit has no result and no proof. The date is the day the event starts, and it is today or later. Personal scope credits only the student who files it. On a Batch, they tick members of that Batch. The filer is always credited, including when they untick themselves, which is how Add achievement already saves a Batch row. At least the filer is on the row. The Batch's Mentor is the first approver. Each distinct branch among the ticked students has its own Head of Department as a later approver. One person who holds two of those branches covers both with one yes. A no from the Mentor stops the row, and no Head of Department sees it. A no from any Head of Department returns the whole row to the student, and the next submit starts at the Mentor again. When the Batch has no active Mentor, the Admin takes the Mentor step. A branch with no Head of Department is left Waiting. Appointing one later lets that person approve. The Admin does not take the Head of Department step.

The result is one of Winner, Runner-up, Finalist, Participant, or Other, shared by everyone on the row. Saving it requires a proof file or a link, and the event date must be that day or earlier. Only the student who filed the row may save or correct the result and the proof. The win total follows the latest of those saves. Winner and Runner-up count. The other results stay on the row and do not count as wins.

## Record

An outside event is an `Achievement` with `kind=COMPETITION` and a new boolean `outside=True`. Add achievement always saves `outside=False` and cannot set the new statuses.

New statuses, shown with the existing status badge:

| Status | Label |
| --- | --- |
| `AWAITING_MENTOR` | Awaiting Mentor |
| `AWAITING_HOD` | Awaiting Head of Department |
| `RETURNED` | Returned |
| `ATTENDING` | Attending |

A stored result does not add a status. The result badge is the one competitions already use. `SUBMITTED`, `VERIFIED`, and `REJECTED` stay on ordinary achievements only.

`OutsideDecision` records each branch that still owes a yes: the achievement, the branch, and empty decided-by and decided-at fields. Creating these rows is part of the Mentor's yes. The Admin's yes does the same when there is no Mentor. A Head of Department's yes fills their branch's row. When every row is filled, the status becomes `ATTENDING`. A send-back deletes the decision rows, stores the reason on the achievement, and sets `RETURNED`.

The first Mentor is `verifier_for` as it works today: the Batch's Mentor for a project row, the filer's current Mentor for a personal row. An inactive assignment leaves the Mentor step to the Admin, which is the orphan rule achievements already use. The Head of Projects has no queue.

## Screens

The pages use the achievement cards, the achievement table, the definition list, and the decision card already on the achievement detail page. No stepper, no timeline, no new illustration, and no new badge colour.

### Filing

Achievements gains a second button, `Outside event`, beside `Add achievement`. Add achievement stays the primary button. The Batch achievements tab gets the same pair, and the outside button posts to the same form with that project selected.

```
Achievements
  [Add achievement]  [Outside event]

Outside event
  Personal | Batch 3          the switch Add achievement already uses
  Students                    Batch only, the same member ticks, at least one
  Title
  Date                        hint: The day the event starts.
  Organiser
  Level                       College, State, National, International
  [Submit]
```

There is no Kind, description, result, or proof on this form. College remains a level, because another college's fest is still college level. The button is what marks the row as outside.

A date before today is refused: "The date cannot be in the past." The duplicate-title check achievements already use applies across both kinds of row for the same student.

Filing, editing a returned row, withdrawing, approving, sending back, and saving or correcting the result are all refused once the semester is closed, with the message project records already use: "This project's records are closed and read-only." A Batch row uses its project's semester. A personal row uses the active semester. An archived academic year refuses them too. Until the semester closes, those actions stay open, including a result saved on the event date.

### Detail

One fact card. Badges on the first line are `Competition`, `Outside event`, and the status. When a result is stored, the result badge is there too and the status badge stays `Attending`.

The facts are the credited students, the Batch when there is one, the date, the organiser, and the level. Proof and result lines appear only once a result is stored. Submitted-by and the decision lines stay as they are on an achievement. A returned row shows the reason in the existing red alert, with the label Reason.

Under the facts, when the status is `AWAITING_HOD` or `ATTENDING`, a Branches line lists each branch and either Approved or Waiting. It is one line, not a second card.

The header has Edit and Withdraw only while the row is `RETURNED`. Withdraw is also in the header while the row is `AWAITING_MENTOR` or `AWAITING_HOD`. The confirm is "Remove this outside event for everyone on it?" Edit opens the filing form. Submitting it clears the reason and sets `AWAITING_MENTOR`. There is no Edit and no Withdraw once the status is `ATTENDING`.

While a Mentor, the Admin, or a Head of Department has the row, the filer cannot change it.

### Approving

The decision card is the one on the achievement detail page, at the same width. It is on the page only for the person whose turn it is.

```
Decision
  [Approve]

  Reason for sending back
  [ reason ] [Send back]
  The students see this reason.
```

Approve with the Mentor or the Admin still waiting moves the row to `AWAITING_HOD` and writes one `OutsideDecision` per credited branch. Approve with a Head of Department fills only that person's branches. Send back requires a reason. The credited students are notified when the row becomes `ATTENDING` or `RETURNED`. They are not notified for a yes that still leaves another branch waiting. The Mentor is notified on submit. Each Head of Department is notified when the row first reaches them.

### Result

The result card is shown only when the status is `ATTENDING` and the event date is today or earlier. A row that is awaiting a decision, or returned, has no result and no proof.

Before the event date, an approved row has one secondary line and no result form: "The result can be saved on or after 12 Jan 2027."

On or after that date, the filer sees a card of the same width as the decision card.

```
Result
  Result          Winner, Runner-up, Finalist, Participant, Other
  File
  Link
  [Save result]
```

The file or the link is required, using the message Add achievement already uses. Saving before the event date is refused: "The result can be saved on or after 12 Jan 2027." A later save by the same filer may change the result and replace the proof. Nobody is notified. The event fields stay locked.

### Lists

Students see their outside events in the achievement table they already have. The status column carries the badge. A credited student who did not file the row can open it and cannot act on it.

A Mentor's Achievements page keeps To verify and Verified exactly as they are. Two cards are added:

- **To approve.** Rows in `AWAITING_MENTOR` for which this Mentor is the current approver. The card is always there. Empty text: "Nothing to approve."
- **Outside events.** Rows at `AWAITING_HOD`, `RETURNED`, or `ATTENDING` for Batches they mentor, or personal rows they were assigned to approve. Empty text: "No outside events."

Neither card is mixed into To verify or Verified.

The Admin sees To approve only when it has rows, matching To verify. The Admin does not get a separate Outside events card. Head of Projects and Admin keep All achievements, and the status filter includes the four new statuses. The default of that list stays all statuses.

The Head of Department has one new menu item, Outside events, placed after Dashboard. They do not gain Achievements. The page is two cards and no filter bar:

- **To approve.** Rows in `AWAITING_HOD` with an open decision for a branch they hold. Always shown. Empty text: "Nothing to approve."
- **Your branches.** `ATTENDING` rows that credit a student in a branch they hold, with or without a result. Empty text: "No outside events."

Both use the achievement table. Opening a row uses the same detail page. A Head of Department who holds none of the waiting branches sees no decision card.

The Batch tab keeps Your submissions and Verified. Outside events are excluded from Verified. A third block, Outside events, lists this project's outside rows that the viewer did not file, at any of the four statuses. The filer's own row stays under Your submissions, with its status badge. Empty text: "No outside events."

The win total counts an `ATTENDING` outside row whose result is Winner or Runner-up, in the active academic year, together with verified competition wins. The verified showcase does not include outside rows. Achievement exports that default to Verified stay on Verified. Choosing a new status in the report filter includes those rows, and the status cell shows the label above. The student portfolio includes that student's outside rows and their status.

## Calls

- A missing Head of Department is not a special path. The branch stays Waiting, and the person appointed later approves it.
- After the semester closes, the row is read-only. That includes the Mentor, the Admin, and the Head of Department, not only the student typing a result.
- `outside` lives on `Achievement` rather than in a second table, so the Batch tab, the duplicate check, and the win total read one row.
- The result card is hidden until the event date. A disabled form would show actions that cannot succeed.
- Partial Head of Department yeses do not notify the students. The Branches line is the progress.
- The Mentor page grows two cards and does not retitle Verified.
- The Head of Department page has no filters in this version. The table already shows the branch.
- Send back and Approve are the decision words. Verify and Reject stay on finished achievements.

## Tests

- A student files a personal outside event dated today. The result card is absent until the Mentor and the Head of Department have both approved. It then follows the date rule.
- A date before today is refused on the outside form and accepted on Add achievement.
- A Batch filing with two branches waits for both Heads of Department. One person who holds both branches completes it in one yes. One no returns the row and clears the other yes.
- After `ATTENDING`, the title and the member list cannot be posted, Withdraw is refused, and the filer can replace the result and the proof.
- A Winner on that row increments the win total and does not appear in the verified showcase or the Mentor's Verified card.
- Add achievement still requires proof, still refuses a future date, and still ends at the Mentor only.
- A Head of Department does not receive an achievements report link or a verify button.
- After the semester is closed, filing, approving, sending back, withdrawing, and saving the result are refused. Before that, a result on the event date is accepted.
- A waiting branch stays waiting with no Admin step. A Head of Department appointed afterwards sees that row in To approve.
