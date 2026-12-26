# Headline Metrics & Evidence (`docs/NUMBERS.md`)

Every headline number in [README.md](../README.md) traced to its source artifact, sample size, and what it does and does **not** prove.

## 1. Retrieval & End-to-End Evaluation (`eval/questions.json`, frozen)

- **Sample size:** `n = 20` factual questions across 2 PDFs (`10` on a synthetic 5-page campus handbook, `10` on a technical PostgreSQL RLS research paper): `13` answerable / `7` unanswerable; `16` `tune` (`11` ans / `5` unans) / `4` `holdout` (`2` ans / `2` unans).
- **Metric definitions:** `hit_rate@k` requires **ALL** expected pages inside the top-`k`; `chunk_hit@k` requires **ALL** `must_contain` strings across the **union** of the top-`k` chunks; `answer_pass` / `unanswerable_pass` come from an LLM judge at `temperature=0`.

| Metric | Value | Source File | Split / `n` | Proves | Does **Not** Prove |
| --- | --- | --- | --- | --- | --- |
| Baseline `hit_rate@4` / `answer_pass` / `unanswerable_pass` | `0.846` / `9/13` / `6/7` (`7/11`, `4/5` tune; `2/2`, `2/2` holdout) | [eval/results_baseline.json](../eval/results_baseline.json), [eval/results_baseline_v2.json](../eval/results_baseline_v2.json) | `n=20` (`16` tune, `4` holdout) | Baseline performance at `500/100` chunks and `k=4` before tuning | Generalization to larger corpora or multi-document collections |
| Baseline `chunk_hit@4` / `@6` / `@8` / `@30` | `0.462` / `0.692` / `0.769` / `0.846` (`27.5 ms` avg retrieval) | [eval/results_baseline_v2.json](../eval/results_baseline_v2.json) | `n=13` answerable (`11` tune, `2` holdout) | Chunk-level evidence recall ceiling before chunk/header changes | Answer correctness after generation |
| Header/footer stripping (`500/100`) `chunk_hit@1` / `@4` / `@6` | `0.385` / `0.538` / `0.692` (`26.0 ms`) | [eval/results_step2_headers.json](../eval/results_step2_headers.json) | `n=13` answerable | Dropping repeated edge boilerplate improved top-1/top-4 chunk recall with no `@6` regression | Benefit on PDFs without running headers/footers |
| Final `800/160` + headers `chunk_hit@6` / `hit_rate@6` / `@8` | `1.000` (`13/13`) / `0.923` (`12/13`) / `1.000` (`22.6 ms`) | [eval/results_step3_c800.json](../eval/results_step3_c800.json) | `n=13` answerable (`11` tune, `2` holdout) | `800/160` recovered all `must_contain` evidence by `k=6` on these two PDFs | That `800/160` is optimal on arbitrary document layouts or 100+ page books |
| Final `--judge` `answer_pass` / `unanswerable_pass` | `12/13` / `6/7` (`tune`: `10/11`, `4/5`; `holdout`: `2/2`, `2/2`; `24.9 ms` ret, `6,664.1 ms` total) | [eval/results_final.json](../eval/results_final.json) | `n=20` (`16` tune, `4` holdout) | `+3` answer-pass flips (`9/13 -> 12/13`, 0 regressions) on this 20-Q set with `[file, p. X]` citations | Unbiased held-out accuracy (`holdout` has `n=4` and was inspected during selection) |
| Final per-document breakdown | Paper: `chunk@6=7/7`, `page@6=6/7`, `7/7` ans, `2/3` unans; Synthetic: `chunk@6=6/6`, `page@6=6/6`, `5/6` ans, `4/4` unans | [eval/results_final.json](../eval/results_final.json) | Paper `n=10`, Synthetic `n=10` | Improvements held on the harder technical paper, not only the 8-chunk synthetic handbook | Performance on narrative/multi-entity texts or scanned PDFs |

## 2. Rejected Experiments ("What Did Not Work")

| Experiment | Measured Result | Source File | Sample / Scope | Proves | Does **Not** Prove |
| --- | --- | --- | --- | --- | --- |
| `CHUNK_SIZE=1200, OVERLAP=240` | `chunk_hit@6=0.923` (vs `1.000` at `800/160`), `22.0 ms` | [eval/results_step3_c1200.json](../eval/results_step3_c1200.json) | `n=13` answerable | Coarser windows hurt `@6` recall on this set and risk exceeding MiniLM's 256-token limit | That larger chunks never help on long-form prose |
| Query decomposition (Step 4) | `0` flips across all `k`; `avg_retrieval_ms=305.7` (`+283.1 ms` vs `22.6 ms`; `376.0 ms` on tune) + extra Groq call | [eval/results_step4_decompose.json](../eval/results_step4_decompose.json) | `n=20` (`13` answerable) | No gain when single-query retrieval was already saturated (`chunk@6=1.000`) | That decomposition won't help on multi-entity comparison questions |
| Cross-encoder reranker (`ms-marco-MiniLM-L-6-v2`, pool=30) | `chunk@1: 0.385 -> 0.538`, `chunk@5: 0.769 -> 0.846`, **but `chunk@6: 1.000 -> 0.846`, `chunk@8: 1.000 -> 0.923`**, **`+922.3 ms` rerank (`954.7 ms` total)**; terminal stdout logged `+109.6 MB` RSS (`387.1 -> 496.7 MB`, JSON saved `0.0`) | [eval/results_step6_rerank.json](../eval/results_step6_rerank.json), [dev-notes/TASKS.md](dev-notes/TASKS.md) | `n=13` answerable (pool=30) | Slow (`~42x` retrieval) and risky for `512 MB` hosts; hurt `@6` recall here | That reranking cannot boost precision at `k=1..3` on larger noisy corpora |
| Similarity threshold (Step 7) | Tune answerable `[0.4327, 0.7702]` vs unanswerable `[0.5476, 0.7075]`; `thr=0.55` keeps `5/11` ans and blocks `1/5` unans | [eval/results_step3_c800.json](../eval/results_step3_c800.json) via [experiments/analyze_threshold.py](../experiments/analyze_threshold.py) | `n=16` (`tune` split only) | Cosine score cutoffs cannot separate in-domain unanswerable queries from answerable ones | Behavior on completely off-topic / out-of-domain queries |
| Narrative prompt rules (Exp 2) | `2/12` vs Exp 1 `3/12` (`0/12` false abstentions, `34/57` facts) | [dev-notes/TASKS.md](dev-notes/TASKS.md) (private eval JSONs gitignored) | `n=4` dev Qs × `3` runs | Adding blanket narrative rules regressed strict judge passes vs Exp 1 on the dev set | Statistical significance (`n=12` runs is small and noisy) |
| `MIN_CHUNK_LEN >= 100` | Dropped short tail chunks (`40` chars, `32` chars) holding real facts | [dev-notes/TASKS.md](dev-notes/TASKS.md) (`experiments/analyze_narrative_retrieval.py`) | 2 factual PDFs | Hard length filtering can discard factual end-of-page lines | Whether merging tiny tails inside `chunk_text()` would help |

## 3. Runtime, Memory, and CI Metrics

| Metric | Value | Source | Scope / Environment | Proves | Does **Not** Prove |
| --- | --- | --- | --- | --- | --- |
| PyTorch backend (local) | Cold start `17.22 s`, idle RSS `539.8 MB`, peak RSS `571.3 MB`, retrieval `28.9 ms` | [DEPLOYMENT.md](DEPLOYMENT.md) | Windows 11, Python `3.13.13`, `10` mocked `/chat` | PyTorch exceeds `512 MB` free-tier RAM limits | Exact Linux cgroup usage |
| ONNX backend (local) | Model+Chroma load `0.58 s`, idle RSS `219.0 MB` (`-59%`), peak RSS `235.2 MB`, retrieval `26.9 ms` | [DEPLOYMENT.md](DEPLOYMENT.md) | Windows 11, Python `3.13.13`, `20` eval queries | Eliminating `torch` cuts idle RSS by `320.8 MB` | Production concurrency ceiling |
| Torch vs ONNX 20-Q parity | `hit@1=0.462`, `hit@6=0.923`, `chunk@6=1.000`, `0/20` rank/hit diffs, raw float32 max diff `1.51e-07` | [DEPLOYMENT.md](DEPLOYMENT.md), [dev-notes/TASKS.md](dev-notes/TASKS.md) | `n=20` (`eval.py` ALL-pages, fresh indexes) | Quantized/ONNX runtime reproduces retrieval rankings on these 2 PDFs | Parity on arbitrary multilingual or domain-specific corpora |
| Automated test suite (CI) | `46/46` passed in `5.84 s` (security, proxy IP, SQLite budget, backend guard, decomposition, warm-up, URL sync) | [CI run 51974230986](https://github.com/Sammy-20-main/rag-doc-qa/actions/runs/51974230986) | Ubuntu, Python `3.13`, mocked Groq | Core API/security invariants pass without live LLM calls | End-to-end live Groq latency or outage behavior |
| Docker image size | `261,506,907` bytes (`249.4 MiB`), zero `torch` / `sentence_transformers` | [CI run 51974230986](https://github.com/Sammy-20-main/rag-doc-qa/actions/runs/51974230986) | `python:3.13-slim`, `requirements-onnx-lock.txt` (`--require-hashes`) | Lean reproducible container with offline baked ONNX model | Build time on Render Free's build runners |
| Production `CMD` (`PORT=10000`) | Ready iter `3`, `1` uvicorn worker (`0.0.0.0:10000`), `196.2 MiB / 512 MiB`, `OOMKilled=false` | [CI run 51974230986](https://github.com/Sammy-20-main/rag-doc-qa/actions/runs/51974230986) | `--memory=512m --memory-swap=512m --network=none` | Real entrypoint binds dynamic `PORT` and serves `/status` + `/documents` offline | Behavior with 50+ uploaded multi-hundred-page PDFs |
| Warm-up & 5 concurrent mocked `/chat` | Cold start `2,172 ms`, warm-up `239.9 ms`, warmed idle `190.4 MiB`, first `/chat` `157.9 ms`, post-load `245.7 MiB`, kernel `memory.peak` `263,516,160` bytes (`251.3 MiB`), `OOMKilled=false` | [CI run 51974230986](https://github.com/Sammy-20-main/rag-doc-qa/actions/runs/51974230986) | `--memory=512m --memory-swap=512m --network=none` | Fits under half of `512 MiB` during small concurrent bursts with mocked LLM | Peak RAM under sustained traffic or slow live Groq connections |
| `gitleaks` history scan | PASS (`15s`) | [CI run 51974230986](https://github.com/Sammy-20-main/rag-doc-qa/actions/runs/51974230986) | Full `main` history (`gitleaks v8.30.1`) | No detected API keys or secret tokens in committed files | Absence of PII or non-secret text in git history |
| Frontend E2E + axe-core | `8/8` (`layout` + `demo-mode`) + `1/1` (`csp`), `0` axe-core violations, `0` CSP violations | [dev-notes/TASKS.md](dev-notes/TASKS.md) | Playwright + Chromium (`1440x900`, `768x1024`, `375x812`) | Layout lock, contrast, reduced-motion, Google Fonts, and `dist/_headers` CSP pass | Cross-browser Safari/Firefox rendering |

## 4. Pending / Unmeasured Items

- **Live deployment URL & smoke metrics:** `[TODO]` (not yet deployed).
- **Q3 comparison decomposition (10-run raw-answer test):** `[TODO]` (paused at Groq daily quota buffer).
- **Held-out narrative story results (`after` config):** `[TODO]` (paused at Groq daily quota buffer).
- **Blind unseen set (`eval/questions_unseen.json`):** Template only (`10` blank entries); not yet populated.
