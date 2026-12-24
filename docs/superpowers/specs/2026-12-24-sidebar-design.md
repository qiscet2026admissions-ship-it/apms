# Sidebar: icon strip, pop-out panel, enamel pins

Approved by the user on 2026-12-24 (mockup 15, after fourteen others). Build on the demo first; live needs its own yes.

## Why

The old sidebar "feels and looks like AI slop". It also takes 240 px of a 1366 px screen and lists up to 36 links at once.

## What was agreed

- **Strip.** 92 px wide, in linen book cloth of the role's colour. The college seal and "APMS" on top, then one button per area: a 27 px line icon with one gold detail and a 13 px name. Help sits at the bottom.
- **Panel.** A button with several pages opens a white panel beside it, as tall as its pages. Each page is a 132 x 108 px cell with a 42 px solid icon (role colour and gold) and a 14 px name, with thin rules between. Two or four pages use two columns of 148 px.
- **Where you are.** The area and the page you are on show an enamel pin instead of the icon: white, yellow and role-colour enamel with gold edges. 38 px on the strip, 47 px in the panel. Names go bold, not bigger. On the strip nothing is drawn behind the pin. In the panel the cell takes the strip's cloth.
- **One pin on the strip at a time:** the open area, or else the one you are in.
- **A page that is not in the menu** marks the page it is opened from, so the pin never disappears while you work.
- **Pointing or keyboard focus** turns a cell into the cloth with its icon in white and gold.
- **Movement, 200 ms.** The new pin lands, the old one shrinks back to a line icon, the other buttons slide. The panel grows out of its button and moves between areas. None of this with reduced motion.
- **Below 992 px** the strip becomes a 64 px bar at the bottom of the screen. With more than five areas it shows four and More. Panels open as a sheet above the bar; an area behind More has a way back.
- **No counts in the menu.**
- **Older browsers** (Chrome 109 on Windows 7 and 8, Firefox 115) cannot work out the role's colour. They get the same menu in one navy for every role.

An area with one page is a plain link.

| Role | Areas and pages |
|---|---|
| Admin | Home. Batches: Batches, Projects, Issues, Mentors, Coordinators. Reviews: Reviews & Rubrics, Sessions, Reviewers, Results, Rankings. People: Students, Faculty, Heads of Department, All Users, Student Photos, Import Users. Setup: Academic Years, Semester Setup, Academic Master Data, Promote Students. Reports: Reports, Project Reports, Project Titles, Achievements, Saved Projects. Notices: Announcements, Questions, Resources. System: Audit Log, Backups, Emergency lockdown, Ask Settings, Project rooms. Help: Help, Feedback. |
| Head | Home. Batches: Batches, Issues, Mentors, Coordinators, Heads of Department. Reviews: as Admin. Setup: Academic Year, Semester Setup. Reports: as Admin. Notices: Announcements, Questions, Resources, Project rooms. Help. |
| HoD | Home. Reports (Project Reports). Events (Register events). Saved (Saved Projects). Notices (Announcements). Search. Help. |
| Mentor | Home. Batches: My Batches, Form Batches, Pending approvals, Deliverables, Issues, Reset student password. Reviews: Evaluations, Reviews, and for a coordinator Sessions and Reviewers. Projects: Project Titles, Project Reports, Rankings, Achievements, Saved Projects. Notices: as Head. Help. |
| Reviewer | Home. Reviews: Evaluations, Assigned Reviews, Assigned Batches, Issues. Projects: Project Titles, Project Reports, Rankings, Saved Projects. Notices: Announcements, Questions. Help. |
| Student | Home. My Project. Projects: Project Titles, Saved Projects, Rankings, Achievements. Notices: Announcements, Questions, Resources. Help. |

Every link of the old sidebar is kept, with the same rules for who sees it.

## Rejected, not to be tried again

A lighter box behind the active icon and name in any colour, a gold tile or frame, a curved white tab, pale tints, counts, oversized pins and names (56 and 72 px).
