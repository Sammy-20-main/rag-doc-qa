# TASKS.md

## Done
- [2026-12-22] Created Milestone 1 CLI files (`config.py`, `ingest.py`, `retrieve.py`, `generate.py`, `cli.py`, `.env.example`, `.gitignore`, `requirements.txt`), each under 80 lines with WHY comments.
- [2026-12-22] Set up Python virtual environment (`venv/`) and installed dependencies.
- [2026-12-22] Smoke-tested `py_compile`, `cli.py --help`, ChromaDB `cosine` distance metric, idempotent double `upsert()`, and `chunk_text()`.
- [2026-12-23] Created `PROJECT_CONTEXT.md` and `TASKS.md` to track context, lessons learned, and progress across sessions.
- [2026-12-23] Fixed deprecated Groq model in `config.py` (`LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")`) and documented the optional override in `.env.example` (fallback: `qwen/qwen3.6-27b`).
- [2026-12-23] Verified Milestone 1 end-to-end with `python cli.py ask` on `data/RAG_Test_Document.pdf` (12 chunks in ChromaDB, `cosine`). Retrieved top-4 chunks and got a grounded, page-cited answer from `openai/gpt-oss-120b`.
- [2026-12-23] Fixed mid-word chunk-start bug in `ingest.py` (`chunk_text()` now snaps overlap start forward to a word boundary) and added `list_documents()` helper.
- [2026-12-23] Added `--verbose` flag to `cli.py ask` to print full retrieved chunk text.
- [2026-12-23] Built Milestone 2 FastAPI backend (`schemas.py`, `app.py`) with startup model pre-loading via `lifespan`, plain `def` handlers for blocking work, env-driven `ALLOWED_ORIGINS` CORS, 20 MB upload cap (`413`), Pydantic models, and `SourceChunk.text` in `/chat`.
- [2026-12-23] Installed `fastapi` and `python-multipart` into `venv/` and updated `requirements.txt` and `.env.example`.
- [2026-12-23] Verified all FastAPI endpoints (`/docs`, `GET /documents`, `POST /upload` valid/non-PDF/oversized, `POST /chat` missing/blank/valid) and `chunk_text()` word boundaries.
- [2026-12-24] Added document scoping: optional `file` filter in `ChatRequest` / `retrieve_chunks()` (ChromaDB `where={"source": file}`, `404` for unknown files), `DELETE /documents/{file}`, `--file` option in `cli.py ask`.
- [2026-12-24] Resolved stale-chunks-on-re-upload issue: `ingest_pdf()` computes embeddings **before** deleting old chunks and immediately calling `upsert()`.
- [2026-12-25] **Milestone 3 — Retrieval Quality (eval-driven, `eval/questions.json` frozen at 20 Qs: 13 ans / 7 unans; 16 tune / 4 holdout):**
  - Removed `"[3.12, 3.83]"` from Q13's `must_contain` because the question does not ask for the confidence interval; validated 0 missing strings across all 23 terms. Verified Q9 and Q12 restatements in retrieved chunks (`p.1`, `p.8–9`).
  - **Baseline (`results_baseline.json` / `results_baseline_v2.json`, 500/100, k=4):** All `chunk@4=0.462`, `chunk@6=0.692`, `chunk@8=0.769`, `chunk@30=0.846` | Tune `answer_pass=7/11`, `unanswerable_pass=4/5` | Holdout `answer_pass=2/2`, `unanswerable_pass=2/2` | `ret_ms=27.5`.
  - **Step 1 (`TOP_K` sweep 4, 5, 6, 8):** `k=4->5` flipped `Q2, Q5, Q10` (`chunk F->T`) and `Q12(holdout)` (`page F->T`); `5->6` flipped `Q11` (`page F->T`); `6->8` flipped `Q9` (`chunk F->T`). **Kept `TOP_K=6`** (env-overridable in `config.py`).
  - **Step 2 (Strip repeated headers/footers in `ingest.py`):** Removed 2 running headers from `RAG_Test_Document.pdf` (`12->11` chunks; `RLS` unchanged at `127`). Flipped `Q2` `F->T` at `k=1, 3, 4` (`chunk@1: 0.308->0.385`, `chunk@4: 0.462->0.538`); `Q5` dipped at `k=5` only (`0` flips at `k=6, 8, 20, 30`). **Kept.**
  - **Step 3 (Chunk-size sweep 500/100, 800/160, 1200/240):**
    - `500/100` (11/127 chunks): `chunk@6=0.692`, `chunk@8=0.769`, `ret_ms=26.0`
    - `800/160` (8/83 chunks): **`chunk@6=1.000` (13/13), `chunk@8=1.000`, `page@8=1.000`**, `ret_ms=22.6` (`Q9, Q11, Q12, Q15` flipped `F->T` at `k=6`!)
    - `1200/240` (5/58 chunks): `chunk@4=0.923`, `chunk@6=0.923`, `ret_ms=22.0` — rejected because `1200` chars risks exceeding `all-MiniLM-L6-v2`'s 256-token window and collapses the 5-page test PDF to 5 chunks.
    - **Kept `CHUNK_SIZE=800, CHUNK_OVERLAP=160`** (env-overridable in `config.py`; both PDFs re-ingested).
  - **Step 4 (Query decomposition, `temp=0` — NEGATIVE RESULT, NOT SHIPPED):** Correctly split Q5 (3), Q6 (3), Q15 (2), but produced **0 flips across all `k`** while adding **+283 ms avg latency (`22.6 -> 305.7 ms`)** plus extra Groq calls.
  - **Step 6 (Cross-encoder reranker `ms-marco-MiniLM-L-6-v2`, pool=30 — NOT SHIPPED):** Boosted small `k` (`@1: 0.385->0.538`, `@5: 0.769->0.846`), **but regressed `chunk@6` (`1.000->0.846`) and `chunk@8` (`1.000->0.923`)**, added **+922.3 ms/query (`42x` slower)**, and **+109.6 MB RSS (`387.1 -> 496.7 MB`, risky on Render's 512 MB free tier)**.
  - **Step 7 (Similarity threshold on `tune` split only — NEGATIVE RESULT, NOT SHIPPED):** `tune` answerable `[0.4327..0.7702]` vs unanswerable `[0.5476..0.7075]`. Lowest unanswerable exceeds 6/11 answerable; `thr=0.55` blocks only `1/5` unanswerable while dropping `6/11` answerable.
  - **Steps 5 & 8 (Prompt hardening + file/page-only citations in `generate.py`):** Enforced exact entity/version match, verbatim numeric quotes, and `[file.pdf, p. X]` format (verified `0` occurrences of `"Chunk "` in final output). **Kept.**
  - **Final full `--judge` eval (`eval/results_final.json`, k=6):**
    - **All (20):** `chunk@6=1.000`, `answer_pass=12/13` (up from `9/13`, **+3 flips: Q2, Q11, Q15**, 0 regressions), `unanswerable_pass=6/7`, `avg_retrieval_ms=24.9 ms`
    - **Tune (16):** `chunk@6=1.000`, `answer_pass=10/11` (up from `7/11`), `unanswerable_pass=4/5`
    - **Holdout (4):** `chunk@6=1.000`, `page@1=1.000`, `answer_pass=2/2`, `unanswerable_pass=2/2`

- [2026-12-25] **Milestone 4 — Pass 1 (Functional React frontend in `frontend/`, plain token theme):**
  - Pinned exact versions (`react@19.3.1`, `react-dom@19.3.1`, `react-markdown@10.1.0`, `vite@8.4.6`, `@vitejs/plugin-react@6.4.0`), `0` vulnerabilities, zero API keys in `frontend/`.
  - Built `api.js` (reads `VITE_API_URL`, XHR upload progress + indexing phase, friendly `400/404/413/422/503` + network errors), tolerant `utils/citations.js` (`[file.pdf, p. 3]`, fullwidth `【...】`, `[p. 3]`, plain-text fallback), `Sidebar`, `UploadZone`, `DocumentList` (inline delete confirm, scope radio), `ChatPanel` (generic starter prompts), `MessageBubble` (`react-markdown` + clickable citation chips), `SourcesTray` (similarity meter + scroll highlight), `ChatInput`, and CSS tokens in `styles/tokens.css`.
  - Verified `vite build` (277 ms), `citations.js` unit tests (all passed), and `react-markdown` `#cite-` button rendering. Browser visual testing pending user check before Pass 2.

- [2026-12-26] **Milestone 4 — Pass 2 (Zine-Pop Maximalist skin in `frontend/`):**
  - Updated `index.html` (Google Fonts: `Bricolage Grotesque`, `Atkinson Hyperlegible`, `JetBrains Mono`), `styles/tokens.css`, `main.jsx`, and mounted pure decorative components (`NoiseOverlay.jsx`, `MarqueeTicker.jsx`, `StickerBadge.jsx` — all `aria-hidden="true"`) in `App.jsx` with zero logic changes.
  - Added `styles/maximal.css`: static tiled SVG speckle grain (no live `feTurbulence`, no animation), halftone dots + diagonal stripe sidebar, oversized rotated `01` numeral, marquee ticker (pauses on hover, stops on reduced-motion), ticket-stub source cards with colorful similarity meter, citation sticker badges, calm solid `.chat-composer`, and solid cream `#fffdf4` reading surfaces.
  - Verified all 21 text/background pairs >= `4.5:1` (`6.68:1` to `18.91:1`, 0 failures) and `vite build` succeeded (`1.10s`).

- [2026-12-26] **Milestone 4 — Full Playwright + axe-core verification (Pass 1 + Pass 2):**
  - Added pinned devDependencies `@playwright/test@1.66.1` and `@axe-core/playwright@4.14.1` (not runtime deps). Re-runnable with one command: `cd frontend; npm run test:e2e` (`e2e/layout.spec.js`), plus `e2e/real-backend.spec.js` against live `uvicorn`.
  - **6/6 tests passed** across `1440x900`, `768x1024`, and `375x812`: exact viewport lock (`scrollHeight === innerHeight`, `scrollWidth <= innerWidth`, single `chat-scroll` region, `composerBottom === innerHeight`), independent `.doc-list` scroll (`uploadMovedPx: 0`), newest answer top visible, internal `.source-text` scroll (`180px`), mobile drawer (button/Escape/backdrop), citation chip highlight, all 3 Google Fonts loaded (`Bricolage Grotesque`, `Atkinson Hyperlegible`, `JetBrains Mono`), `prefers-reduced-motion: reduce` stops marquee & entrances, visible Tab focus rings, and **0 `axe-core` violations** across empty, answer+tray, and mobile drawer states.
  - **Fixes from visual + E2E audit:** moved static SVG grain behind `.chat-inner` so zero speckles cross solid cream reading cards; single-line `375px` header buttons; shadow breathing room on `.doc-list` and below rotated `01` numeral; `line-height: 1.72` for rotated citation chips; fixed `Escape` cancel in `DocumentList.jsx` via `window` listener while `confirmFile` is set; added `tabIndex={0}` on `.source-text` in `SourcesTray.jsx` to clear `scrollable-region-focusable`. (`api.js` and `citations.js` untouched.)
  - **Real backend test passed** (`Only PDF files are supported.` on `.txt`, temp PDF upload + scoped chat answering `INR 5 per book per day` + `Escape` cancel + delete resetting scope + friendly network error banner).
  - Screenshots saved in `frontend/e2e/screenshots/`.

- [2026-12-26] **Story PDF diagnosis (Task B, no settings changed — `experiments/diagnose_story.py`):**
  - Added `eval/story_debug.json` and `eval/story_questions.json` to `.gitignore` before creating them (copyrighted booklet); confirmed both and `data/short story for rag system.pdf` are ignored by git.
  - **Q1 (Wolf's deception):** Retrieved `p.5` (rank 1) and full unscrambled `p.6` dialogue (ranks 2–3). **Oracle control STILL reversed the speaker** on the flowers line → **GENERATION failure**.
  - **Q2 (Magic mirror):** Retrieved `p.9, p.12, p.13, p.9, p.10, p.13` (full `p.12` mirror revelation at rank 2). **Oracle control traced all 5 steps accurately** → **GENERATION failure** (missed/merged event synthesis in original transcript, not retrieval).
  - **Q3 (Compare Wolf & Queen):** Retrieved `[5, 6, 10, 13, 14, 16]` — **missed `p.7` (alt ending), `p.11` (warning), and `p.12` (disguised apple seller)** (`p.16` title chunk took rank 1). **Oracle control fixed the comparison** (except repeating Q1's speaker reversal on `p.6`) → **RETRIEVAL failure** (primary, plus minor generation speaker error).
  - **Q7 (Huntsman's proof & discovery):** Retrieved `[10, 12, 13, 11, 13, 9]` (full `p.12` mirror revelation at rank 2). **Oracle control abstained only on proof and cited `p.12` for survival** → **GENERATION failure** (false abstention).

- [2026-12-26] **Story held-out baseline (`eval/results_story_before.json`, no settings changed, `66` Groq calls):**
  - Answerable (`8`): `chunk@6=6/8`, `page@6=6/8`, judge `18/24` (`6/8` scored `3/3`). Unanswerable (`3`): judge `9/9` (`3/3` scored `3/3`).
  - Verified `0` missing/`4+` `must_contain` strings; visually inspected PDF pages `6, 10, 11, 12, 13, 16` confirming no dwarf names, poison ingredients, or elapsed days in text or images.
- [2026-12-26] **Narrative-fix local experiments (0 API calls — `experiments/analyze_narrative_retrieval.py`):**
  - **Hit Groq daily cap on `openai/gpt-oss-120b` (`RPD Limit: 100, Used: 100`, reset ~14m24s)** during story dev baseline (`18` calls used: Q1 `0/3`, Q2 `1/3`, Q3 `0/2`). No production files modified yet so `main` stays verified.
  - **Exp 1 (order by `(source, page, chunk_index)` + trim overlap):** Saved `-319` chars (Q1), `-289` chars (Q2), `-161` chars (Q7), `0` lost pages — ready to benchmark once RPD resets.
  - **Exp 3 (`±1` neighbours vs `TOP_K=8`):** Neither fixed Q3 (`miss=[7, 11, 12]`). `±1` neighbours stayed far leaner than `k=8` (`Q2: 3273 vs 3967`, `Q3: 3541 vs 4131`, `Q7: 4066 vs 4154` chars) and added `p.6 c0` on Q3 plus `p.12 c1` on Q2/Q7.
  - **Exp 4 (`MIN_CHUNK_LEN >= 100`) — REJECTED:** Drops real short tail chunks containing facts (`RAG_Test_Document.pdf` p.3 `40 chars`: shared-suite hostel fee; `RLS` p.4 `32 chars`: order count), and still leaves Q3 missing `[7, 11, 12]`. Better fix would be merging tiny tails inside `chunk_text()`.

- [2026-12-26] **Repo hygiene + Groq rate-limit audit + Exp 1 (Option 1, stayed on `openai/gpt-oss-120b`):**
  - Added `eval/RAG_Story_Evaluation_Report.md` and `eval/results_story_*.json` to `.gitignore`; confirmed all 7 story/copyrighted files ignored via `git check-ignore -v`. Verified zero hard-coded story passages in `experiments/*.py` (single-word keyword checks only in `diagnose_story.py`).
  - **Live Groq rate-limit headers (`openai/gpt-oss-120b`, org-level rolling window):** `limit-requests=100` (RPD), `limit-tokens=8000` (TPM), `remaining-requests=30` after Exp 1 (stopped respecting the ≥10-call safety buffer). Reset reported as rolling ~24h window (`reset-requests=11h16m48s`).
  - **Dev baseline complete (`Q1, Q2, Q3, Q7 × 3`, `8` new calls + `18` prior = `26` total):** `Q1: 0/3`, `Q2: 1/3`, `Q3: 0/3`, `Q7: 0/3` → **`1/12`**.
  - **Zero-API Q3 per-character sub-queries (`experiments/test_q3_subqueries.py`):** Wolf sub-query `[6, 5, 6, 7, 14, 16]`, Queen sub-query `[12, 10, 11, 13, 11, 12]` → merged `k=6` `[6, 12, 5, 10, 6, 11]` (recovered `p.11, p.12`; `k=8` hit ALL `[5, 6, 7, 10, 11, 12, 13]`). Strong candidate for comparison-only decomposition (+1 LLM call/query).
  - **Zero-API 20-Q retrieval screen (`experiments/screen_retrieval.py`, 13 answerable, `k=6`):** Base `13/13` (`3984 chars`), **Exp 1 `13/13` (`3792 chars`, `-192 chars/query`)**, Exp 3 `±1` neighbours `13/13` (`3944 chars`).
  - **Exp 1 — Order `(source, page, chunk_index)` + trim overlap (`24` calls, `avg_gen_ms=7785.9`, `avg_prompt_est_tokens=1103`):** **`1/12 → 3/12`** — `Q1: 0/3 → 1/3`, `Q2: 1/3 → 2/3`, `Q3: 0/3 → 0/3` (still retrieval-limited), `Q7: 0/3 → 0/3` (**fixed `p.12` mirror revelation + missing proof in 3/3 runs**; only failed strict judge for omitting `p.13` wedding sighting). **Kept in `generate.py`.**
  - **Honest caveat:** Held-out `"before"` scores (`eval/results_story_before.json`) were seen earlier, but were NOT used for any experiment design or selection decision.

- [2026-12-26] **Security & demo-hardening pass (0 real Groq calls — all mocked):**
  - **Backend (`security.py`, `app.py`, `config.py`, `schemas.py`, `.env.example`):**
    - Constant-time `X-API-Key` auth (`hmac.compare_digest`) on `POST /upload` and `DELETE /documents/{file}`. Fails closed with `403` when `ADMIN_API_KEY` is unset or `DEMO_MODE=true`; `401` on missing/wrong key. `POST /chat`, `GET /documents`, and new `GET /status` (`{uploads_enabled, daily_remaining, demo_mode}`) stay public.
    - Thread-safe sliding-window `ChatRateLimiter` on `POST /chat`: per-IP (`10/min`, `40/day`) and global daily budget (`60/day`, env-configurable) returning `429` JSON + `Retry-After`. Groq `RateLimitError` maps to friendly `429` (no stack trace); unhandled errors return generic `500`/`503`.
    - PDF validation: `%PDF` magic bytes, `MAX_PDF_PAGES=100`, `MAX_EXTRACTED_CHARS=300000`, `MAX_CHUNKS_PER_FILE=500`, `MAX_DOCUMENTS=10`, `MAX_TOTAL_STORAGE_MB=50`, strict filename sanitization rejecting `/`, `\`, `..`, null bytes, and non-`.pdf`.
    - Safe logging middleware (never logs `Authorization`, `X-API-Key`, or secrets); CORS strips `*` wildcard and exposes `Retry-After`.
  - **Frontend (`api.js`, `App.jsx`, `Sidebar.jsx`, `DocumentList.jsx`, `UploadZone.jsx` — zero restyling):** loads `/status`, hides upload/delete and shows `"Read-only demo"` + remaining quota when disabled, displays friendly `429` + `Retry-After` seconds, and adds an optional password input for `X-API-Key` kept strictly in React state (never `localStorage`/`sessionStorage`).
  - **Verification:** `pytest tests/test_security.py` **`15/15` passed**; Playwright `npm run test:e2e` (`layout.spec.js` + `demo-mode.spec.js`) **`7/7` passed** (`0` `axe-core` violations); `vite build` (`1.43s`).
  - **Audits:** `npm audit` → **`0 vulnerabilities`**. `pip-audit` → `21` reported rows across `3` packages (duplicates across advisory DBs): `chromadb 1.5.9` (`PYSEC-2026-311`, `3813–3815`, no fix version listed), `orjson 3.13.0` (`PYSEC-2026-4403–4406`, no fix version listed), `pip 26.0.1` (`PYSEC-2026-196`, `2875–2876`, `3721`, fix in `pip 26.2.0`).

- [2026-12-26] **Follow-up security hardening & dependency hygiene (0 real Groq calls):**
  - **Proxy-aware client IP (`security.py`, `app.py`, `config.py`, `.env.example`):** Added `get_client_ip(request)` with `TRUSTED_PROXY_COUNT` (default `0` = ignore `X-Forwarded-For`); with `N > 0`, joins repeated header lines, requires `len(hops) >= N`, picks right-most-untrusted `hops[-N]`, and validates with `ipaddress.ip_address`.
  - **Persistent global daily chat budget (default `30/day`):** Changed `GLOBAL_DAILY_CHAT_LIMIT` default from `60` to `30`; `ChatRateLimiter` persists UTC wall-clock hits to SQLite at `RATE_LIMIT_DB_PATH` (default `data/rate_limit.db`, gitignored via `data/rate_limit.*` and `data/*.db*`) and falls back transparently to in-memory if unwritable.
  - **Admin auth brute-force lockout:** Added per-IP `AdminAuthLimiter` (`ADMIN_MAX_FAILURES=5`, `ADMIN_LOCKOUT_SECONDS=900` → `429` + `Retry-After` even for a valid key while locked out).
  - **`pip-audit` triage & pinning:** Upgraded `pip` `26.0.1 → 26.3.1` (`2026-12-10`, clears all 4 `pip` advisories; `21 → 13` entries, `3 → 2` packages). Triaged remaining `chromadb 1.5.9` (latest; 4 server/RBAC/multi-tenant advisories — not applicable to embedded `PersistentClient`) and `orjson 3.13.0` (latest; 4 advisories — only imported transitively by `chromadb` HTTP client/server modules, never called by our app or `PersistentClient`). Pinned all 8 direct deps in `requirements.txt` to exact versions `>=14` days old (`<=2026-12-12`: downgraded `pypdf 7.4.2→7.3.1`, `fastapi 0.168.4→0.168.0`, `uvicorn 0.58.0→0.56.0`, `python-multipart 0.0.37→0.0.34`), saved UTF-8 `requirements-lock.txt` (`129` lines).
  - **Smoke tests & full verification:** 20-Q retrieval-only `eval.py` matched `eval/results_final.json` identically across all `k` (`chunk_hit@6=1.000`, `hit_rate@6=0.923`, `chunk_hit@8=1.000`, `hit_rate@8=1.000`); isolated temp-dir ingestion smoke test passed (`8` chunks, top-1 page `2`, sim `0.4708`). `pytest tests/test_security.py` **`22/22` passed**; Playwright `npm run test:e2e` **`7/7` passed** (`0` axe-core violations).
  - **Secret scan (9 commits, `gitleaks` not installed):** Scanned `git log --all -p` and `--full-history` for sensitive paths; **0 real secrets** and `.env`/PDFs/copyrighted story files were never committed (only mock test constants `GROQ_SECRET`/`AUTH_SECRET` in `tests/test_security.py` and placeholders/variable names).
  - **Screenshot hygiene:** Added `frontend/e2e/screenshots/` and `test-results/` to `.gitignore`, untracked the generated screenshots (`git rm -r --cached`), added demo-mode screenshot capture in `demo-mode.spec.js`, and copied 5 curated screenshots into `docs/screenshots/`.

## In Progress
- [2026-12-26] Stopped at `remaining_rpd=30` (`20` usable above 10-call buffer — not enough for another 24-call dev run). Remaining queue for **Day 2 (100 RPD → 89 calls planned, 11 buffer):**
  1. **Exp 2** (general narrative prompt rules on top of Exp 1, dev `×3`): `24` calls.
  2. **Final candidate** (Exp 1 + Exp 2 + comparison-only decomposition for Q3, dev `×3` + `1` decomp): `25` calls.
  3. **20-Q factual `--judge` regression** (final config): `40` calls.
- **Day 3 (66 calls):** Run `eval/questions_story_heldout.json` once (`3×` `--judge`) → `eval/results_story_after.json` and compare before/after per question.

## Next
- Populate `eval/questions_unseen.json` with new PDFs in `data/` and run one blind eval without changing settings.
- Deploy (Render + Vercel) and write `README.md` with architecture diagram and eval numbers.

## Known Issues
- [2026-12-25] **Holdout leakage:** `holdout` results were visible and referenced alongside `tune` when selecting `CHUNK_SIZE=800` and `TOP_K=6` (and inspecting reranker trade-offs). Treat `eval/questions_unseen.json` as the true blind evaluation once populated.
- [2026-12-25] **Decomposition tested on a saturated eval:** Step 4 (query decomposition) ran after `800/160` had already achieved `chunk@6=1.000`, so the negative result (0 flips) does not prove decomposition wouldn't help on harder, larger multi-document PDFs.
- [2026-12-25] **Q19 still leads with the wrong-entity number:** On the unanswerable MySQL question, the hardened prompt explicitly catches that MySQL is not specified, but still quotes the PostgreSQL `9.38x` figure first, causing the strict judge to fail it. Consider tightening Rule 1 to forbid citing numbers from a different entity/version.
- [2026-12-25] Q5 (multi-part): final run answered all 3 numbers correctly (`INR 140`, `INR 9,860`, `48 GPU hours`), but the strict judge marked FAIL for omitting the caveat that grant funds don't authorize paying library fines.
- [2026-12-26] **Known Issue resolved (2026-12-24 auth item):** `POST /upload` and `DELETE /documents/{file}` now require constant-time `X-API-Key` auth and fail closed (`403`) when `ADMIN_API_KEY` is unset or `DEMO_MODE=true`. Per-user collections are still out of scope (single shared document library).
- [2026-12-26] **`pip-audit` remaining advisories (triaged, no upstream fix yet):** `pip` advisories fixed by upgrading `pip 26.0.1 → 26.3.1`. Remaining `13` rows across `2` packages are both at latest PyPI versions with no fix versions: `chromadb 1.5.9` (`PYSEC-2026-311`, `3813–3815`: HTTP server/RBAC/multi-tenant flaws — N/A for embedded `PersistentClient`) and `orjson 3.13.0` (`PYSEC-2026-4403–4406`: only referenced by `chromadb` HTTP client/server modules, never called by our app, though eagerly imported into `sys.modules`). Re-check when newer releases ship.
- [2026-12-23] `sentence-transformers` logs a harmless Hugging Face Hub warning when no `HF_TOKEN` is set; can optionally set `HF_HUB_OFFLINE=1` after the first download.
