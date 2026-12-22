# APMS project idea similarity

**16 December 2026 · First release agreed · 18 December 2026 · Released at 14:01 IST; the ring display released at 15:54 IST; the paid fallback and Voyage 4 on the demo since 16:38 and live since 21:07** (see [What was built](#what-was-built-18-december-2026))

The [algorithm selection pilot](project-idea-similarity-pilot.md) defines the matching examples, provisional accuracy targets and evaluation method. For the pilot, use the [current whole-document workflow](problem-definition-page-plan.md). The pending version is the document awaiting Mentor review. References below to combining individual pending fields describe the earlier workflow.

Students can check an idea privately before sending it to their Mentor. Once submitted, every current member of the Batch can see how many other Batches in the same semester are trying to solve the same problem for the same users and achieve the same outcome. The Mentor can review the matches and decide whether different approaches justify pursuing both projects.

**Repeated in 3 of 60 other Batches (5%)** means three other Batches have a matching idea. The percentage measures how common the idea is in that semester. It says nothing about who proposed it first, how much text was copied or whether anyone committed misconduct.

## What students see

**Changed on 18 December 2026 by the user's choice:** a finished count is drawn as a ring, with the words beside it. See [What was built](#what-was-built-18-december-2026).

On **Project → Problem**, put an optional **Check similarity** button beside **Send to Mentor**. On a phone, keep both actions together and show the result below them.

```text
[Check similarity]                         [Send to Mentor]

Private preview · Only you can see this check
Repeated in 3 of 60 other Batches (5%)
```

- **Before sending**, allow a check once the title, problem description and objectives are complete. For a single-field change, preview that change with the unchanged fields from the Batch's definition. Clear the preview whenever the student edits the text or leaves the form. Checking never saves a proposal, alerts the Mentor or contributes to another Batch's count.
- **After sending**, show all current Batch members the latest count and percentage for their own submitted idea. Open the proposed view first and allow a switch to the approved idea when both exist. After a decision, refresh against the remaining proposal or current approved definition. Reopening the tab picks up changes from other Batches. Label the shared result separately from any new private preview.
- **Show only the count and percentage.** Use the same calculation as the Mentor, including eligible pending and approved matches. Return no match list, titles, identities, status breakdowns, venue details, reasons or links to students. The existing **Project Titles** report remains unchanged.
- **Keep submission available.** A student can send the idea without checking, while a check is running or after a failure. No result requires a rewrite or changes the Mentor's authority.

## What the Mentor sees

Put **Similar project ideas** on **Project → Problem**, beside **Pending changes** and the existing approval controls. On a phone, place the summary just before the controls and let the Mentor expand the matches without leaving the page.

The following example uses fictional projects. The Mentor can read the first project, can see the second project's published title and has limited access to the third.

```text
Similar project ideas                       [Proposed]  Approved
Repeated in 3 of 60 other Batches (5%)

III CSE A · Batch 07 · Mentor A               Approved · Same venue, Review 1
Campus parking availability
Both help drivers find a vacant space on campus.

II ECE B · Batch 04 · Mentor B               Approved
Parking guidance using sensors

III IT A · Batch 12 · Mentor C               Pending
Contact the Mentor to compare proposals.
```

- **On opening the tab**, check the proposed idea first when changes are pending. Let staff switch to the current approved idea. Each view has its own count and list. With no proposal, show the approved view directly.
- **On changes**, refresh after a proposal, approval, rejection or saved edit. A Mentor can use **Check similarity** on unsaved edits. Label this preview clearly, discard it when the text changes and keep it out of every other Batch's results.
- **On a match**, show even a single clear repeat. Present the shared review venues first, then order by match strength within each group. Keep all clear matches accessible. Show a short reason only where the viewer can read both definitions.
- **On a decision**, keep the existing edit, approve and reject actions. A match reserves no topic, requires no justification and has no effect on submission, marks, ranking or milestones. The check never blocks a decision. A later match appears when staff next open the tab. The first release adds no separate alerts or dashboard.

## How the check works

### 1. Build the ideas to compare

Use the exact APMS semester record, across every year of study, branch, Section and venue. Exclude every version belonging to the Batch under review. Earlier semesters and other academic years are outside the comparison.

| Version | Text used |
| --- | --- |
| Approved | Current saved problem definition, including direct Mentor edits. |
| Proposed | Pending field changes applied to unchanged approved values. A proposal to change only the objectives keeps the current title and description. |
| Unsaved preview | The current student's or Mentor's form, used only for that person's check. |

Each version needs a nonblank **title, problem description and objectives**. Abstract and scope provide optional context. Exclude rejected changes, past versions and unsubmitted drafts from the set of other Batches. Where several edits to one field are pending, the proposed preview must reflect what **Approve all** would actually save. Recalculate after any individual decision.

### 2. Test the problem and the outcome separately

Run the check entirely on the institution's server. The first release targets English project definitions. Keep project text and derived data local. Do not send proposals to the APMS chat provider, an external search engine or a plagiarism service.

**Changed on 18 December 2026 by the user's decision:** the definitions are read by OpenRouter's free models, not on the institution's server. A local model missed the accuracy targets on held-out cases ([pilot](project-idea-similarity-pilot.md)). Asked which route real student definitions may take, the user chose **free models**, accepting that free providers may keep or train on what they receive and that all free models share 1,000 requests a day. The APMS chat provider, search engines and plagiarism services are still not used.

For each eligible pair, compare the following two questions.

| Test | Evidence | What qualifies |
| --- | --- | --- |
| Problem | Description and intended users, with the title, abstract and scope for context | Both projects address the same need for the same users. |
| Outcome | Objectives, interpreted in the context of the problem | Both projects aim to achieve the same result, even with different technologies. |

**Both tests must pass for the same pair of versions.** A strong title match cannot compensate for a different objective. Never combine a problem match from one version with an objective match from another. Leave doubtful pairs out of the count and list.

| Compared with a camera system that helps campus drivers find a vacant space | Expected result |
| --- | --- |
| Sensors guide drivers to free parking bays on campus | Count it. The technology and wording differ but the need and outcome agree. |
| An app lets drivers pay parking fees | Exclude it. Parking is the shared topic, but finding a space and paying a fee are different tasks. |
| A dashboard helps campus planners forecast next year's parking capacity | Exclude it. The intended users and decision differ. |
| “Smart parking” with no description or objectives | Ineligible. A title alone gives too little evidence. |

### 3. Count distinct Batches

For the selected idea, compare against each other Batch's eligible approved and proposed versions. A direct match to either version qualifies that Batch. If both match, count the Batch once and show one row labelled **Approved and pending** in the staff view. Matches between two other Batches never create an indirect match to the selected idea.

**Repetition rate = 100 × distinct matching other Batches ÷ distinct other Batches with at least one eligible idea.**

| Situation | Panel behaviour |
| --- | --- |
| Two approved matches and two pending matches, one Batch in both sets, 60 eligible other Batches | **Repeated in 3 of 60 other Batches (5%)** |
| One match among 500 eligible other Batches | **Repeated in 1 of 500 other Batches (0.2%)**. Keep the row visible to authorised staff. |
| Eligible comparisons but no clear match | **No clear matches among 60 other Batches (0%)** |
| No eligible other Batches | **No other complete ideas to compare yet**. Omit the percentage. |
| Selected version is incomplete | Identify the missing required fields. Omit the rate until complete. |
| Check failed or only some comparisons finished | Show **Check unavailable** or **Checking…**. Offer retry on failure. Never report a partial or failed check as zero. |

The counts use the entire eligible semester, including Batches whose full text the viewer cannot open. A shared venue changes only the order. Use scheduled sessions for the **same review and venue**, respecting schedule visibility. Ignore cancelled sessions and the regular Batch room. If no common scheduled venue is known, order by match strength alone.

## Who can see the results

Apply existing project and historical access rules. The panel grants no new approval powers.

| Viewer | Access |
| --- | --- |
| Current student member of the selected Batch | Own Batch's count and percentage while project access is permitted. Private draft checks only while allowed to propose. Student access ends on leaving the Batch or semester closure. |
| Assigned Mentor, Head of Projects or Admin | Detailed staff panel, subject to existing project access. Previewing an unsaved definition requires existing edit rights. |
| Reviewer, Head of Department or other Section Mentor | No access through that role. |

Verify the selected Batch and viewer on every request. Build a separate student response containing only the aggregate counts, percentage and any necessary display state. Never send individual matches to the student browser, even in hidden markup or a shared cached response. Keep draft checks private to the initiating student and avoid logging draft text.

For the staff panel, check access again for each matched project before returning details to the browser.

| Existing access to the matched version | Details returned |
| --- | --- |
| Can read the matched definition | Batch identity, Mentor, matching status, permitted title, short reason and a link to the authorised view. |
| Can see only the approved title in **Project Titles** | Batch identity, Mentor and matching status. Include that title only when the approved version matches. |
| Cannot read the matched proposal | For a pending-only match, show Batch identity, Mentor and status. Keep the pending title, extracts, explanation and restricted links private. |

Resolve access separately for pending and approved text. An approved title must never stand in for a different pending idea. Keep restricted text out of client responses, hidden markup, shared caches and logs. Recheck permissions after reassignment.

## What was built (18 December 2026)

Released on 18 December 2026 at 14:01 IST. It runs wherever the server has an OpenRouter key.

**Method.** The pilot's stage 3: a specificity check (a vague text never matches), three short lines (users, need, outcome), embeddings of five texts, a candidate cutoff on their mean similarity, and a judge that must answer yes to the same problem, the same users and the same outcome. Chat requests go to `nvidia/nemotron-3.5-super-vl:free`, then `google/gemma-4-31b-it:free`, then `z-ai/glm-5.3:free`, moving on when one stops.

**A fallback once the free day is over (changed on 18 December 2026, when the user asked for one).**
- When the day's 1,000 free requests run out, every free model waits for the 05:30 reset and the chat requests go to the paid `nvidia/nemotron-3.5-super-vl`. It is sent only to Crusoe, which runs it at full precision (bf16), so its answers stay close to the tested free model's. A request costs about $0.0002.
- Embeddings now come from the paid `mongodb/voyage-4`, with a candidate cutoff of 0.68: about 5 cents to embed a semester. The tested `nvidia/nemotron-3.5-embed-8b:free` (cutoff 0.42) stopped with the free day, has no paid version, and its vectors cannot be mixed with another model's.
- Voyage 4 passed the pilot's candidate test. Cross-validated on development, it kept 90 of 90 repeats and passed 364 of 21,945 pairs (the 8B: 88 of 90, 354). On held-out set 2, with the cutoff fixed beforehand, it kept 30 of 30 repeats. The paid `nvidia/nemotron-3.5-embed-1b` failed: it passed 15,573 pairs.
- The judge's answers on the 64 pairs that only Voyage 4 passes are checked after the free reset on 19 December (`analysis/similarity-pilot/README.md`).
- Paid requests are charged to the OpenRouter account's credit: $0.63 was left on 18 December, shared with the account's other keys. With no credit, a paid request is refused and the check tries again an hour later. Listing no paid model in `APMS_SIMILARITY_MODELS` brings back the pause until 05:30.

**Counting.** As agreed above. Two Batches with identical text match without asking the model. Pairs the model cannot judge after three tries stay out of the count. A result shows only once every other idea of the semester has been read and every close pair with the selected idea is judged; until then it says **Checking…** and how many ideas are read.

**Display (changed on 18 December 2026, the user's choice of three drawn versions).** A finished count is drawn as a ring that fills with the share of other Batches. The count sits inside the ring, and the words go beside it.
- The words read **3 of 60 other Batches have this idea**, or **No clear matches among 60 other Batches**.
- The percentage, with the rounding rules above, moves into the ring's label, for hover and screen readers.
- A single match still shows as a sliver, and every other state stays in words.
- Each staff row gets a status dot: green for Approved, an amber ring for Pending, half and half for both.
- A private check shows the same ring, smaller.

**Speed.** A background thread inside the web process sends one request every 3.5 seconds. Private checks go first, then ideas someone has just opened, then the rest of the semester. Pages never wait for it.
- Each idea takes two requests to read once, and each close pair one more.
- A semester of about 1,000 Batches therefore needs a few thousand requests for its first reading: about four hours at this pace. The free quota covers 1,000 a day and the paid model the rest, about $1.
- After that, a new or changed idea takes a few requests.
- Panels say **Checking…** with the time it resumes only when the account itself stops, such as when the credit runs out.

**Decisions taken while building.**
- The panel sits under the document, next to the decision bar, on every screen size; on phones that is just before the controls. The narrow outline column stays as it is.
- The matching Batches open on request ("Show the 3 Batches").
- A private check shows its count in the bar, under the buttons, for students and staff alike. The staff list covers stored versions only.
- Check similarity reads the Batch's draft (members), the Mentor's direct edit of the definition, or the Mentor's edits to a waiting version.
- A complete text that is too general gets **Too general to compare**, with no rate.
- The short reason is the matched idea's need and users, as the model wrote them. It is shown only to a viewer who can read that definition.
- A waiting version is readable by its own Batch's Mentor and by Admin, as on the Problem tab. The Head of Projects sees an approved title, never a pending one.
- The panel appears only while the semester is open: configuration or active, and the year not archived.
- With no network or no key, the check pauses and says **Check unavailable** with the time it tries again. Submission, approval and every other page are unaffected.
- The reading thread assumes the single waitress process the live server runs.

**Code.** All under `backend/apps/projects/`:
- `similarity_method.py`: the pilot's prompts and rules, word for word.
- `similarity_client.py`: OpenRouter requests, with the paid fallback once the free day is over.
- `similarity_models.py` with migration `0014_similarity`: stored readings and judged pairs.
- `similarity.py`: versions, counting and private checks.
- `similarity_worker.py`: the reading thread.
- `similarity_panel.py` and `similarity_views.py`: what each viewer gets.
- `policies.py`: `project.similar_ideas` and `project.similarity_count`.
- Templates `_similar.html`, `_similar_check.html` and `_similar_ring.html`, script `static/js/similar.js`.
- `config/settings/prod.py`: the check is on whenever a key is present.

Tests: `apps/projects/tests/test_similarity*.py`. The browser check is `var/test_similar_visual.py` (gitignored).

**How it was released** (18 December 2026, at the user's "release now"):
1. Migration `projects.0014_similarity` applied.
2. The OpenRouter key put in `backend/var/openrouter.key`. Git ignores that path, and only SYSTEM, Administrators and the server's own user can read the file.
3. Static files collected and the service restarted.

Production turns the check on whenever a key is present, so the service's own settings were not touched. `APMS_SIMILARITY_ENABLED=false` still turns it off. The demo server stayed off at first, because it would share the free quota; since 18 December it runs the check too (below).

At release, 10 of the semester's 969 Batches had a complete idea. Their first reading needs minutes, not days. It starts when someone opens a Problem tab, once the daily quota resets at 05:30.

The same restart also released the HoD pages rework, by the user's choice; no live user held the HoD role.

**The paid fallback** (18 December 2026, at the user's "restart live and demo"):
- The demo database was rebuilt at 16:36 with two repeats of Batch 1's idea in IV CSE Section IV; a backup is in `backend/var/demo-backup-20261218-1636.sqlite3`. The demo has run the check since 16:38 (`demo-start.bat`).
- Its first reading took about 75 seconds, on the paid model, since the free day was used up. Batch 1's Problem tab shows *2 of 5 other Batches have this idea*, checked at laptop and phone widths.
- The first live restart's Windows prompt was cancelled at 16:46. After the user's "restart", live restarted at 21:07:43 IST. No migration or static file was involved; the only other file changed since 15:54 was a design document in `docs/`.
- Checks: a new process; `/healthz/` 200 with database ok; the login page still uses `css/app.cf84efe633a0.css`, which nginx serves; a new `apms` connection at 21:07:52. With the server's settings, the chain ends with the paid Nemotron at Crusoe and the embedder is Voyage 4.
- Nothing had been read on live (10 complete ideas waiting, no vectors), so the embedder switch needed no re-embedding. Reading starts when someone opens a Problem tab, without waiting for 05:30.

## Proposed implementation and verification

The product decisions above are agreed. Model choice, numerical cutoffs, performance limits and any storage changes remain open until the pilot. No implementation, dependency, schema or permission change is authorised by this plan.

1. **Validate local matching.** Ask Mentors to label English example pairs for the problem, intended users and outcome separately. Include renamed ideas, different technologies, similar titles with different purposes, generic objectives and genuinely uncertain cases. Reserve a separate set of projects for evaluation.
2. **Measure accuracy and cost.** Compare a simple wording baseline with a small local model that converts text into numerical vectors called embeddings. Compute cosine similarity separately for problem and objective vectors. Test how well context distinguishes different users. Tune separate cutoffs on the development examples. A clear match requires both cutoffs and compatible users. Keep these scores internal. Use authorised evidence for reasons and never generate an explanation from hidden text.
3. **Review pilot results before adopting a model.** Report how many flagged pairs Mentors confirm, how many genuine repeats the check misses and where the displayed Batch counts disagree with manual counts. Measure time and memory on the intended server with a representative semester. Review false positives and missed paraphrases. Agree on acceptable results and obtain approval for any new dependencies, storage, permissions or architecture before implementation.
4. **Integrate with the existing project workflow.** Keep comparison and counting in the projects service layer. Reuse the current proposal, approval and access checks. Compare one selected idea against the semester, avoiding a full comparison of every pair on each page load. Test reuse of local vectors for unchanged submitted text and refresh them after edits or model changes. Keep student previews out of shared storage. Keep submission and approval available while the panel loads.
5. **Verify before release.** Exercise the cases below with controlled data. Review the desktop and mobile workflows with students and Mentors before rollout.

| Acceptance area | Checks |
| --- | --- |
| Meaning | A paraphrase with a new technology matches. A shared title, tool or domain alone fails. Conflicting intended users or objectives fail. |
| Version handling | Initial proposal, changed objectives, competing edits to one field, individual decisions, **Approve all**, rejection and direct edits yield the expected definitions. A preview changes no stored data. |
| Private student preview | Check a complete draft and a single-field change. A teammate and Mentor see neither preview. Editing clears the result. Another Batch's counts stay unchanged. Slow or failed checks never block **Send to Mentor**. |
| Shared student result | After submission, every current member sees the same count and percentage as the Mentor for the same version. Check both views, zero matches, approvals, rejection and later submissions by other Batches. Inspect student responses for match details and identifiers. Deny direct requests for the staff list or another Batch's result. Retest after a student transfer and semester closure. |
| Counts | Verify the examples above, self-exclusion, cross-branch matches, semester boundaries, both statuses for one Batch and zero eligible peers. Confirm that only direct matches count. |
| Venue | Publishing, moving or cancelling a review session changes order as appropriate without changing the count. Sharing a Batch room alone has no effect. |
| Access | Test allowed and denied roles, direct requests, restricted pending proposals, visible approved titles, Mentor reassignment and closed semesters. Inspect returned data for leaks. Verify checks work with outbound network access disabled. |
| Workflow | Test the proposed and approved views, manual preview, long lists, narrow screens, keyboard use, a slow check and model failure. Confirm that approvals, notifications, marks and rankings retain their existing behaviour. |

## Existing APMS references

- [Business rules BR-78 through BR-84](academic_project_management_business_rules.md#13-problem-statement-rules) keep the Mentor responsible for problem approval and venue-level uniqueness.
- [Definition fields](../backend/apps/projects/forms.py), [project and change records](../backend/apps/projects/models.py) and [proposal decisions](../backend/apps/projects/services.py) determine which text to compare.
- [Project access](../backend/apps/projects/policies.py), [Project Titles](../backend/apps/reports/views.py) and [review scheduling](../backend/apps/reviews/models.py) determine which details can be displayed.
- The [Problem tab](../backend/templates/projects/detail.html) already contains the proposal and decision controls.

Report and milestone text, source code, external publications and past semesters are outside the first release. The feature makes no finding of plagiarism.
