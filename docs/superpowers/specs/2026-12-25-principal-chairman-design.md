# Principal and Chairman

The user approved the pages and the plan on 2026-12-25 ("ok", then "implement"). Build in a separate copy, show it on the demo, release to live only on the user's word.

On 2026-12-27 the user had the stages (idea, prototype, finished product) removed from every page of both roles: the boxes, the labels, the column, the tabs and the band described below are gone.

On 2026-12-26 the user looked at the demo after each round and asked for changes:

- "visual hierarchy is missing. colors for this roles not good. lot of ai slop"
- "reduce oversized fonts", "dont mention human like statements in userfacing page", "remove ai commentary", "remove extra label help text", "project page has no useful info chairman role"
- "still project details are thin", "overwrite rule regarding project details", "any project dont add rules without asking me"
- "in principal login not able to see project details. remove chairman page link in principal role"

What follows describes the pages after the last round, released on 26 December 2026. The third round changed who may see what: the Chairman opens any project and sees of it what the Principal sees. The fourth gave the Principal the list of projects and the same page for each.

## Why

The Principal answers for work inside the college and asks HoDs about it. The Chairman answers to parents, companies and visitors and needs plain facts about student projects. Neither has a page today, and neither may change a project record.

## Approaches

1. **Build on the HoD's pages (chosen).** `hod_scope.py` already decides what a read-only viewer may open. The Principal gets the same scope with every active branch. The Chairman gets three new pages, and for a project the Principal's scope.
2. The Head's pages with the buttons hidden. Every new button would have to be hidden too, and one miss lets the Principal change a record.
3. New pages for both. Every later fix to the HoD's pages would be needed twice.

## Both roles

- One Principal and one Chairman at a time. Admin gives the role to the next person; the old login is switched off at once and its sessions end.
- Each has a login of its own that holds no other role and needs no faculty record.
- Only Admin creates these logins, on **Principal and Chairman** under People. Admin can also end a login before the next person is known.
- Five wrong passwords in a row stop either login for 15 minutes. Signing in, or a password reset by Admin, starts the count again.
- Screen only: no Print, no Excel. This academic year only.
- No Questions, no Ask, no Updates window. Register events stay with HoDs.

## Principal

**First page.** Titled "Dashboard", with the number of branches and Sections. Two boxes:

- *Batches needing attention*, "40 of 120". A line for each branch, the one with the most first: the number on red ("12/20"), the branch, its HoD with the phone number or "No HoD", and a bar for the share. A line opens the branch.
- *Progress and results*, one grid with a column for the college and one for each branch, every figure on the colour of its band. Rows: students signed in, projects with a title and first milestone completed, in the bands 90% or more, 50–89%, below 50%; then the HoD's five, in the HoD's bands. "–" where there is no figure yet. Under the grid the college's projects by type, the most common first. On phones each row becomes a heading with its figures below it.

**A branch.** What its HoD sees, in this order: what needs attention, with the Sections of the three Years side by side; the six result cards; a tab with its Mentors. The heading names its HoD and phone number. From there every Section, Batch, student and project opens as it does for an HoD, read-only, with released marks only.

**Projects.** The first entry of the menu's area Projects, at APMS's own address `/projects/`: the list described under Chairman, in the Principal's colour. A project opens at `/projects/<id>/`, the address every role has, with everything on one page in place of the other roles' tabs, and with the buttons Bookmark, Follow and Add to shortlist. The title of a project opens it from Project Reports, Project Titles and the search too. Under the title the branch leads to its projects and the Batch to its Section; a project opened from its Section leads back there, and Previous and Next go through that Section. A notification's link to a tab leads to that part of the page.

**Also:** Rankings, Project Titles, Project Reports, Saved Projects, announcements sent to everyone, Help, Feedback and search. The menu has no link to the Chairman's page.

**A branch's figure must equal the figure its HoD sees.** One pass works out every branch, so the rules are:

- A Batch counts for a branch when it is in one of the branch's Sections, or in a Prime Section and has a student of that branch.
- A student counts for their own branch, and only through a Batch that counts for it.
- A Prime Batch therefore counts in each of its branches, and once in the college's figure.

## Chairman

The menu has Home and Projects. Profile, change password and sign out stay. The top bar has no search box, announcements or notifications, and there is no Help or Feedback. Apart from their own pages and the files of a project, every address is refused.

**What they see of a project:** all that the Principal sees. The Chairman has no limit of their own. APMS's rules for everybody hold: marks once the Head has released them, a Batch's unsent draft for the Batch alone, evaluators' overall remarks not for the Principal and so not for the Chairman. Home names nobody but the Principal, with the phone number.

**Student projects (first page).** Under the title the numbers of projects, students, branches and Mentors; beside it a search. In this order: ideas, prototypes and finished products as three blocks; projects for visitors, each with its stage and branch; what needs attention, with the Principal's name and phone; achievements this year, with the three latest and the project each belongs to; branches and Years in one table; the milestones by date with a line at today; the fields. Branch names, Years, stages and fields open Projects with that filter chosen.

**Projects.** Every project of the semester, in a table of 15 to a page: stage on its colour, title, field, branch, Year, milestones, achievements. Search in title or problem; filters for branch, Year and field; three orders; tabs All, Ideas, Prototypes, Finished products, Achievements and Without a title, each with its count. Once two semesters of the year have started, a choice of semester. On phones a project takes two or three short lines and the filters fold behind one button.

**A project.** Everything APMS holds of it, on one page:

- branch, Year, Section and Batch under the title
- idea, prototype and finished product as one band with the project's stage filled
- its achievements, each with event, date, students and proof
- the pictures the Batch has handed in
- the whole brief under the app's own names, and its version history: each version with what is new in it
- the team with photo, roll number, phone, email and Project Hours attended; its Leader and the Mentor
- details: field, project type, industry partner, technologies, keywords, TRL and its date, the last Milestone/TRL issue, Batch room, demo and repository links, the Head's remark for visitors. Only what is known appears.
- every milestone with the day it was completed or is due, marked Late, Overdue or extended; its documents with earlier versions; the Mentor's reason and the Batch's note; then the final submission
- every review published for the Section: day, venue, Reviewer, documents and, once released, the marks by student, evaluator and criterion
- every Project Hour under the milestone it was about: work done, problems, the Mentor's advice, attendance, comments
- the discussion of the Batch with its Mentor

Previous and Next follow the list it was opened from.

### How the figures work

| Figure | Rule |
|---|---|
| Stage | `Project.current_trl`: 1–3 idea, 4–7 prototype, 8–9 finished product |
| Achievements | verified, of the academic year: patents, papers, and competitions won or runner-up |
| Industry-sponsored | projects of the type Industry-sponsored, whether or not a company is typed in |
| Progress in 30 days | a milestone approved in the last 30 days, or the project is completed |
| Milestones | the semester's active milestones; one counts once its Mentor approved it. "Late" was approved after its date, "Overdue" is past its date and open. Nothing is due once the project or the semester has ended |
| Project Hours | the records of the Batch's Project Hours that are not deleted |
| Branch rows | a Prime Batch counts in each of its students' branches, and once in the college's totals |
| Never signed in | active students of every year without a sign-in |
| Projects for visitors | shortlists the Head shares with the Chairman by name; this semester's projects, latest added first. The Head's remark stands on the project's own page. Until the Head has chosen, the six most advanced projects with a title |
| Projects completed, for the Principal | "–" while nobody has completed and the final submission is not due; red only after it is due |

## Look

- **Role colours**: Principal petrol `#056063`, Chairman midnight `#1b2a4a`. Menu, dark bands, titles and lines take the role's colour. The Head, the Principal and Admin see the Chairman's pages in their own.
- **A colour means one thing.** Red needs attention, amber is the middle band, blue has reached the top band, gold was earned. On the Chairman's pages light blue, blue and green are idea, prototype and finished product.
- **Names, labels, numbers, dates and buttons only.** No sentences, no comments on the figures, no second line that explains a label, no icons in the content. Longer texts are only those that a Batch, a Mentor or the Head wrote.
- **Type no larger than on Admin's dashboard**: page title 24 px (20 on phones), the three stage numbers 24, other numbers 18, headings 16, text 13 to 14, small text 12.
- **Order comes from colour and weight, not from size**: boxes with solid title bars, compact rows, every number once.
- An HoD's own pages keep their approved look. The Principal sees the same content with title bars and solid states.

## Access

`NON_HOD_ROLES` keeps its five roles. Each rule that lets in a whole group of roles gets an explicit answer for both.

| | Principal | Chairman |
|---|---|---|
| Project, progress, discussion, achievement, file (as an HoD, every branch) | yes | yes, on the Chairman's project page |
| Help, Feedback | yes | no |
| Rankings, Project Titles, Project Reports, on screen | yes | no |
| Saved Projects: bookmark, follow, shortlist | yes | no |
| Export of any kind | no | no |
| Updates, Ask, Questions, evaluations | no | no |
| The Chairman's pages (`chairman.view`; the Head too) | yes, without a link | yes |

- **The Chairman is refused by default.** `ChairmanPagesMiddleware` lets a Chairman through to a short list of URL names, their pages and a project's files, and answers 403 for the rest. Many views ask only for a sign-in, so rules alone would leave gaps.
- **The Principal's scope** is `resolve_hod_scope` with every active branch and no appointment. The Chairman reads projects through the same scope (`roles.VIEWERS`). `active_hod_branches` stays an HoD's own, so register events are untouched.
- **Every POST to a project page** by the Principal is refused, as for an HoD.
- **Export** is one rule, `report.download`, held by the roles that could download before.

## Password tries

`apps/accounts/sign_in_limit.py`. Each wrong password for these two logins is an audit entry `user.wrong_password`; the fifth also writes `user.sign_in_stopped`. No table and no shared cache are needed, and the count holds across server processes. The user's row is locked while a try is checked, so parallel tries cannot slip past the limit. While stopped, the right password is refused too, with the minutes left.

## My calls

- Project Reports for the Principal: it was in the approved drawing's menu; the plan text does not name it.
- A prize is a win or runner-up place in a competition.
- "Other" comes last among the fields.
- A Section opened by the Principal shows all its Batches. For a Prime Section that can be more than the number on the branch page, which counts only Batches with that branch's students.
- When the Chairman role moves, shortlists shared with the old login are shared with the new one.
- The Chairman gets no notifications at all, so nothing waits unread behind a page they cannot open.

Decided while building:

- Only the Principal's link to the Chairman's page went. The address still opens for the Principal, as for the Head and Admin.
- The reports of the other roles have no links on the titles, as before.
- Password tries do not run out with time. Tries at `/django-admin/` count too. A Login ID typed in other capitals does not, because no password is compared.
- A print page counts as an export, so neither login has one, released marks included.
- Only the Head can choose the Chairman under "Selected people". When the Head changes, the Chairman sees the new Head's lists only.
- After a semester is completed, the Chairman's pages keep showing it until the next one starts.
- A search needs every word, in any order. It also reads the abstract and the objectives.
- The number on each tab follows the search and the filters.
- "Branches without an HoD" counts only branches with projects, the same branches as in the totals.
- With a semester but no Batches, the Principal still sees how many students signed in. A branch without Sections has no row.
- The Principal sees shortlists shared with any department, as the Head and Admin do. The search can open one list of every Mentor in the college.
- Until it is handed in, the final submission has its own line, on Home and on a project's page, only when it falls on another day than the last milestone.
- A row names the three latest achievements of a project, then "+2". On a project's page a completed project says "Completed 1 Sep" beside its Batch.
- On a project's page a long text folds after a dozen lines. Earlier versions, marks by criterion, and all but the last five Project Hours and messages fold too.
- The Head's remark for visitors is read by the Head and the Chairman: as in Saved Projects, a shortlist shared by name is read by its owner and the people named.
- On a branch page the HoD's card still shows unfinished projects in red all semester, because it is the HoD's own card.
- Admin's Recent changes names each time either login is given or ended.
- HoDs now read two texts written for both: "Read-only access." and, on an empty Mentors page, "here" in place of "in your branches".
- Help articles live in the database. Admin adds the three in `docs/guides/help-principal-and-chairman.md` after the release.

## Not built

Comparison with last year, a compose box from the Principal to HoDs, exports, any page for a trust member other than the Chairman.
