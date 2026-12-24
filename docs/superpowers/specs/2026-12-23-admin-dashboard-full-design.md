# Admin dashboard: the full page

**23 December 2026 · Content and order given by the user. Built and released live the same day (22:45). Replaces [the first version](2026-12-23-admin-dashboard-design.md).**

## Why

The first version was judged "very minimum". It answered only "what first" and was held to one laptop screen, a rule nobody had asked for. The user's rules for this one, in their words:

1. "u can place n no of things in dashboard with vertical scroll"
2. "if any work is stuck because of dependency on admin or head that is top priority"
3. "2nd priority finding issues which blocks continuity, no user reported them"
4. "most frequent used things go top"

Compact means each thing takes little space. It does not mean few things.

## What live showed (read-only, 23 December)

| Finding | Figures |
| --- | --- |
| Work that waits for Admin or the Head | Review 1 marks are due on 11 January and none of the 95 Sections has a session or a Reviewer; 7 students without a Batch; 1 request to reopen Batches; 15 branches without an HoD; 3 Years without a coordinator |
| Batches that cannot send a project title | 791 of the 887 without one: only the Leader can send it and that Leader has never signed in |
| Mentors who have never signed in | 8, holding 185 Batches |
| Batches waiting for their Mentor's check of Milestone 1 | 909, with 36 Mentors |
| Title proposals waiting for a Mentor | 21, the oldest for 7 days |
| Refused sign-ins | 641 on 22 December against 266 accepted. APMS keeps no record of them |
| Pages that failed for someone | 71 since 27 November. APMS keeps no record of them |
| A student in no Batch of a Section that is already finalised | 1. No page lists them |

How often Admin opens each page (sign-ins out of 63): All Users 38, Students 28, Audit log 21, Faculty 20, HoDs 20, Student photos 16, Import 14, Section page 12, Batches 11, Projects 9, Achievements 7, milestone set-up 6, Reviews 4, Mentors 3.

## Approaches

| Approach | Trade-off | Outcome |
| --- | --- | --- |
| **One long page: stuck work first, then blocks by use** | More to build; scrolls | **Chosen by the user** |
| The first version, a few boxes on one screen | Quick to read; hides most of what is stuck | Rejected as too thin |
| A copy of the Head's overview | Already exists; shows progress, not what blocks it | Not chosen |

## The page

The heading counts active students, active faculty, Sections, Batches, project titles and people signed in within 7 days, and dates the last backup.

### 1. Waiting for Admin or the Head

One row per problem, only while it exists. Red stops someone's work, amber waits without stopping it. A row says how many, what, since when if that is known, and has the button that clears it. Admin can do everything the Head can, so Admin can clear each of these alone.

| Row | Colour | Opens |
| --- | --- | --- |
| No Head of Projects | Red | All Users |
| No active semester | Red | Academic years |
| Parts of the semester set-up missing | Red | That part of Semester Setup |
| Sections with incomplete set-up | Red | Batches |
| Students without a Batch | Red | Batches |
| Sections to prepare for a review, and what they lack: documents, sessions, Reviewers, final Batches or only the published schedule. The next review, and any review whose marks are due within 30 days | Red within 30 days, else amber | The review's Sections |
| Batches without all their marks after the deadline, when nobody can enter them any more | Red | That review's evaluation progress |
| Results ready to release | Amber | Results |
| Milestone or TRL issues, when one has no date or is past it | Red | The issue |
| A student's record a Mentor asked Admin to check | Red | The page that puts it right |
| Batch change requests | Amber | Requests |
| Requests to reopen Batches | Amber | The Section |
| Achievements to verify; outside events whose Mentor has left | Amber | Achievements |
| Branches without an HoD | Red if an outside event waits for one, else amber | HoDs |
| Years without a coordinator | Amber | Coordinators |
| New feedback; no backup for 7 days | Amber | Feedback; makes a backup |

### 2. Stuck, and nobody reported it

APMS finds these itself.

| Row | Colour | Opens |
| --- | --- | --- |
| People who could not sign in: refused in the last 7 days and not in since | Red | All Users, showing them |
| Faculty who have never signed in, and how many Batches they hold | Red; amber if they hold none | Faculty with phone numbers |
| Batches that cannot send a project title: the Leader has never signed in, is no longer active or is missing. In how many another member has signed in | Red | Batches, with the Leader's phone number, Reset password and Change Leader |
| Batches waiting for their Mentor's decision, and the longest wait | Amber; red from 7 days | Batches; Remind |
| Project titles waiting for a Mentor | Amber; red from 7 days | Batches |
| Batches that sent nothing by the milestone's deadline | Amber | Batches |
| Sections whose Mentors have not finalised their Batches | Amber | Batches; Remind |
| Students in no Batch of a finalised Section | Red | Students, showing them |
| Pages that failed for someone in the last 3 days | Red | Audit log |
| Automatic jobs stopped | Red after 2 hours; amber if they have never run | — |
| Less than 5 GB of disk space | Red | — |

### 3. Then by how often it is used

| Block | Shows |
| --- | --- |
| People | Search and fix one record; how many students of each Year and how many faculty have signed in |
| Recent changes | The last 8 changes to people's records |
| HoDs and coordinators | The Head, each HoD with branches, phone and last sign-in, each Year's coordinators, and an Appoint or Assign link where nobody holds the post |
| Missing from records | Students and faculty without a phone number, email, photo or Section |
| Sections | Each Section as a tile; per Year and branch the project titles, where its Batches stand on their milestone, and how many students have signed in. A tile says what its Section waits for, its titles, its milestone and its next review |
| Mentors | Sections, Batches, what waits for them and for how long, last sign-in, phone, Remind, Replace. The 8 most urgent first, the rest one click away |
| Projects and achievements | How many of each type |
| Milestones | Approved, waiting and late in each Year |
| Reviews | Sections scheduled, sessions this week, marks entered, results released |
| Coming up | The next six dates: milestones, reviews, marks, final submission. A milestone stands at the semester's date and says how many Batches have another one; a review's sessions are one row |
| Project hours | Meetings, Batches met and attendance in the last 7 days, and the last 6 weeks |

A block without data is left out and its neighbour takes the space.

## Rules

- A number opens a list with the same number.
- The same count is not shown twice.
- A Mentor gets one notice for everything that waits for them, and nobody is reminded about the same task twice within 24 hours, whoever sends it. A notice shows inside APMS only, so Mentors who have never signed in are neither reminded nor counted; their rows give the phone number.
- On a phone the order is the same, one block under the other.

## Changes outside the page

1. Admin can open the Batches lists that the Head's overview opens, and remind Mentors. This changes the plan of 20 December, which kept both with the Head. The lists get Year and branch filters, which apply at once, and pages of 50.
2. APMS records two things in the Audit log: a refused sign-in of an existing account, at most once a day until that person gets in, and a page that failed, at most once an hour for the same page and error. The typed password is never stored, and an ID that matches no account is not recorded.
3. All Users gets the filter "Could not sign in". Students and Faculty get "Missing" filters, among them "No Batch, Section finalised". The Mentors page can be narrowed to one Mentor. A page opened from one of these lists to correct a record returns to the list.
4. The automatic jobs leave a small file with the time of their last run beside the backups.
5. Working out where every Batch stands gets faster, with the same results. It took about 1 second on live and now takes about 0.2.

## Not changing

The database tables, approval rules, who may decide what, the Head's dashboard, the sign-in rules. No new dependency.

## Found on the way, for the user to decide

Sign-in refuses a Login ID typed in small letters. 7,115 of the 7,154 active IDs contain capitals, and phone keyboards start in small letters on that box. No two IDs differ only by capitals, so accepting both would be safe. It changes how sign-in works, so it is not part of this build.

## Left to the builder

File layout and names; the exact wording; where a block sits within "by use" when two are close.

## Measured on live (read-only, 23 December)

The page takes about 0.75 seconds and 97 queries, whatever the number of Batches or Mentors. The first version took 0.24 seconds. 55 numbers were compared with the lists they open: all equal.

## Checks

- Tests for every row (present, absent, colour) and for its number matching the list it opens; for who may open the lists and send reminders; for what is and is not recorded.
- The faster milestone query against the old one, in tests and read-only on live.
- The page at 320, 390, 768, 1024, 1366, 1600 and 1920 px, by keyboard, in forced colours and in a colour-blind view.
- The filters of the lists that the page opens, at ten widths from 360 to 1920 px.
- The demo first. Live only after a separate approval.
