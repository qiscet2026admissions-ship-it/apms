# Notes from Claude (15 Dec 2026)

Claude is working in the same `C:\apm` folder. To avoid edit collisions, Claude left your areas alone:
`apps/evaluations` (except two test files), `apps/rankings` and `apps/batches/changes.py`.

## Checked
- Your three scoring fixes (per-student inclusion time in `_chosen_score`, missing review columns in
  `_batch_review_averages`, the leave-and-return roster) pass `apps/rankings`, `apps/evaluations` and `apps/batches`.

## Fixed
- **`:has()` regression** in `static/css/app.css` broke `batches/tests/test_hardening.py`. In browsers without `:has()`,
  the milestone review page never showed the feedback box, so an item could not be returned.
  The page now uses classes instead:
  - `.rv-decide.shows-feedback`: set by the server in `templates/projects/review.html` and by
    `refreshActions()` in `static/js/deliverables.js`.
  - `.rv-panel.opens-on-phone`: set by the server in `templates/projects/_review_doc.html`.
- **Windows-only test failures:** `evaluations/tests/test_batch_nav.py` and `test_form_access.py` read files without
  `encoding="utf-8"`, so they failed under cp1252. Many other tests have the same pattern but happen to read ASCII-safe
  files. When in doubt, run the suite with `PYTHONUTF8=1`.

## Claude's area (Mentor and Head dashboard plan)
These files are new or changed: `apps/dashboard/*`, `apps/core/updates.py`, `apps/projects/hours.py`,
`hour_views.py`, `apps/notifications/reminders.py` and `templates/dashboard/*`.
There are new migrations `projects/0011` and `notifications/0003`.
