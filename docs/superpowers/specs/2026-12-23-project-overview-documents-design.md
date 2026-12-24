# Project Overview: brief, submitted documents and in-app viewer

**23 December 2026 · Approved**

## Why

Overview should be the one place to understand a project, follow its progress and read what the Batch has submitted, without leaving APMS. Batch details stay exactly as they are: position, layout, controls and phone behaviour.

## Decisions

Decided by the user:

- Overview order: brief, profile, submitted documents, Mentor advice, next review.
- Documents cover milestones, reviews and final submission, including submitted links. Final submission shows current files only.
- Clicking a file shows its contents inside APMS. Office files are converted on first opening.
- LibreOffice does the conversion, shown in APMS's own viewer.

Everything marked **My call** below was not discussed and can be changed.

## Approaches

| Approach | Trade-off | Outcome |
| --- | --- | --- |
| **Separate converter service, PDF.js viewer** | One more Windows service to install and look after. | **Chosen** |
| APMS starts LibreOffice itself | Fewer parts, but APMS runs as `LocalSystem`, so a malicious student file could take over the server. | Rejected |
| Server turns every page into a picture | No PDF.js, but PDFs would need converting too, text could not be selected, and it is heavy for 2 processor cores. | Rejected |

## Overview

- **Brief:** Problem description, Objectives, Scope, then Abstract closed. Only approved text, taken from the project record and drawn with the Problem tab's own formatting. Long description, objectives and scope open in place. Empty sections are hidden. With nothing approved: "No approved problem definition yet."
- **Profile:** Domain, Project type, Technologies, Keywords, Repository, Demo, Industry partner. Filled fields only; two columns, one on phones. Hidden when all are empty.
- **Mentor advice** and **Next review** keep today's content and rules.

## Submitted documents

- Groups: each milestone, each review, then final submission, in order. Groups without documents are hidden; with none at all, "Nothing submitted yet."
- A row has the name, version, date and a download button. A submitted link opens its own site in a new tab.
- **My call:** a document resubmitted unchanged keeps its version and date. A milestone resubmission carries every document forward, so otherwise the same file would appear as several versions.
- Each milestone or review has one "Earlier versions" list. It includes documents that a later submission no longer has.
- Final submission appears only while Submitted, Resubmitted or Approved. It is hidden while Returned or not submitted. Its rows show the submission date and no version number.
- The list shows only what the person may open under today's rules. For example, Students and Reviewers lose milestone files when the semester closes. Links in a milestone follow the same rule as its files.
- The list is built with a fixed number of database queries, however long the history.

## Viewer

- A large overlay on desktop and full screen on phones: name, version, Download, Close, and page and zoom controls where they apply.
- Close, Esc and the phone's Back button return to the same place on the page.
- Without JavaScript, a name opens or downloads the file as today.

| File | Shown as |
| --- | --- |
| PDF | Pages, through PDF.js |
| Word, PowerPoint, Excel | Converted to PDF, then the same |
| JPG, PNG, WebP | Image with zoom |
| Text and source code | Plain text, first 1 MB. HTML and SVG appear as code and never run |
| ZIP | List of names and sizes, first 1,000 entries. Nothing is extracted |
| Anything else | "This file type can't be previewed." and Download |

- **My call:** the type is decided by the file's extension and checked against its contents, because browsers often send a wrong type for source code.
- PDF.js is a pinned copy served by APMS. Scripts inside PDFs do not run.
- **My call:** the Mentor review and evaluation screens keep their current viewer. Moving them over is a separate change.

## Conversion

1. The viewer asks APMS for a preview. APMS checks the person's permission on the file.
2. A stored preview is shown at once.
3. Otherwise APMS places a copy of the file in the converter's inbox and answers "Preparing preview…". The viewer asks again every second, so no web thread waits.
4. The converter turns it into a PDF. APMS checks that the result is a PDF, then stores it.

- **Converter service:** `APMS-Preview` runs LibreOffice under its own Windows service account, which has no password to manage. It works on one file at a time with a fresh LibreOffice profile.
- **Limits (my call):** 90 seconds, 2 GB of memory, 50 MB in and 100 MB out. A file over a limit is stopped and offers the download.
- **Isolation:** macros are off and a firewall rule blocks the service from the network. It can use only its own folder, `C:\ProgramData\apms-preview`. It is explicitly denied `C:\apm`, because at present every Windows account on this PC can read and change that folder, including the settings and key files.
- It runs on the Python that comes with LibreOffice, because APMS's Python sits in the WebConfig user's private folder.
- **Stored previews:** kept by the file's SHA-256 fingerprint, so a changed file never shows an old preview. They live outside the uploads folder and stay out of backups. **My call:** up to 2 GB; the least recently opened go first.
- **Failures:** a damaged or password-protected file says "This file can't be previewed. It may be damaged or password-protected." and is not tried again. If the time limit was reached or the converter is stopped, the next opening tries again.
- Permission is checked on every request, including each time a stored preview is opened.
- The demo server uses the same code. Without a converter it offers the download for Office files.

## Unchanged

Database, submission and approval workflows, role permissions, original files, other project tabs and the uncommitted work already in this folder. No document leaves the server.

## Checks

- **Automated:** approved text only; grouping, unchanged resubmissions and removed documents; final files hidden while Returned; each role's access to the list, originals and previews, before and after the semester closes; query count with a long history; damaged, protected, oversized and wrongly named files; one conversion for repeated or simultaneous openings.
- **On screen:** 1440, 768, 390 and 320 px, light and dark, keyboard only, and scroll position after closing.
- **Converter:** real DOCX, DOC, PPTX, PPT, XLSX and XLS files; proof that the service account cannot read `C:\apm` or reach the network.

## Order of work

1. Overview brief and profile.
2. Submitted documents.
3. Viewer for PDF, images, text and ZIP.
4. Converter and stored previews.
5. Full checks on the demo server.

Installing LibreOffice, creating the service, its firewall rule and folder permissions, and releasing to live each need the user's yes when they come up.
