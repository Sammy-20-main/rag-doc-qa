# Narrative Retrieval & Generation Findings (`docs/FINDINGS.md`)

> Written entirely in our own words with zero passages quoted from private test documents.

## 1. Method

To diagnose failures on narrative/multi-entity prose separately from factual benchmarks, we built a small private evaluation workflow:

1. **Failure classification (`experiments/diagnose_story.py`):** Inspected top-6 retrieved pages per failing dev question (`Q1, Q2, Q3, Q7`) to separate **retrieval failures** (required evidence missing from the top-6 chunks) from **generation failures** (evidence present, yet the LLM misread, omitted, or falsely abstained).
2. **Oracle control:** Fed the generator only the known relevant passages to verify whether errors disappeared once retrieval was fixed. Three dev failures were primarily generation issues (speaker attribution, multi-step synthesis, unwarranted abstention), while the multi-entity comparison question (`Q3`) was primarily a retrieval failure (a short title chunk crowded out later pages).
3. **Dev vs. held-out split:** All design choices used only the 4-question dev set (plus the 20-question factual regression benchmark). An 11-question held-out narrative set (`8` answerable, `3` unanswerable) was evaluated once before fixes (`eval/results_story_before.json`, gitignored) and once after freezing the final configuration (`eval/results_story_after.json`, gitignored), 3 runs per question with an LLM judge at `temperature=0`.
4. **Pre-registered promotion rule & quota control:** Before running the final Q3 comparison test, we froze both the regex trigger and splitter prompt and fixed a decision rule: enable `DECOMPOSE_COMPARISONS` by default in `config.py` only if mean key-fact coverage on Q3 matched or exceeded the non-decomposed baseline **and** false abstentions did not increase. `render.yaml` keeps `DECOMPOSE_COMPARISONS=false` on the public demo to conserve free-tier Groq quota.

## 2. What Was Tried

- **Exp 1 — Chronological ordering + overlap deduplication (`generate.py`):** Sort retrieved chunks by `(source, page, chunk_index)` instead of similarity rank and strip repeated adjacent overlap text.
- **Exp 2 — General narrative prompt rules (`experiments/eval_story_dev.py`):** Four general rules covering part-by-part answers, explicit speaker checks, alternative endings, and fact-vs-inference separation.
- **Exp 3 — Same-page `±1` neighbor expansion vs. `TOP_K=8`:** Add adjacent chunks within a fixed character budget (`experiments/analyze_narrative_retrieval.py`).
- **Exp 4 — Minimum chunk length filter (`MIN_CHUNK_LEN >= 100`):** Drop short chunks so title-only chunks cannot occupy top-6 slots.
- **Comparison-query decomposition (`retrieve.py`):** Frozen 6-pattern regex trigger (bare `"versus"` excluded so factual metric modifiers stay untriggered), one `temperature=0` LLM call returning 2–3 sub-queries (cached per question text in eval), round-robin merge deduplicated by `(source, page, chunk_index)`, capped at `8` chunks, with silent fallback to normal retrieval on any error or `429`.

## 3. What Helped

- **Exp 1 (kept in `generate.py`):** Dev pass count rose **`1/12 → 3/12`** (fixed an unwarranted abstention on `Q7` across 3/3 runs and improved `Q1` and `Q2` by 1 run each) while saving `161–319` chars/query on dev and `192` chars/query on average across the 20-question factual screen with `13/13` recall preserved.
- **Comparison-only decomposition (enabled by default in `config.py`; off in `render.yaml`):**
  - **Factual safety check:** Triggered **`0/20`** times on [eval/questions.json](../eval/questions.json) with **`0/20`** byte differences (`flag off` vs `flag on`).
  - **In-sample dev `Q3` test (one question, `5` runs each, key-fact checks, `1` cached splitter call returning `3` sub-queries, `11` total calls):**
    - Without decomposition (`pages=[16, 10, 6, 13, 5, 14]`): per-run **`2/5, 1/5, 2/5, 2/5, 1/5`** → **`8/25` (`mean=0.32`)**, `0` false abstentions.
    - With decomposition (`pages=[16, 13, 10, 6, 12, 5, 7, 15]`): per-run **`4/5, 4/5, 3/5, 4/5, 3/5`** → **`18/25` (`mean=0.72`)**, `0` false abstentions.
  - **Held-out run (`after` config bundles Exp 1 reading-order/dedupe AND decomposition; `11` questions × `3` runs, `--judge`, `2` cached splitter calls, `68` total calls, `20` RPD remaining): no regressions, no meaningful gain.**
    - Triggered only on **`Q6`** and **`Q7`**.
    - Answerable (`n=8`): `chunk_hit` `6/8 → 6/8`, `page_hit` `6/8 → 6/8`, judge runs `18/24 → 19/24` (`Q7`: `0/3 → 1/3`), `3/3` questions `6/8 → 6/8`.
    - Unanswerable (`n=3`): judge runs `9/9 → 9/9`, `3/3` questions `3/3 → 3/3`.

## 4. What Did Not Help

- **Exp 2 narrative prompt rules (rejected):** Regressed strict judge passes on dev from **`3/12`** (Exp 1) to **`2/12`** (`34/57` key facts, `0/12` false abstentions), dropping details from `Q1` and `Q2` despite gaining one run on `Q7`.
- **`MIN_CHUNK_LEN >= 100` (rejected):** Discarded short tail chunks (`40` chars and `32` chars) holding real factual entries in the benchmark PDFs without recovering the missing comparison pages.
- **`±1` neighbor expansion (not shipped):** Did not recover the missing pages on `Q3`.
- **Earlier factual rejections (for completeness):** `CHUNK_SIZE=1200` (`chunk@6=0.923` vs `1.000`), blanket factual query decomposition (`0` flips, `+283.1 ms/query`), cross-encoder reranker (`chunk@6: 1.000 → 0.846`, `+922.3 ms/query`), and cosine similarity cutoffs (in-domain score overlap on `tune`). See [NUMBERS.md](NUMBERS.md).

## 5. Noise & Methodology Caveats

- **In-sample single-question dev result:** The `Q3` decomposition test is **in-sample, one question, 5 runs each** (at `temperature=0.2`); it **cannot prove a small effect** or generalization to other comparison prompts.
- **Bundled held-out comparison:** The held-out `"after"` configuration bundles **reading-order/dedupe (Exp 1) and comparison decomposition** together, so the run shows **no regressions, no meaningful gain** (`18/24 → 19/24`, `n=8` ans / `n=3` unans, `33` generations) rather than isolating either change.
- **Prior visibility:** Aggregate held-out `"before"` scores were viewed earlier, though individual held-out failures were not used to design any fix or choose parameters.
- **Factual holdout caveat:** On the separate 20-question factual eval, the 4-question `holdout` split was inspected during earlier chunk/top-`k` selection; [eval/questions_unseen.json](../eval/questions_unseen.json) remains reserved as a blank blind-test template.
- **No retroactive factual judge re-run after Exp 1:** The final `eval/results_final.json` (`12/13` answer pass, `6/7` unanswerable pass) predates Exp 1 chronological ordering; Exp 1 was screened on retrieval (`13/13`, `-192` chars/query) and unit-tested.

## 6. Known Limitations

- **Illustrations unread:** Extraction uses `pypdf` text only; facts shown solely inside embedded artwork or diagrams are invisible to retrieval.
- **Speaker attribution with untagged dialogue:** Even under the oracle control, the LLM occasionally swapped speakers on multi-turn dialogue lacking explicit tags.
- **Comparison and indirect queries:** Regex triggers miss comparison-like questions that omit the 6 trigger phrases, and two held-out questions (`Q2`, `Q7`) remained `chunk=False` after retrieval.
- **Public demo config tradeoff:** The public demo has **comparison decomposition disabled** (`DECOMPOSE_COMPARISONS=false` in `render.yaml`) and uses the **synthetic handbook (`RAG_Test_Document.pdf`) only** so visitors do not spend extra Groq calls against the `30/day` demo budget (which also resets when the free host sleeps).
