# Admin dashboard: work first

**23 December 2026 · Approved**

Drawing: `.superpowers/brainstorm/admin-dashboard/admin-dashboard.html` (open it in a browser; type "tej" in the search).

## Why

The request: "visual upgrade admin dashboard make it compact and valuable and productive". Asked what the page should help with first, the user chose two of three: clear what is stuck, and fix people's records.

Live, read-only, on 23 December:

- 69 of 95 Sections are not finalised. 31 of them wait for 8 Mentors who have never signed in. Reminders appear only inside APMS, so those Mentors never see one. All 8 have a phone number on record.
- 30 of Admin's 42 actions this month were on student records.
- All eight rows of Recent Activity were routine Mentor and student work, such as "Milestone: clock restore".

## Approaches

| Approach | Trade-off | Outcome |
| --- | --- | --- |
| **Clear what is stuck** | Shows problems first; fixing one person's record still takes several pages. | **Chosen, combined** |
| **Fix people's records** | Fast for the most frequent job; hides what is blocked. | **Chosen, combined** |
| College figures | Useful for reporting; gives Admin nothing to do. | Not chosen |

## The page

It fits one laptop screen (1366 × 768) while no search is open. Each figure appears once. Red means a Section is held up, amber means something waits without blocking a Section, green means done. Red tiles also have a cut corner, because red and green look alike to some colour-blind readers.

**Heading.** Active students, active faculty and the age of the last backup.

**Needs your attention.** One row per problem, only while it exists, red rows first. A count of records opens a list with the same number. The backup row counts days, and a row with nothing to count shows "!".

| Row | Colour | Its button |
| --- | --- | --- |
| No Head of Projects | Red | Choose one in All Users |
| Sections with incomplete set-up, such as no Mentor | Red | Batches, showing those Sections |
| Active faculty who have never signed in, and how many Sections wait for them | Red; amber if none waits | Faculty list with phone numbers |
| Students without a Batch | Red | Batches, showing those students |
| Batch change requests | Amber | Change requests |
| Requests to reopen Batches: the Section, and how many of its Mentors asked | Amber | The Section |
| Achievements to verify | Amber | Achievements |
| Feedback reports | Amber | Feedback |
| Branches without an HoD | Amber | Heads of Department, which lists them |
| No backup for 7 days | Amber | Makes a backup at once |

With nothing to do it says "Nothing needs your attention."

**People.** Search everyone with an account by name, roll number or employee ID. Results appear while typing, five at most, with a link to the rest in All Users. A result shows the person's Section and Batch, or how many Sections they mentor, their status when it is not Active, and when they last signed in. Its actions are Reset password, Edit, Change status and Correct record. After saving, Admin comes back to the dashboard. Before a search the box shows how many active students have signed in, for each Year with Sections this semester; a Year opens the list of those who have not. Add student, Add faculty and Import are in its header.

**Recent changes.** The last four changes to people's records, passwords, roles and Batch membership: what changed, whose record, who did it and when. Several in a row by one person share a line. Project work stays in the Audit log.

**Sections.** One tile per Section by Year and branch. Pointing at a tile says what it waits for; clicking opens the Section. "Remind N Mentors" appears only when a reminder would reach someone, and asks first. Otherwise the header says when they were last reminded, because nobody can be reminded twice about the same task within 24 hours.

On a phone the order is attention, People, changes, Sections. Between semesters the Sections box and the sign-in bars are left out.

## What leaves the page

- The three large tiles: two are now in the heading, and the sign-in figure is shown by Year.
- The Academic Year, which the top bar already shows.
- The Head's name. A red row appears if there is no Head.
- The count of default passwords, which nearly repeats the sign-in figures. All Users still filters by it.

## Changes outside the page

1. Updates uses the same list for Admin and no longer opens by itself, as already happens for Mentors and the Head.
2. Students and Faculty get a "Never signed in" filter, and Faculty shows phone numbers.
3. The Batches page gets faster. Building its list of Sections took 4.5 to 9.4 seconds on live, nearly all of it in one query. A rewritten query took 0.2 seconds and gave the same result for all 95 Sections. The dashboard needs it for the tiles.

## Not changing

Permissions, approval rules, the 24-hour reminder rule, the database, the Head's dashboard and the top-bar search. No migration and no new dependency.

## Left to the builder

File layout and names. The unused `section_grid` in `apps/dashboard/viz.py`, its template and its `.sgrid-*` styles are replaced, not kept beside the new tiles.

## Checks

- Tests for every row (present, absent, colour, link), for counts matching the lists they open, for who may use the search, for the return to the dashboard, and for the reminder button inside and outside the 24 hours.
- The new Batches query compared with the old one, in tests and read-only on live.
- The page at laptop, tablet and phone sizes, by keyboard, and in a colour-blind view.
- The demo first. Live only after a separate approval.
