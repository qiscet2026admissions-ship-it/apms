# Choosing an algorithm for APMS project idea similarity

**17 December 2026 · Pilot plan finalised · Algorithm selection pending**

Stage 1 ran on 17 December 2026 and stages 2 and 3 on 18 December: the [written comparisons and their results](similarity-pilot/README.md). The local 4B model of stage 2 let vague definitions through on the held-out set, so precision there was 85%. Stage 3 runs every step on free models on OpenRouter, on the fictional cases only. On the development set it gives 100% precision and 97.8% recall for pairs within each set. Held-out set 2 has 30 of its 58 candidate pairs judged, all correctly, and finishes when the free quota resets. When a free model stops answering, a run now moves to the next model in a list; by the user's decision, the models after the first are not tested on their own. Stage 3 is not local: using it on real submissions would send them to OpenRouter, which needs a decision first.

Choose the simplest local method that reliably counts other Batches pursuing the same idea. A false repeat matters most because students see a count without the evidence behind it. A method that flags almost nothing also fails the pilot.

| Provisional target on real submissions | How to read it |
| --- | --- |
| **At least 95% precision** | Of every 100 matches reported, Mentors confirm at least 95. |
| **At least 80% recall** | Of every 100 genuine repeats identified by Mentors, the method finds at least 80. |

These targets measure results across many checks. The similarity score for an individual pair is internal. The [student percentage](project-idea-similarity-plan.md#3-count-distinct-batches) measures the share of eligible Batches with a matching idea.

## What counts as a repeat

Two proposals must address **the same problem for the same intended users with the same main outcome**. Accept a clearly implied user. Different technology, wording or names can still describe the same idea. A common topic or a shared secondary feature is insufficient. Leave doubtful matches out of the count.

| Project A | Project B | Expected judgement |
| --- | --- | --- |
| Guide drivers to a free campus parking spot using cameras. | When a car enters campus, use sensors to route it to an empty bay. | **Same.** The task makes the user clear. |
| Guide drivers to a free parking spot. | Help drivers pay parking fees. | **Different.** Same setting and users, different task. |
| Alert students when a lab PC becomes free so they can use it. | Alert technicians when a lab PC becomes free so they can service it. | **Different.** Nearly identical wording, different users and purpose. |
| Help students find a free lab PC. | Manage lab bookings, cancellations and waiting lists. Also display free PCs. | **Different.** The shared feature is secondary to booking. |
| Guide drivers to a free parking spot. | Monitor parking occupancy to improve campus services. | **Unclear.** The second project's user and intended action are ambiguous. |

## What to compare

Use the [current whole-document workflow](../backend/apps/projects/problem.py) and [submission states](../backend/apps/projects/problem_models.py). For one selected version, compare against **every other eligible Batch in the same APMS semester**, across branches, years of study and venues.

- Require a title, problem description and objectives. Use the abstract and scope as optional context. A title alone is ineligible.
- Take the approved text from the current Project and the pending text from the single awaiting submission via `sent_text()`. Never assemble a new idea from different versions. Exclude the selected Batch, shared drafts, withdrawn or returned proposals and past versions from the comparison pool.
- Judge each version pair separately. If either version matches, count the other Batch once. A matching problem in its approved text and a matching objective only in its proposal give **zero** matches. Two matching versions give **one**. Do not infer matches through a third Batch.
- Keep English project text, labels and derived vectors on the institution's server. Use only authorised examples, remove identifying details for review and keep student text out of logs, external services and the repository. Use fictional text for private preview tests.

## 1. Build the evaluation set

**Start with written examples.** The local backup examined had 972 project records and no complete definitions. The demo database had four complete definitions. These snapshots cannot establish accuracy. As a starting exercise, write 20 original ideas across several branches. Give each six variants covering a paraphrase, a technology change with implied users, different users, a different outcome, secondary overlap and an unclear objective. That gives 120 diagnostic comparisons. Include nearly identical titles, common templates, abbreviations and long descriptions with decisive details near the end.

**Validate on real submissions.** Before scoring, separate projects into a development set and a reserved final set. Keep all versions of a Batch and closely related rewrites together. Use the written cases and development projects to refine the method. Keep the final projects unseen until the method and cutoffs are fixed.

**Review independently.** Two authorised Mentors read the same pairs in random order without scores, predictions or each other's answers. For each pair record the following.

| Pair ID | Same problem? | Same intended users? | Same main outcome? | Overall judgement | Short reason |
| --- | --- | --- | --- | --- | --- |
| Example 01 | Yes | Yes, implied | Yes | Same | Both guide arriving drivers to an empty bay. |

Use **yes / no / unclear** for each question. Three yes answers give **same**. Any definite no gives **different**. Otherwise mark **unclear**. Record initial agreement, discuss disagreements, and preserve unresolved cases as unclear. If Mentors disagree repeatedly on a category, clarify the examples during development before tuning. Keep the final review rule fixed.

**Check for misses.** Start with randomly chosen source projects and review all eligible peers in their evaluation set, including pairs the method never flagged. Reuse each pair judgement across methods. Review in manageable rounds and record the workload. Keep extra hand-picked difficult pairs separate from the representative results. A test filled with obvious repeats can make false matches look rare.

## 2. Compare methods in stages

The technical shortlist below is a recommendation for the pilot. No model has been selected or installed.

| Candidate | What to test | Why include it |
| --- | --- | --- |
| Word and phrase matching | TF–IDF with single words and two-word phrases, compared with cosine similarity. | Establish how far a simple method gets using distinctive wording. |
| [BGE-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) | First choice to trial for meaning. [512 tokens per input](https://huggingface.co/BAAI/bge-small-en-v1.5/blob/main/sentence_bert_config.json), [133 MB weights](https://huggingface.co/BAAI/bge-small-en-v1.5/tree/main). | Test paraphrases and longer descriptions. |
| [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) | Smaller comparison model. Defaults to 256 word pieces per input, with [91 MB weights](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/main). | Check whether a smaller model delivers comparable results on short proposals. |

1. Give every method the same documents. Score the problem description and main objective separately. For the small models, convert each text into a vector and compare corresponding vectors using cosine similarity. Treat both sides equally.
2. Compare the required text alone with a version that adds optional context. Use the original objectives in the context of the problem. The method must infer users and the main goal from the submitted text, without a human summary or Mentor labels as input. Split long sections at sentence boundaries when needed. Test whether a single matching sentence can overwhelm a different main goal.
3. On development examples, try separate minimum scores for the problem and outcome. Require both on the **same pair** with compatible users. A high title score cannot compensate for a failed objective. Test whether the problem score alone distinguishes users by changing only the intended user in a pair. If it fails, evaluate an explicit check of who performs the task and document which cases remain unresolved. Track false matches on differing users and incidental features separately. [Calibrate cutoffs on local examples](https://huggingface.co/BAAI/bge-small-en-v1.5#frequently-asked-questions). A score of 0.95 gives no guarantee of 95% precision.
4. If all three methods miss the development targets, inspect the errors first. For too many false matches, trial a local cross-encoder that reads both texts together to verify likely matches. For missed repeats, widen the first pass and measure which real pairs reach verification. Count every missed pair in the end-to-end result.

## 3. Verify the choice

Among methods meeting both development targets, favour higher precision, then simplicity and cost when results are close. Record the method's version, text preparation, handling of long sections, rule for identifying users, cutoffs and any candidate limits. Freeze these choices before opening the final set.

| Measure | What to report |
| --- | --- |
| Correct and missed matches | For each selected version, score one decision per other eligible Batch. Divide confirmed flags by all flags for precision. Divide confirmed flags by all Mentor-confirmed repeats for recall. An unresolved flag gets no credit. Report uncertain cases separately. |
| Student counts | Compare the displayed count with the manual count on each fully reviewed pool. Report exact agreement, overcounts, undercounts and how often a project with no repeats gets a false match. Check identities too, since a miss and a false match can cancel out. |
| Evidence quality | Show raw totals, the number of distinct projects, Mentor agreement and uncertainty ranges by resampling source Batches. If a denominator is zero, report the metric as unavailable. Flag small samples and unstable results as inconclusive. |
| Performance | On the intended server, measure first-run time, typical and 95th-percentile check time, peak memory and CPU with repeated and concurrent checks. Use a representative semester and a separate simulated load of about 1,000 eligible Batches. Check that other APMS actions remain responsive and matching works offline. |

**Decision.** Recommend a method only if real evidence supports both targets and the measured server cost is acceptable. Report speed and memory for review because no firm limits have been agreed. If the evidence is sparse or the method fails, report the shortfall and collect fresh cases before another final test. Never tune on the final results and reuse them as proof.

Deliver a comparison table, representative mistakes without student details, proposed cutoffs and a recommendation to adopt, revise or defer. The [product plan](project-idea-similarity-plan.md) governs access and presentation. This pilot plan authorises no changes to APMS, dependencies, data storage, permissions or deployment.
