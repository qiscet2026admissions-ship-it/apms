# HoD Landing-Page Results Charts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Six result cards on the HoD Sections home. Each banded card has a pie counting Sections per fixed band, with the count on each slice, plus every Section's own figure in its slice's colour.

**Architecture:**
- `viz.pie` turns band counts into SVG slice geometry.
- `apps/dashboard/hod_results.py` computes each Section's figures with a fixed number of queries, using the same scope, permitted Batches and Section order as the tiles.
- `home_context` passes the cards to a template partial. CSS tones carry the light and dark colours.

**Tech Stack:** Django templates, inline SVG, CSS custom properties and container queries, pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-hod-landing-charts-design.md`

## Global Constraints

- **No change of these kinds:** no new dependency, schema, migration or permission.
- **Marks:** released only. A (review, Section) pair counts only when a `ResultRelease` exists for it, and only `SUBMITTED` evaluations are read.
- **Card titles, in order:** "Projects completed", "Milestones completed", "Average marks", "Target TRL reached", "Achievements", "Project types".
- **Band labels:**
  - "All completed" / "Some not completed"
  - "90% or more" / "75–89%" / "Below 75%"
  - "70 or more" / "60–69" / "Below 60"
  - "All projects" / "Half or more" / "Under half"
  - "5 or more" / "1–4" / "None"
- **Empty states:** a no-data slice and legend entry are labelled "None yet", and a card with nothing to count shows "None yet".
- **Band colours:**
  - light: #066fd1, #e8a317, #d63939;
  - dark: #066fd1, #d28e05, #d63939.
- **Type colours, in `Project.ProjectType` order:**
  - light: #257de0, #f47230, #00b894, #f2a600, #ee7fac;
  - dark: #338ced, #e76624, #00a888, #d28e05, #e24d8b.
- **Text inks on fills:**
  - white on #066fd1, #d63939 and light #257de0;
  - #182433 on the others and on dark #338ced.
- **Left out:** no heading, unit labels, legend counts, weak-Section line or divider lines.
- **CSS:** `static/css/app.css` must never contain `:has(`, and the new CSS doesn't use it either.
- **Git:** no commits unless the user asks. Every "Commit" step below is skipped.
- **Tests:** run from `backend` with `.venv/Scripts/python.exe -X utf8 -m pytest <paths> -p no:cacheprovider`.

## Review Focus

- **Section without Batches:** a Section with no permitted Batches shows a grey "–" and a "None yet" slice, never a red 0. Owned by Task 2.
- **Rounding at "All":** 199 of 200 completed must show 99 in the "Some not completed" colour, never a red 100. Owned by Task 2 (`share`).
- **Release per Section:** a Section whose review isn't released shows "–" for marks even when evaluations are submitted. Owned by Task 3.
- **Prime Sections:** students of other branches in a Prime Batch never count in marks or achievements. Owned by Task 3.
- **A wide Year:** 11 Sections in one Year and branch must wrap inside the card on a phone without overflow. Owned by Task 5, by visual check.

---

### Task 1: Pie geometry

**Files:**
- Modify: `backend/apps/dashboard/viz.py`, adding a section "Pies" at the end
- Test: `backend/apps/dashboard/tests/test_hod_results.py` (create)

**Interfaces:**
- Produces:
  - `viz.PieSlice`, a dataclass: `label: str, count: int, tone: str, d: str, x: str, y: str, full: bool`.
  - `viz.pie(parts: list[tuple[str, int, str]], radius: int = 48) -> list[PieSlice]`.
- Geometry:
  - The pie sits in a 100×100 box centred at (50, 50).
  - Slices start at 12 o'clock and run clockwise in the given order. Zero counts are skipped.
  - A lone slice is `full=True` with `d=""` and its label at the centre.
  - Labels sit at 0.6·r when the sweep is over 0.9 rad, otherwise at 0.7·r.
  - Coordinates use 2 decimals.

- [ ] **Step 1: Write the failing tests**

```python
def test_pie_slices_start_at_twelve_and_run_clockwise():
    s = viz.pie([("All completed", 3, "good"), ("Some not completed", 1, "low")])
    assert [x.d for x in s] == [
        "M50 50 L50.00 2.00 A48 48 0 1 1 2.00 50.00 Z",
        "M50 50 L2.00 50.00 A48 48 0 0 1 50.00 2.00 Z",
    ]
    assert [(x.x, x.y) for x in s] == [("70.36", "70.36"), ("29.64", "29.64")]
    assert [(x.label, x.count, x.tone, x.full) for x in s] == [
        ("All completed", 3, "good", False), ("Some not completed", 1, "low", False)]

def test_pie_skips_zero_counts_and_draws_a_lone_slice_as_a_circle():
    (only,) = viz.pie([("A", 0, "good"), ("B", 5, "low")])
    assert (only.full, only.d, only.x, only.y, only.count) == (True, "", "50.00", "50.00", 5)

def test_pie_with_nothing_to_count_is_empty():
    assert viz.pie([("A", 0, "good")]) == []
```

- [ ] **Step 2: Run** `pytest apps/dashboard/tests/test_hod_results.py -k pie`. Expected: FAIL (`viz` has no `pie`).
- [ ] **Step 3: Implement `PieSlice` and `pie` in `viz.py`** using `math.cos` and `math.sin`, with the large-arc flag set when the sweep exceeds π.
- [ ] **Step 4: Run the same command.** Expected: 3 passed.
- [ ] **Step 5: Commit:** skipped (no commits unless asked).

### Task 2: Batch-level measures and card assembly

**Files:**
- Create: `backend/apps/dashboard/hod_results.py`
- Test: `backend/apps/dashboard/tests/test_hod_results.py`

**Interfaces:**
- Consumes: `viz.pie`, `viz.PieSlice`, `hod.SectionTile` from `hod.section_groups(scope, rows)` (`tile.offering`, `tile.numeral`, `tile.batches`), and `hod.batches(scope)` rows (`r.batch.pk`).
- Produces:
  - `share(part: int, whole: int) -> int`: the percentage rounded half-up, but 99 when `part < whole` would round to 100, and 1 when `0 < part` would round to 0.
  - `Value(numeral: str, text: str, tone: str, title: str)`. `text` is "–" when the Section has nothing to count. `title` is `f"{offering}: {text}{unit}"`, or `f"{offering}: none yet"`.
  - `Line(label: str, values: list[Value])`. The label is `f"{roman(year_number)} {branch.code}"`, or `"… Prime"`.
  - `Card(key, title, figure="", legend=[(label, tone)], slices=[PieSlice], lines=[Line], aria="")`, with the property `empty = not slices`.
  - `cards(scope, rows, groups, now=None) -> list[Card]`. It returns `[]` when `rows` is empty. The keys, in order, are `projects`, `milestones`, `marks`, `trl`, `achievements` and `types`. Task 3 fills `marks` and `achievements`; here they return all-`None` values.
- Rules:
  - The tones are `good`, `mid`, `low` and `none`. Two-band cards use `good` and `low`. Types use `t1`–`t5` in `ProjectType` order, and `none` for "Type not set".
  - The legend lists every band. It adds ("None yet", "none") only when some Sections have no value and others do.
  - Aria: `f"{title} by Section: " + ", ".join(f"{label} {count}") + "."`, covering every legend entry including zeros. Types use `f"Project types: {label} {count}, …."`.
  - Figures:
    - projects, milestones and TRL show `f"{share}%"`;
    - marks show a whole number;
    - achievements show the count of distinct achievements;
    - types show the total number of projects.
  - Queries:
    - one for project rows: `Project` filtered by permitted batch ids, with values `batch__offering_id`, `status`, `current_trl` and `project_type`;
    - one count of active `MilestoneDefinition` rows for the semester;
    - one grouped count of APPROVED `MilestoneProgress` rows for active definitions by `project__batch__offering_id`;
    - one TRL-target lookup: the highest-numbered review with `expected_trl` set and status in EVALUATION_OPEN, EVALUATION_CLOSED or COMPLETED.

- [ ] **Step 1: Write the failing tests** (fixtures `run`, `semester`, `master`, `head`, `cse_hod`; helper `_cards(user)` resolving scope, rows and groups as in `home_context`)

```python
def test_share_never_rounds_to_all_or_nothing_falsely():
    assert [hod_results.share(*p) for p in [(199, 200), (1, 400), (0, 5), (5, 5), (1, 2)]] == [99, 1, 0, 100, 50]

def test_projects_completed_counts_each_section(run, semester, master, head, cse_hod):
    _offer(head, semester, master, "I", run["kumar"].faculty)      # a Section with no Batches
    Project.objects.filter(pk=run["b2"].project.pk).update(status=Project.Status.COMPLETED)
    card = _cards(cse_hod)["projects"]
    assert card.figure == "50%"
    assert card.lines == [hod_results.Line("IV CSE", [
        hod_results.Value("I", "–", "none", "IV Year · CSE · Section I: none yet"),
        hod_results.Value("II", "50", "low", "IV Year · CSE · Section II: 50%")])]
    assert card.legend == [("All completed", "good"), ("Some not completed", "low"), ("None yet", "none")]
    assert [(s.label, s.count) for s in card.slices] == [("Some not completed", 1), ("None yet", 1)]
    assert card.aria == "Projects completed by Section: All completed 0, Some not completed 1, None yet 1."

def test_milestones_completed_counts_approved_rows_over_every_milestone(run, cse_hod):
    # approve M1 of Batch 1 only; expected share(1, 2 * active definitions), band "Below 75%" (low)

def test_target_trl_uses_the_latest_opened_review_with_one(run, semester, cse_hod):
    assert _cards(cse_hod)["trl"].empty           # Review 1 is only published
    # Review 1 set to EVALUATION_OPEN with expected_trl=3; Batch 1 project current_trl=3
    # → figure "50%", value "50", tone "mid", legend first entry ("All projects", "good")

def test_project_types_count_each_type_and_the_unset(run, cse_hod):
    # Batch 1 project_type=RESEARCH → slices [("Research", 1, "t2"), ("Type not set", 1, "none")], figure "2", lines []

def test_no_cards_without_permitted_batches(semester, master, head, make_faculty, cse_hod):
    # a CSE Section with a Mentor but no Batches → cards(...) == []
```

- [ ] **Step 2: Run** `pytest apps/dashboard/tests/test_hod_results.py`. Expected: the new tests FAIL (no module `hod_results`).
- [ ] **Step 3: Implement `hod_results.py`**:
  - `share`, the dataclasses and `cards`;
  - the projects, milestones, TRL and types measures;
  - stubs for marks and achievements returning `{}`, so every Section is `None`.
- [ ] **Step 4: Run the same command.** Expected: all passed.
- [ ] **Step 5: Commit:** skipped.

### Task 3: Student-level measures: released marks and achievements

**Files:**
- Modify: `backend/apps/dashboard/hod_results.py`
- Test: `backend/apps/dashboard/tests/test_hod_results.py`

**Interfaces:**
- Consumes:
  - `scope.members_queryset()`: (student id, offering id) pairs for the permitted students.
  - `evaluations.services.student_scores(ev)`, whose `StudentScore` has `.member` and `.scaled`, plus `ev.scale_max`.
  - `results.models.ResultRelease`, `achievements.models.Achievement`, and `Achievement.students.through`.
- **Marks:**
  - Load the released (review, offering) pairs for the semester. For those Batches, load `SUBMITTED` evaluations prefetched exactly as `rankings.services.compute` does: rubric sections and criteria, marks, absences, roster, and Batch members with `enrollment__student__user`. Set `ev.batch` from the loaded Batches, then score.
  - Key `(ev.batch.offering_id, student_id)`: `total += scaled` and `max += ev.scale_max`.
  - A student's percentage is `total / max × 100`. A Section's figure is the mean over its students, rounded half-up. The department figure is the mean over every counted student.
- **Achievements:**
  - Status VERIFIED. Project achievements count via `project__batch_id` in the permitted Batches.
  - Personal achievements count via the through table for permitted students, dated from `semester.activated_at.date()` to `(completed_at or now).date()`.
  - Each Section's figure is its distinct achievement ids, and the department figure is the count of all distinct ids.
  - A Section with permitted Batches but no achievements has 0, shown with the "None" tone `low`.
- Bands:
  - marks: `≥70 good`, `≥60 mid`, otherwise `low`;
  - achievements: `≥5 good`, `≥1 mid`, `0 low`.

- [ ] **Step 1: Write the failing tests** (fixtures `world`, `evaluate_all` and `released` from `apps/results/tests/test_results_rankings.py`, plus `cse_hod`, `prime_world`)

```python
def test_marks_count_only_released_reviews(world, cse_hod):
    evaluate_all(world)
    assert _cards(cse_hod)["marks"].empty
    results.release(world["head"], world["r1"], world["o"])
    rows = [r for b in (world["b1"], world["b2"]) for r in results.batch_results(world["r1"], b)["rows"]]
    expected = _half_up(sum(r["total"] * 10 for r in rows) / len(rows))    # max 10 → ×100/10
    card = _cards(cse_hod)["marks"]
    assert card.figure == str(expected) and card.lines[0].values[-1].text == str(expected)

def test_achievements_count_verified_project_and_dated_personal(run, semester, cse_hod):
    # project achievement on Batch 1 (VERIFIED), personal for a Batch 2 student dated inside the semester (VERIFIED),
    # personal dated before activation, and an unverified one → value "2", figure "2", tone "mid"

def test_prime_section_counts_only_the_hods_own_students(prime_world, ...):
    # a VERIFIED personal achievement of an other-branch student in the Prime Batch does not count for this HoD
```

- [ ] **Step 2: Run** `pytest apps/dashboard/tests/test_hod_results.py`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement `_marks` and `_achievements` in `hod_results.py`**, replacing the stubs.
- [ ] **Step 4: Run** `pytest apps/dashboard/tests/test_hod_results.py apps/results`. Expected: all passed.
- [ ] **Step 5: Commit:** skipped.

### Task 4: Landing page: wiring, template and CSS

**Files:**
- Modify: `backend/apps/dashboard/hod_views.py:128-144`. `home_context` adds `results=hod_results.cards(scope, rows, groups)`.
- Create: `backend/templates/dashboard/_hod_results.html`
- Modify: `backend/templates/dashboard/hod.html`. Include the partial right after `_hod_bar.html`, as `{% if results %}…{% endif %}`.
- Modify: `backend/static/css/dashboard.css`, adding a "Sections home: results" block after the `.hod-key` rules.
- Test: `backend/apps/dashboard/tests/test_hod_results.py`

**Interfaces:**
- Consumes: `Card`, `Line`, `Value`, `PieSlice`.
- Markup:
  - `<section class="hod-results" aria-label="Results by Section"><div class="hod-results-grid">` holds `<article class="card dash-panel hod-result">` elements.
  - Each card has a header with `<h2 class="hod-result-title">` and `<p class="hod-result-figure">`.
  - The pie is an `<svg class="hod-pie" viewBox="0 0 100 100" role="img" aria-label="{{ card.aria }}">`. Each slice is a `path` or `circle` with class `hod-tone-<tone>` and a `<title>`. The counts are `<text>` elements with `aria-hidden="true"`.
  - The legend is `<ul class="hod-legend">`.
  - The figures are `<div class="hod-values">`. Each line holds `.hod-values-label` and `<ul class="hod-values-chips">` of `<li class="hod-chip hod-tone-…" title="…"><span class="hod-chip-name">I</span>96</li>`.
  - An empty card holds `<p class="hod-result-empty">None yet</p>`.
- CSS:
  - `.hod-results` defines `--hod-*` colours and inks, with dark overrides under `[data-bs-theme="dark"]`.
  - `.hod-tone-*` sets `--tone` and `--tone-ink`. Slices are filled with `var(--tone)` and stroked with `var(--dash-surface)` at 1.5.
  - The grid is 1 column by default, 2 from `@container (min-width: 40rem)`, and 3 from `60rem`.
  - The pie is 7rem. Chips are at least 3.25rem wide and wrap.

- [ ] **Step 1: Write the failing tests**

```python
def test_home_shows_the_six_cards_above_the_tiles(client, run, cse_hod):
    html = page(client, cse_hod, roles.HOD).content.decode()
    assert html.index('class="hod-results"') < html.index("hod-years")
    assert re.findall(r'<h2 class="hod-result-title"[^>]*>([^<]+)</h2>', html) == [
        "Projects completed", "Milestones completed", "Average marks", "Target TRL reached", "Achievements", "Project types"]
    assert 'aria-label="Projects completed by Section: All completed 0, Some not completed 1."' in html
    assert html.count('<p class="hod-result-empty">None yet</p>') == 2   # marks and TRL

def test_home_has_no_results_without_batches(client, semester, master, head, make_faculty, cse_hod):
    # Section with a Mentor, no Batches → 'class="hod-results"' not in html, tiles still shown
```

- [ ] **Step 2: Run** `pytest apps/dashboard/tests/test_hod_results.py -k home`. Expected: FAIL.
- [ ] **Step 3: Implement** the context key, the partial, the include and the CSS.
- [ ] **Step 4: Run** `pytest apps/dashboard`. Expected: all passed, including `test_home_queries_do_not_grow`.
- [ ] **Step 5: Commit:** skipped.

### Task 5: Docs, full suite and visual check

**Files:**
- Modify:
  - `analysis/head-of-department-plan.md`: one paragraph on the results cards, saying they use released marks only.
  - `analysis/academic_project_management_role_permission_matrix.md:1069`: add a sentence that the Sections home shows Section figures over the same scope, from released marks only.

- [ ] **Step 1: Update both docs.**
- [ ] **Step 2: Run** `.venv/Scripts/python.exe -X utf8 -m pytest apps tests -p no:cacheprovider` in the background. Expected: no failures beyond the known pre-existing ones.
- [ ] **Step 3: Run** `var/resources-lint/bin/ruff.exe check apps && var/resources-lint/bin/ruff.exe format --check apps`. Expected: clean.
- [ ] **Step 4: Render the HoD home from a copy of the demo database** with `render_hod_home.py`, and screenshot it at 1366 and 390, in light and dark. Expected:
  - six cards, two rows of three on desktop;
  - counts legible on every slice;
  - chips wrapping inside the cards.
  - Also check one line with 11 chips, injected by editing the rendered HTML.
- [ ] **Step 5: Commit:** skipped. Report the results and wait for the user's word on release.
