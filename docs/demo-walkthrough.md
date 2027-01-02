# APMS demo walkthrough

A 34-minute tour of APMS for stakeholders, role by role, on the demo data from `create_demo_data`.
The data shows one Section halfway through the semester, so every role has something waiting.

## Before the demo

Double-click a script in `C:\apm`. Rebuild on the morning of the demo: all dates count from the day the
data is built ("overdue by 2 days" stays true).

| Script | What it does |
|---|---|
| `demo-rebuild.bat` | Rebuilds the demo data dated from today, starts the demo server and opens http://127.0.0.1:8081/ |
| `demo-start.bat` | Starts the demo server on the data already built and opens it |
| `demo-stop.bat` | Stops the demo server |

- The scripts use their own database (`backend\var\demo.sqlite3`) and files (`backend\var\demo-files`),
  with Feedback turned on. A rebuild empties only the demo database.
- By hand, from `backend`: `create_demo_data --reset` rebuilds whichever database the settings point at and
  **deletes everything in it**. It refuses to run unless `DJANGO_DEBUG` is on.
- `demo-rebuild.bat full` (or `--full`) adds every Year, Branch and Section (about 12,000 students and 40 faculty) so the Head's
  reports look like a whole college. It takes much longer; the walkthrough does not need it.
- By hand, Feedback needs `APMS_FEEDBACK_ENABLED=true` (off by default) both when building and when serving.
- Every password is `Demo@2026`. Open one private browser window per login, so you can switch without
  signing out.

## The story in one paragraph

IV CSE Section II has four Batches, one of each kind of project. The semester began ten weeks ago and a
milestone falls due every two weeks. Review 1 was three weeks ago and its results are out. Review 2 was
two days ago and only half of it is marked. Each Batch is at a different point:

| Batch | Project | Kind | Mentor | Where it stands |
|---|---|---|---|---|
| 1 | Resume Screening Assistant | Industry-sponsored (Northgate Talent Services) | Dr. A. Kumar (EMP1088) | Ahead: M1–M5 approved, M6 sent 13 days early |
| 2 | Face-Recognition Attendance Kiosk | Product / Prototype | Dr. S. Rao (EMP1021F) | M5 sent on time, waiting five days for the Mentor |
| 3 | Hostel Complaint Management App | Application | Dr. A. Kumar (EMP1088) | M5 returned for changes; M2 was returned once too |
| 4 | Fake News Detection: Comparing NLP Models | Research | Dr. S. Rao (EMP1021F) | M4 was late, M5 is two days overdue, the Reviewer has challenged its milestone and TRL |

Batches 1 and 2 have complete profiles (abstract, technologies, keywords, links); Batches 3 and 4 have
only the essentials, as real mid-semester data would. Five more Sections (IV CSE I and III, IV ECE I–III)
have Review 1 released and most Batches through M5. CSE Sections I–IV in II and III Year, and IV CSE IV,
have two Batches each, through M4 or M5, for the Head of Department.

---

## 1. Head of Projects: the whole picture (6 min)

Sign in as **EMP1021**.

1. **Dashboard.** Start here: it answers "who is behind, and on what?" without opening a report.
   - The tiles: overdue student submissions, Batches awaiting their Mentor, one Blocked Batch.
   - *Needs your attention:* set a resolution deadline for the open challenge, and finish setting up Review 3.
   - *Progress* table for IV CSE Section II: each Batch's M1–M8 and TRL in one row, and "Marks received for
     1 of 4 batches" for Review 2. Switch to *Mentors* to see the same by Mentor.
   - *Talking point:* the Head no longer chases Mentors by phone; the dashboard lists who to nudge.
2. **Results** (Reviews group). Review 1 is released for six Sections. On Review 2, IV CSE Section II is
   *Blocked*: marks are still coming in and the challenge on Batch 4 is unresolved.
   - *Talking point:* results go out per Section, only when every mark is in and no issue is open.
3. **Issues** (Track group). One open issue: the Reviewer challenged Batch 4's milestone and TRL in Review 2.
   - *Talking point:* disagreements between Mentor and Reviewer are recorded and resolved in one place,
     not in email.
4. **Rankings**. Students across the six reviewed Sections, ranked from Review 1, milestones and TRL.
5. **Project Titles** (Share group). Every Batch's title, kind and domain, filterable by Section.
6. **Announcements** and **Resources**. Three announcements (Review 1, Review 2 schedule, marks due)
   and three resources, one of them the pinned final report template.

## 2. Mentor with a full inbox: Dr. A. Kumar (5 min)

Sign in as **EMP1088**. Kumar mentors Batches 1 and 3 here, and a Batch in IV CSE Section III.

1. **Dashboard**, then **Pending approvals**. Two milestones wait: Batch 1's M6 *Testing and Validation*,
   then IV CSE Section III Batch 2's M5, sent again after a correction.
   - Open it: the test report is a PDF with a test table and a results chart, opened at page width under
     the line *Asked:*, which repeats what the checklist asked for. Click **Demo video** in the row of
     report names above the document: the
     Batch's YouTube link plays beside the checklist (it needs internet; the video is a stand-in).
     **Source code** is a link, shown as a card with *Open link*. Accept the three items and approve.
   - *Approve & Next* opens the resubmission (*Blood Donor Finder*, V2): *You asked in V1* repeats Kumar's
     correction, and *V1 file* opens the report he sent back, to compare with the revised one.
   - The review gives the document the whole screen: **Menu** at the top left brings back the app's menu and
     top bar. Keys: **A** accept, **C** correction, **J / K** next or previous report, **Ctrl+Enter** finish.
   - *Talking point:* the Mentor reads the actual file and approves in one place; the Batch is told at once.
2. **My Batches → Batch 3 → Milestones.** M5 is *returned for changes*, with the note asking for the
   escalation rules and the Wi-Fi routing test. M2 shows two versions: it was sent back once and approved.
3. **Dashboard → New work.** What every Batch wrote since Kumar last read it, on one page, questions first. Answer Ishaan's
   question about Wi-Fi complaints (Batch 3) and press **Read**: the Batch folds to one line. Below, the Batches without
   work since their last Project Hour.
   - *Talking point:* a Mentor of 29 Batches reads and answers in one place, without opening 29 projects.
4. **Start project hour**, IV CSE Section II. Check the work under each task and mark any absences.
   Choose **Done** for a complete task or **Needs changes** and describe the fix. For an individual task,
   select only the students who need to revise. Open **Meeting report** to check the prepared entry.
   - Answer Priya and check that the question leaves Issues. Under **Next task**, choose **Architecture**
     and enter “Show where the system removes names from resumes”. Select *Each student submits separately* and press **Save & next**.
     Batch 3 opens. The new task appears in Batch 1's **Architecture** section.
5. **Batch 1 → Workspace.** Open **Technology choices** to see the two submitted certificates and the missing names.
   Open **Architecture** to see the new task, comment on the answers or add a question.
   Choose **Close section** to move Architecture below the active sections. It stays editable.
   **Reopen section** brings it back. Select **Add** beside Arjun's suggestion to create *User trials*.
6. **Evaluations.** Review 2 marks for Batch 3 are still to do. Open **Workspace** beside the project's name
   to check the Batch's work.
7. **Questions.** Kumar answered Priya's question on citing partner data, and Priya accepted the answer.
8. **Batch 1 → Problem.** *Similar project ideas* draws a ring: *2 of 5 other Batches have this idea*. Both are in
   IV CSE Section IV: Batch 1's approved definition (green dot) and Batch 2's revision, still with its Mentor
   (amber dot). On the first visit after a rebuild the panel says *Checking…* for about a minute while the ideas
   are read; it needs internet and the OpenRouter key in `backend\var\openrouter.key`.
   - *Talking point:* the check compares who the project is for, the need and the outcome, not the words: the
     three titles share almost none.

## 3. Mentor of the struggling Batch: Dr. S. Rao (4 min)

Sign in as **EMP1021F**. This is the Head's faculty login: the Head's own login never mentors or reviews.

1. **Dashboard.** Batch 2 has waited five days for a decision on M5. Rao has a reminder from the scheduled
   job and one from the Head.
2. **My Batches → Batch 4 → Milestones.** M4 shows *late*; M5 is two days overdue with nothing submitted.
   Rao's guidance note on M5 tells the Batch what to send by Friday.
3. **Issues.** The Reviewer says Batch 4 is at M3 and TRL 2; Rao has M4 and TRL 3, and can accept the
   Reviewer's pair or propose another.
   - *Talking point:* the Batch sees that its milestone and TRL are under review, not the argument itself.
4. **Achievements.** Batch 2's conference paper is waiting for Rao to verify.

## 4. Reviewer: Dr. P. Shah (3 min)

Sign in as **EMP1102**.

1. **Dashboard.** *Tasks* shows the open issue on Batch 4; *Evaluations* shows Review 2 at 2 of 4 submitted,
   due in five days, with Batch 4 flagged "1 document missing".
2. Open Batch 4's evaluation: the Batch uploaded its slides but not the design document, which is part of
   why Shah challenged its milestone and TRL.
3. **Issues.** The challenge on Batch 4, with both sides' values.

## 5. Head of Department: Dr. M. Iyer (3 min)

Sign in as **HOD_CSE_ECE**: Iyer's own Head of Department login, appointed by the Admin for CSE and ECE.
It reads everything in those branches and changes nothing.

1. **Dashboard.** A tile for every Section, by Year, with CSE and ECE on lines of their own. A red number
   counts the Batches there that need attention: blocked, overdue, marks late, or waiting on the Mentor.
   **Excel** lists every Batch and student.
2. **IV CSE II** (red 2). Batches under each Mentor, with phone and email. Open Batch 4: M5 overdue, its
   students and their project-hour attendance. **Excel** and **Print** give the same list.
3. **Open project ›** on Batch 4: the whole project page, marks and files included, with nothing to press.
4. **Mentors.** Every Mentor with a tile per Section they mentor; those with the most to catch up on first.
5. **Search** a roll number, name, Batch title or employee ID: only CSE and ECE are searched.

## 6. Principal: Dr. L. Verma (3 min)

Sign in as **PRINCIPAL**. One login for the whole college: it reads every branch and changes nothing.

1. **Home.** *Batches needing attention*: the branches, the one with the most first, each with its HoD. *Progress
   and results*: one grid, a column for each branch. Who has signed in, titles, the first milestone, then the
   results an HoD reports upward, each on the colour of the band it has reached.
   - *Talking point:* the Principal sees which HoD to call and has the phone number beside it.
2. **Computer Science.** What HOD_CSE_ECE sees, for this one branch: its Sections, the six result cards and its
   Mentors. Open IV CSE II, then **Open project ›** on Batch 4. **Next** goes on to the next Batch, **‹ Section II** back.
3. **Projects → Projects.** Every project of the college, to search or filter by branch, Year and field. Open **Crop
   Disease Detection from Leaf Images**: brief, team, milestones with their documents, Review 1 with its marks, Project
   Hours and discussion on one page. Nothing can be changed; the project can be bookmarked, followed or shortlisted.
4. **Projects → Project Reports, Project Titles, Rankings.** On screen only, without Excel or print. A title opens the
   project here too.

## 7. Chairman: Mr. H. Mehta (3 min)

Sign in as **CHAIRMAN**. Home has plain facts for parents, companies and visitors. From there any project opens with
everything APMS holds of it.

1. **Home.** How many projects there are, then the projects for visitors. Then what needs attention, this year's achievements (patents, papers, prizes), the branches and
   Years in one table, the milestones by date, and the fields.
   - *Projects for visitors* are the Head's choice: sign in as **EMP1021** and open *Saved Projects → Shortlists*
     to see where they are chosen.
2. **Projects.** Every project of the college; search, or filter by branch, Year and field.
3. Open **Crop Disease Detection from Leaf Images**: the prize with its certificate, the pictures, the whole brief, the
   documents under each milestone, the marks of Review 1, every Project Hour with the Mentor's advice, the discussion,
   and the team. A document opens on the page. **Next** goes on through the same list.
   - *Talking point:* Home names no student, so it can stay open in front of guests. A project's page has marks and
     phone numbers.

## 8. Students (5 min)

**Priya N, Batch 1 Leader (22CS041)**

1. **My Project → Workspace → Partner feedback.** Under *Compare the matcher's top five*, select **Add work**.
   Add a note, link or file, or choose **Use existing work**. Press **Send to mentor**.
   The task shows **Waiting for mentor** until Kumar reviews it in Project Hour or Workspace.
   - Each question has its own box that saves automatically. Bhavana and Aditi answered the second question
     at the same time. Both answers are available for the Batch to choose from.
2. **My Project.** A full profile: abstract, technologies, keywords, repository and demo links, industry partner.
3. **Milestones.** Five approved on time, M6 sent early and waiting.
4. **Achievements.** The TechFest hackathon (runner-up) is verified by the Mentor.
5. **Questions.** The question about citing the partner's data, with the accepted answer.

**Batch 3 Leader (22CS109)**

1. **Dashboard / notifications.** M5 needs changes, and a reminder from the Mentor.
2. **My Project → Milestones → M5.** The Mentor's note, and the draft reopened so the Batch can fix and resend.
   **From Workspace** beside *Replace* offers the PDFs the Batch already has there.
3. **Questions.** A Batch 3 student's question on screenshots is still unanswered: a cue for the Mentor.

**New Student (22CS099)** must change the default password at first sign-in: show it if the audience asks
about onboarding.

## 9. Admin (2 min)

Sign in as **EMP0001**.

1. **Dashboard.** Two lists lead the page: work that waits for Admin or the Head, and work that is stuck
   although nobody reported it. Each row has the button that moves it on.
   - Under *People*, type a name or roll number to open the record or reset a password.
   - *Talking point:* the Admin knows whom to call before anyone complains.
2. **All Users** and **Faculty**: everyone in the demo, with roles.
3. **Feedback** (when enabled): a student's bug report about uploads on hostel Wi-Fi, and a Mentor's
   suggestion that the Admin has acknowledged.
4. **Principal and Chairman** (People): give either login to the next person; the old one stops at once.
5. **Audit Log**: every approval, return, release and challenge above, with who did it and when.

---

## If something looks wrong

- **Dates look stale or "overdue" counts are off:** the data was built on an earlier day. Run
  `demo-rebuild.bat`.
- **"This database already has an academic year":** run again with `--reset` (it deletes all data).
- **Feedback menu is empty:** see the `APMS_FEEDBACK_ENABLED` note above.
- **Nothing at 127.0.0.1:8081:** run `demo-start.bat`. If a rebuild fails, details are in
  `backend\var\demo-rebuild.log`.
