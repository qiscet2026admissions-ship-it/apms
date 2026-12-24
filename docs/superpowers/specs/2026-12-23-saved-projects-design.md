# Saved Projects: bookmarks, following and shortlists

**23 December 2026 · Approved**

## Why

People come back to the same projects for three reasons: to find one again, to follow its progress, and to pick projects for an exhibition, funding or incubation. Today they search for it each time and keep their choices outside APMS. Saved Projects covers all three as separate actions, because someone may bookmark 50 projects, follow 10 and shortlist 5.

## Decisions

Decided by the user:

- Bookmark, Follow and Add to shortlist are independent.
- Everyone can bookmark any project they can see listed. They can follow only projects they can open.
- Admin, Head, HoDs, Mentors and Reviewers can create any number of named shortlists. A project can be in several.
- Only the creator can change a shortlist or its remarks. This includes Admin: nobody else can.
- The creator shares a shortlist with the whole institution, a department or selected people. Student visibility is a separate switch, off by default.
- Everyone who can see a shortlist sees its remarks, including students.
- Bookmark notes are private to their author.
- Follow categories have one set of defaults, which can be changed for a single project.
- One sidebar page, Saved Projects, with three tabs.
- Everything is kept across semesters. After a semester closes, a saved entry keeps its title line, though the project page stays closed to people who lose access.
- Followers are told as each event happens.

Everything marked **My call** was not discussed and can be changed.

## Not included

Shared editing of shortlists, comments on shortlists, suggesting projects to a creator, email notices, exports, and dashboard cards.

## Approaches

| How followers are told | Trade-off | Outcome |
| --- | --- | --- |
| **As each event happens** | Someone who follows many projects with every category on gets many notices. | **Chosen** |
| Grouped every 30 minutes | Fewer notices, but late, with an extra table and a dependence on the timed job. | Rejected |
| Daily summary | Fewest notices, but news is up to a day old. | Rejected |

The feature is a new `saved` app, since it is used across projects, titles and dashboards. Access is worked out each time instead of being stored, so it stays right when a Mentor, Section or HoD changes.

## The page

```
Saved Projects
[ Bookmarks 12 ]  [ Following 4 ]  [ Shortlists 3 ]

Bookmarks
  Smart irrigation using soil sensors
  III Year · CSE · Section A · Batch 4 · Mentor name
  Note: Possible patent. Look again after Review 2.   Edit note · Remove

  Campus bus tracker                      2025-2026 · Semester II, closed
  III Year · ECE · Section B · Batch 9 · Mentor name

Shortlists
  My shortlists                                      [ New shortlist ]
  Project Exhibition 2027     8 projects · Institution · Students can see
  Shared with me
  Patent candidates           3 projects · by Name
```

- The title links to the project only when the person can open it. Otherwise it is plain text.
- Newest first, with a search box once a tab has more than one page. Pages are 30 long, as elsewhere. (**My call**)
- The Following tab starts with the default categories. Each followed project shows "Default updates" or "Custom updates", with a button to change it.
- Students see the Shortlists tab only when at least one shortlist is shared with them. (**My call**)
- The sidebar entry appears for all six roles.

## The controls

- **Project page:** Bookmark, Follow and Add to shortlist, beside the Batch switcher. On phones they fold into one Save menu.
- **Lists:** Projects / My Batches, Project Titles and the HoD's Section page. Each row has one bookmark button and a small menu with Follow and Add to shortlist. Actions the person cannot take are left out. Print and Excel are unchanged.
- **Add to shortlist** lists the person's own shortlists with tick boxes, plus New shortlist.
- Buttons update in place, and still work as ordinary form posts without JavaScript. Pressing twice never creates a duplicate.
- **My call:** other pages that mention projects, such as Rankings and Evaluations, get no controls. The project page is one click away.

## Who can see what

**Title line:** title, Batch, Section, semester and Mentor.

| Person | Whose title line they can see |
| --- | --- |
| Admin, Head, Mentor, Reviewer, Student | Any project, as Project Titles shows in an open semester |
| HoD | Projects with a student from a branch they currently head |

- This is the one exception to the closed-semester rule. It applies only on Saved Projects, to projects already bookmarked, followed or in a shortlist the person can see. Project Titles, project pages and files keep today's rules.
- **My call:** the title shown is the project's current title, not a copy from the day it was saved.
- **My call:** in a shared shortlist, rows an HoD may not see are left out, with a line such as "2 projects outside your branches". Their remarks are left out too.

**Shortlists**

| Shared with | Seen by |
| --- | --- |
| Only me (the starting choice, **my call**) | The creator |
| Institution | All staff |
| Department | Staff of the chosen department, HoDs who head one of its branches, Admin and Head |
| Selected people | Those people only. Admin and Head see it only if selected |

- The student switch adds all students to Institution, or students in the department's branches to Department. For Selected people it lets the creator pick students too. Turning it off hides the shortlist from every student at once.
- Beside the switch: "Students will see every remark in this shortlist, including ones you add later. A shortlisted Batch may read its own."
- **My call:** the department starts as the creator's own. Creators without one choose it.
- **My call:** selected people are not notified. The shortlist appears under Shared with me.
- **My call:** if a creator's account is deactivated, the shortlist stays visible and nobody can edit it.

**Ownership:** APMS lets Admin skip ownership checks. Notes, follows and shortlist editing therefore look records up by owner instead of relying on the normal permission check. No page shows someone else's note, and the audit log never holds note text. Notes are still stored as ordinary text in the database and its backups, so whoever runs the server could read them.

## Following

| Category | Default | Sent when |
| --- | --- | --- |
| Milestone approvals | On | A milestone is approved, or its approval is withdrawn |
| TRL changes | On | The level changes, by the Mentor or by resolving a challenge |
| Verified achievements | On | An achievement linked to the project is verified |
| Project completion | On | The project is completed, marked Incomplete or reopened |
| Project Hour updates | Off | A Project Hour is added or changed |
| Submissions | Off | A milestone or the final project is submitted |
| Overdue milestones | Off | The current milestone passes its deadline without a submission |
| Review result releases | Off | Results for the project's Section are released |
| Discussions and document updates | Off | A discussion message is posted, or the approved problem definition changes |

- **My call:** withdrawn approvals, Incomplete and reopened are included so that followers are never left with news that is no longer true.
- Notices use the existing bell and list, name the project and link to the right tab.
- Access is checked for each follower at that moment, using the rule of the page the notice opens. Someone who can open the project but not its discussion is never told about a message.
- A notice says what happened, without Mentor comments, reasons, marks or message text.
- The person who acted, and anyone APMS already told about the same event, gets no second notice.
- One action gives each follower one notice. Approving M1 to M3 together sends one, and so does releasing results for a Section where they follow five projects.
- Overdue comes from the existing half-hourly job, once per milestone and deadline. Milestones already overdue when the person started following are not reported.
- A problem while telling followers is logged and never undoes the approval or submission itself.
- **My call:** a changed default applies to every followed project without its own setting. "Use defaults" removes a project's own setting.
- After the semester closes, the follow stays listed and nothing more is sent, because a new semester creates a new project.

## Data

New tables only. No existing table changes.

- **Bookmark:** person, project, note (up to 1,000 characters), date. One per person and project.
- **Follow:** person, project, date, the project's own categories or none. One per person and project.
- **Follow defaults:** one row per person, created on the first change.
- **Shortlist:** creator, name (up to 100 characters, unique for that creator), sharing choice, department, student switch, dates.
- **Shortlist person:** shortlist and person.
- **Shortlist entry:** shortlist, project, remark (up to 500 characters), date. One per shortlist and project.

Deleting an empty Batch removes its project's saved entries, so saving a project never blocks the deletion. Removing a bookmark that has a note, or deleting a shortlist, asks first. Creating, sharing and deleting a shortlist goes in the audit log.

## Build order

Each step works by itself and can be released separately.

1. Tables, access rules, sidebar entry and page
2. Bookmarks and notes, with the list and project-page buttons
3. Following, categories and notices
4. Shortlists, remarks and sharing
5. Security, speed and screen checks across the whole feature, and updates to the business rules, permission matrix, SRS and interface documents

## Checks

- Tests for each role and sharing choice, including Admin trying to edit another person's shortlist or read their note.
- Tests that closing a semester keeps the title line and closes the link, and that an HoD losing a branch loses its rows.
- One test per category for who is told, who is skipped and what the notice says.
- The number of database queries stays fixed as lists grow, and telling followers does not slow with the number of projects in a Section.
- The real actions tried on screen as every role, on mobile and desktop, on the demo first.
- The live release, with its database update, waits for a separate yes.
