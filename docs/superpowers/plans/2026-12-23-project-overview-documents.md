# Project Overview and In-App Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline, in this session). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Overview shows the approved brief, profile and every submitted document, and opens documents inside APMS.

**Architecture:** `overview_documents.groups` builds the permitted history with a fixed number of queries. `files/previews.py` decides how each file is shown and hands Office files to a separate converter through an exchange folder. `file-viewer.js` draws the result, using PDF.js for pages.

**Tech Stack:** Django 6.1, plain JavaScript, `pdfjs-dist` 6.5.438 (legacy build), LibreOffice with its own Python.

**Spec:** `docs/superpowers/specs/2026-12-23-project-overview-documents-design.md`

## Global Constraints

- Batch details, other tabs, the Mentor review and evaluation viewers, permissions and the database do not change.
- Limits: 90 seconds, 2 GB memory, 50 MB in, 100 MB out, 2 GB of stored previews, 1 MB of text, 1,000 ZIP entries.
- Every preview request runs `require(user, "file.download", record)`.
- `static/css/app.css` must not contain `:has(`. Pages work without JavaScript.
- No commits: the working tree holds the user's uncommitted work. Installing, creating the service and releasing each need a separate yes.
- Tests: from `backend`, `.venv/Scripts/python.exe -X utf8 -m pytest <path> -p no:cacheprovider`.

## Review Focus

1. A file named `.pdf` that is not a PDF: the viewer says it can't be previewed. (Task 3)
2. The same file submitted by two Batches: one stored preview, permission still checked per file. (Task 4)
3. The converter stops during a conversion: the viewer offers the download and does not wait forever. (Task 4)
4. A link whose address is very long: the row wraps on a 320 px phone. (Task 5)
5. Text that is not UTF-8: shown readably, no server error. (Task 3)

### Task 1: Brief and profile

**Files:** Modify `apps/projects/problem_page.py`, `apps/projects/views.py`, `templates/projects/detail.html`, `static/css/app.css`. Create `templates/projects/_overview.html`. Test `apps/projects/tests/test_overview_page.py`.

**Produces:** `problem_page.brief(project) -> list[dict]` with `key`, `label`, `html`, `long`, in the order description, objectives, scope, abstract.

- [x] Failing tests: `test_brief_shows_approved_text_only` (a draft's text is absent), `test_empty_sections_and_profile_fields_are_hidden`, `test_nothing_approved_says_so`, `test_profile_links_open_in_a_new_tab`.
- [x] Implement, with Abstract in a closed `<details>`. Run these and the existing `apps/projects/tests`.

### Task 2: Submitted documents

**Files:** Create `apps/projects/overview_documents.py`, `templates/projects/_overview_documents.html`. Modify `apps/projects/deliverables.py`. Test `apps/projects/tests/test_overview_documents.py`.

**Produces:** `deliverables.may_read_submitted(user, project) -> bool`, used by `may_open_deliverable`. `overview_documents.groups(user, project) -> list[dict]` with `title`, `rows`, `earlier`; a row has `name`, `version`, `at`, `file`, `url`.

- [x] Failing tests: milestone, review and final order; an unchanged resubmission stays V1; a removed document moves to earlier; drafts absent; final files shown for SUBMITTED, RESUBMITTED and APPROVED only; Student and Reviewer lose milestone rows after closure while the Mentor keeps them; every listed file passes `can(user, "file.download", file)`; the same query count for 1 and 6 versions.
- [x] Implement and run.

### Task 3: Previews of PDF, images, text and ZIP

**Files:** Create `apps/files/previews.py`. Modify `apps/files/views.py`, `apps/files/urls.py`, `config/settings/base.py`, `config/settings/test.py`. Test `apps/files/tests/test_previews.py`.

**Produces:** `previews.describe(record) -> dict` with `state` (`ready`, `preparing`, `failed`) and, when ready, `kind` (`pdf`, `image`, `text`, `zip`). Routes `files:preview` (JSON) and `files:preview_content` (bytes).

- [x] Failing tests: kind by extension; contents checked for PDF, image and ZIP; HTML and SVG as text; cp1252 text; 1 MB and 1,000-entry cuts reported; 403 for an outsider on both routes; unsupported message.
- [x] Implement and run.

### Task 4: Office conversion

**Files:** Create `deploy/preview/converter.py`, `deploy/preview/setup.ps1`, `deploy/preview/undo.ps1`. Modify `apps/files/previews.py`, `deploy/DEPLOY.md`. Test `apps/files/tests/test_conversion.py`.

**Interfaces:** Exchange folder `APMS_PREVIEW_EXCHANGE` with `inbox/<sha256>.<ext>`, `work/`, `outbox/<sha256>.pdf` or `<sha256>.error` (`failed` or `timeout`) and `alive`, touched at least every 5 seconds. Stored previews in `APMS_PREVIEW_CACHE/<sha256>.pdf` or `.failed`.

- [x] Failing tests with a fake converter: asked twice, queued once; result stored and reused; a result that is not a PDF fails; `failed` is remembered and `timeout` is not; a stale `alive` offers the download; over 50 MB is never queued; least recently opened removed first.
- [x] Implement and run. The real conversion check waits for the install.

### Task 5: Viewer

**Files:** Create `static/js/file-viewer.js`, `static/vendor/pdfjs/` (with its licence), `templates/includes/file_viewer.html`. Modify `static/css/app.css`, the Overview templates. Test `var/test_overview_visual.py`.

- [x] Overlay from 768 px, full screen below; page and zoom controls; Back, Esc and Close; pages drawn only when near the screen.
- [x] Chrome checks at 1440, 768, 390 and 320 px, light and dark, keyboard, long link, scroll position.

### Task 6: Full check

- [x] Full suite, ruff, business rule BR-333.
- [x] Real Office files through the service; released live and on the demo.
- [x] Converter switched on, by the user's choice without the network block: Windows Firewall is off on this server.
