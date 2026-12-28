# TASKS.md (Dev Notes)

> Internal engineering log moved from repo root; personal and account details removed.

## Done
- [2026-12-22] Created Milestone 1 CLI files (`config.py`, `ingest.py`, `retrieve.py`, `generate.py`, `cli.py`, `.env.example`, `.gitignore`, `requirements.txt`), each under ~80 lines with WHY comments.
- [2026-12-22] Set up Python virtual environment (`venv/`) and installed dependencies.
- [2026-12-22] Smoke-tested `py_compile`, `cli.py --help`, ChromaDB `cosine` distance metric, idempotent double `upsert()`, and `chunk_text()`.
- [2026-12-23] Created engineering context and task-tracking notes (`PROJECT_CONTEXT.md`, `TASKS.md`).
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
  - **Step 4 (Query decomposition, `temp=0` — NEGATIVE RESULT, NOT SHIPPED):** Correctly split Q5 (3), Q6 (3), Q15 (2), but produced **0 flips across all `k`** while adding **+283.1 ms avg latency (`22.6 -> 305.7 ms`)** plus extra Groq calls.
  - **Step 6 (Cross-encoder reranker `ms-marco-MiniLM-L-6-v2`, pool=30 — NOT SHIPPED):** Boosted small `k` (`@1: 0.385->0.538`, `@5: 0.769->0.846`), **but regressed `chunk@6` (`1.000->0.846`) and `chunk@8` (`1.000->0.923`)**, added **+922.3 ms/query (`42x` slower)**, and **+109.6 MB RSS (`387.1 -> 496.7 MB`, risky on 512 MB free tier; terminal stdout note — JSON recorded `0.0`)**.
  - **Step 7 (Similarity threshold on `tune` split only — NEGATIVE RESULT, NOT SHIPPED):** `tune` answerable `[0.4327..0.7702]` vs unanswerable `[0.5476..0.7075]`. Lowest unanswerable exceeds 6/11 answerable; `thr=0.55` blocks only `1/5` unanswerable while keeping only `5/11` answerable.
  - **Steps 5 & 8 (Prompt hardening + file/page-only citations in `generate.py`):** Enforced exact entity/version match, verbatim numeric quotes, and `[file.pdf, p. X]` format (verified `0` occurrences of `"Chunk "` in final output). **Kept.**
  - **Final full `--judge` eval (`eval/results_final.json`, k=6):**
    - **All (20):** `chunk@6=1.000`, `answer_pass=12/13` (up from `9/13`, **+3 flips: Q2, Q11, Q15**, 0 regressions), `unanswerable_pass=6/7`, `avg_retrieval_ms=24.9 ms`
    - **Tune (16):** `chunk@6=1.000`, `answer_pass=10/11` (up from `7/11`), `unanswerable_pass=4/5`
    - **Holdout (4):** `chunk@6=1.000`, `page@1=1.000`, `answer_pass=2/2`, `unanswerable_pass=2/2`

- [2026-12-25] **Milestone 4 — Pass 1 (Functional React frontend in `frontend/`, plain token theme):**
  - Pinned exact versions (`react@19.3.1`, `react-dom@19.3.1`, `react-markdown@10.1.0`, `vite@8.4.6`, `@vitejs/plugin-react@6.4.0`), `0` vulnerabilities, zero API keys in `frontend/`.
  - Built `api.js` (reads `VITE_API_URL`, XHR upload progress + indexing phase, friendly `400/404/413/422/503` + network errors), tolerant `utils/citations.js` (`[file.pdf, p. 3]`, fullwidth brackets, `[p. 3]`, plain-text fallback), `Sidebar`, `UploadZone`, `DocumentList` (inline delete confirm, scope radio), `ChatPanel` (generic starter prompts), `MessageBubble` (`react-markdown` + clickable citation chips), `SourcesTray` (similarity meter + scroll highlight), `ChatInput`, and CSS tokens in `styles/tokens.css`.
  - Verified `vite build` (277 ms), `citations.js` unit tests, and `react-markdown` `#cite-` button rendering.

- [2026-12-26] **Milestone 4 — Pass 2 (Zine-Pop Maximalist skin in `frontend/`):**
  - Updated `index.html` (Google Fonts: `Bricolage Grotesque`, `Atkinson Hyperlegible`, `JetBrains Mono`), `styles/tokens.css`, `main.jsx`, and mounted pure decorative components (`NoiseOverlay.jsx`, `MarqueeTicker.jsx`, `StickerBadge.jsx` — all `aria-hidden="true"`) in `App.jsx` with zero logic changes.
  - Added `styles/maximal.css`: static tiled SVG speckle grain (no live `feTurbulence`, no animation), halftone dots + diagonal stripe sidebar, oversized rotated `01` numeral, marquee ticker (pauses on hover, stops on reduced-motion), ticket-stub source cards with colorful similarity meter, citation sticker badges, calm solid `.chat-composer`, and solid cream `#fffdf4` reading surfaces.
  - Verified all 21 text/background pairs >= `4.5:1` (`6.68:1` to `18.91:1`, 0 failures) and `vite build` succeeded (`1.10s`).

- [2026-12-26] **Milestone 4 — Full Playwright + axe-core verification (Pass 1 + Pass 2):**
  - Added pinned devDependencies `@playwright/test@1.66.1` and `@axe-core/playwright@4.14.1`. Re-runnable with `cd frontend; npm run test:e2e`.
  - **6/6 tests passed** across `1440x900`, `768x1024`, and `375x812`: exact viewport lock (`scrollHeight === innerHeight`, `scrollWidth <= innerWidth`, single `chat-scroll` region, `composerBottom === innerHeight`), independent `.doc-list` scroll, newest answer top visible, internal `.source-text` scroll (`180px`), mobile drawer (button/Escape/backdrop), citation chip highlight, all 3 Google Fonts loaded, `prefers-reduced-motion: reduce` stops marquee & entrances, visible Tab focus rings, and **0 `axe-core` violations**.
  - Visual/E2E fixes: moved static SVG grain behind `.chat-inner`; single-line `375px` header buttons; shadow breathing room; `line-height: 1.72` for rotated citation chips; `window` `Escape` listener in `DocumentList.jsx`; `tabIndex={0}` on `.source-text` in `SourcesTray.jsx`.
  - Real backend test passed (`.txt` rejected, temp PDF upload + scoped chat + `Escape` cancel + delete resetting scope + friendly network error banner).

- [2026-12-26] **Narrative PDF diagnosis (private eval corpus, no settings changed — `experiments/diagnose_story.py`):**
  - Gitignored private eval JSONs before creating them; confirmed ignored by git.
  - Dev diagnosis: 3 generation failures (speaker reversal, multi-step synthesis, false abstention) and 1 primary retrieval failure (multi-entity comparison missing key pages because a title chunk took rank 1).

- [2026-12-26] **Narrative held-out baseline (`eval/results_story_before.json`, gitignored, `66` Groq calls):**
  - Answerable (`8`): `chunk@6=6/8`, `page@6=6/8`, judge `18/24` (`6/8` scored `3/3`). Unanswerable (`3`): judge `9/9` (`3/3` scored `3/3`).

- [2026-12-26] **Narrative-fix local experiments (0 API calls — `experiments/analyze_narrative_retrieval.py`):**
  - **Exp 1 (order by `(source, page, chunk_index)` + trim overlap):** Saved `-161` to `-319` chars on dev queries, `0` lost pages.
  - **Exp 3 (`±1` neighbours vs `TOP_K=8`):** Neither fixed the comparison retrieval miss.
  - **Exp 4 (`MIN_CHUNK_LEN >= 100`) — REJECTED:** Drops real short tail chunks containing facts (`40 chars` and `32 chars`).

- [2026-12-26] **Groq rate-limit audit + Exp 1 (stayed on `openai/gpt-oss-120b`):**
  - Gitignored narrative evaluation report and result JSONs; verified zero hard-coded passages in `experiments/*.py`.
  - Live Groq headers (org-level rolling window): `limit-requests=100` (RPD), `limit-tokens=8000` (TPM).
  - Dev baseline complete (`4 Qs × 3 runs`): **`1/12`**.
  - Zero-API per-entity sub-query test recovered key missing pages (`@6` partial, `@8` full) on the comparison query.
  - Zero-API 20-Q retrieval screen (13 answerable, `k=6`): Base `13/13` (`3984 chars`), **Exp 1 `13/13` (`3792 chars`, `-192 chars/query`)**, Exp 3 `13/13` (`3944 chars`).
  - **Exp 1 (`generate.py`, `24` calls, `avg_gen_ms=7785.9`, `avg_prompt_est_tokens=1103`):** **`1/12 → 3/12`** — **kept in `generate.py`.**
  - **Honest caveat:** Held-out `"before"` scores were seen earlier, but were NOT used for experiment design or selection decisions.

- [2026-12-26] **Security & demo-hardening pass (0 real Groq calls — all mocked):**
  - Constant-time `X-API-Key` auth (`hmac.compare_digest`) on `POST /upload` and `DELETE /documents/{file}`; fails closed (`403`) when `ADMIN_API_KEY` unset or `DEMO_MODE=true`; `401` on bad/missing key.
  - Thread-safe sliding-window `ChatRateLimiter`: per-IP (`10/min`, `40/day`) and global daily budget (updated to `30/day`) returning `429` JSON + `Retry-After`. Groq `RateLimitError` maps to friendly `429`.
  - PDF validation: `%PDF` magic bytes, `MAX_PDF_PAGES=100`, `MAX_EXTRACTED_CHARS=300000`, `MAX_CHUNKS_PER_FILE=500`, `MAX_DOCUMENTS=10`, `MAX_TOTAL_STORAGE_MB=50`, strict filename sanitization.
  - Safe logging middleware (logs request metadata only: method, path, status, timing, client IP, and `q_len` on `/chat`; never request bodies, question text, or `Authorization`/`X-API-Key` headers; Render retains logs per its own policy); CORS strips `*` wildcard and exposes `Retry-After`.
  - Frontend reads `/status`, hides upload/delete and shows `"Read-only demo"` + remaining quota when disabled, displays friendly `429` + `Retry-After`, optional `X-API-Key` kept in React state only.
  - Audits: `npm audit` `0` vulnerabilities; `pip-audit` fixed for `pip` (`26.0.1 → 26.3.1`).

- [2026-12-26] **Follow-up security hardening & dependency hygiene (0 real Groq calls):**
  - Proxy-aware `get_client_ip(request)` with `TRUSTED_PROXY_COUNT` (default `0` = ignore `X-Forwarded-For`; right-most-untrusted `hops[-N]` validated via `ipaddress.ip_address`).
  - Global daily chat budget default `30/day`, persisted to SQLite at `RATE_LIMIT_DB_PATH` (default `data/rate_limit.db`, gitignored) with in-memory fallback + `WARNING` log.
  - Per-IP `AdminAuthLimiter` (`5` failures → `900s` `429` lockout).
  - `pip-audit` triage: upgraded `pip` `26.0.1 → 26.3.1`; remaining `13` rows across `chromadb 1.5.9` (HTTP server/RBAC/multi-tenant — N/A for embedded `PersistentClient`) and `orjson 3.13.0` (imported transitively by `chromadb`, never called directly) have no upstream fix yet. Pinned direct deps `>=14` days old.
  - Secret scan across history: **0 real secrets**; `.env`/PDFs/private eval files never committed.
  - Screenshot hygiene: gitignored `frontend/e2e/screenshots/` and `test-results/`, curated 5 screenshots into `docs/screenshots/`.

- [2026-12-26] **Deployment preparation (0 real Groq calls):**
  - **Runtime measurements (`DEMO_MODE=true`, mocked Groq):** PyTorch cold start `17.22 s`, idle RSS `539.8 MB`, peak RSS `571.3 MB`, avg mocked `/chat` `57.9 ms` (`28.9 ms` retrieval). Disk: `venv/` `1390.9 MB`, `chroma_db/` `4.9 MB`, `frontend/node_modules/` `79.6 MB`.
  - **ONNX evaluation (`chromadb` built-in `ONNXMiniLM_L6_V2`):** model+Chroma cold load `0.58 s`, idle RSS `219.0 MB` (`-59%`), query peak RSS `235.2 MB`, avg retrieval `26.9 ms`, cache `166.4 MB` (`~87 MB` without `.tar.gz`). **20-Q parity (ALL-pages metric):** exact rounded parity across all `k` (`hit@1=0.462`, `hit@6=0.923`, `chunk@6=1.000`, `0/20` rank/hit diffs, raw float32 max diff `1.51e-07`).
  - **Hosting:** Recommended **Render Free** (`512 MB`, Docker, no card) + **Cloudflare Pages Free** (unlimited static bandwidth, commercial OK, no card). New Hugging Face Docker Spaces require PRO (`$9/mo`).
  - Fixed `/status` `daily_remaining` to return `min(global_remaining, per_ip_daily_remaining)`; re-captured `docs/screenshots/05-demo-mode-readonly.png` (UI test fixture).
  - Demo redistribution audit: only synthetic `RAG_Test_Document.pdf` belongs in `demo_docs/`.

- [2026-12-26] **Embedding backend switch + CI 512m validation + `/admin/debug/ip` + Groq quota check:**
  - `EMBEDDING_BACKEND=torch|onnx` (`config.py`, `ingest.py`) with lazy imports, Chroma metadata mismatch guard, and `INDEX_BATCH_SIZE=16`.
  - Split `requirements-onnx.txt`, `requirements-torch.txt`, `requirements-dev.txt`, and committed hashed Linux lockfile `requirements-onnx-lock.txt` (`91` packages, `2,418` SHA-256 hashes, `--uploaded-prior-to=2026-12-12T00:00:00Z`, zero `torch`).
  - Added admin-gated `GET /admin/debug/ip` (`403` when `ADMIN_API_KEY` unset, allowed in `DEMO_MODE=true` when keyed, never logs keys).
  - Groq free-tier docs check (`console.groq.com/docs/rate-limits`, `2026-12-26`): live org headers enforce `100 RPD / 8,000 TPM` on `openai/gpt-oss-120b`; model kept unchanged.

- [2026-12-26] **GitHub noreply email rewrite:** Rewrote author and committer across all 21 commits on `main` to `264839614+Sammy-20-main@users.noreply.github.com` (`backup-before-rewrite` branch kept locally; `git diff backup-before-rewrite main` is empty). Commit hashes quoted in older docs changed after this rewrite.

- [2026-12-26] **Narrative-fix Day 2 (`openai/gpt-oss-120b`, `EMBEDDING_BACKEND=torch`, `27` calls, stopped at `remaining_rpd=13`):**
  - Free key-fact checks (`experiments/eval_story_dev.py`, `0` calls) defined 4–5 keyword-group facts per dev question.
  - General LLM decomposition on Q3 (`1` call, `temp=0`): `is_comparison_question()` triggered `0/20` on `eval/questions.json` and only Q3 on dev; `merged@6` recovered one missing page and `merged@8` recovered two of three.
  - Exp 2 (`order_dedupe` + `NARRATIVE_RULES`, `25` calls) — **NOT KEPT (regression vs Exp 1):** `Q1: 1/3 -> 0/3`, `Q2: 2/3 -> 1/3`, `Q3: 0/3 -> 0/3`, `Q7: 0/3 -> 1/3` (total `2/12` vs Exp 1 `3/12`, `facts=34/57`, `0/12` false abstentions). Kept `generate.py` at **Exp 1**.

- [2026-12-26T21:18+05:30] **FROZEN comparison-decomposition spec (`DECOMPOSE_COMPARISONS`, default `false`):**
  - Trigger patterns (`re.search`, case-insensitive): `\bcompare\b`, `\bcontrast\b`, `\bsimilarities and differences\b`, `\bdifferences between\b`, `\bsimilarities between\b`, `\bhow (?:does|do|did|is|are|was|were)\b.+\bdiffer from\b` (bare `"versus"` intentionally excluded; `0/20` triggers on `eval/questions.json`).
  - Splitter prompt (`temperature=0`): returns JSON array of 2–3 self-contained search queries; round-robin merge deduped by `(source, page, chunk_index)`, capped at `DECOMPOSE_MAX_CHUNKS=8`, silent fallback to normal retrieval on missing key / `429` / error / invalid JSON.
  - Added `tests/test_decompose.py` (`14` tests); `verify_step3_identical.py` confirmed `0/20` triggers and `0/20` byte mismatches (`flag off` vs `flag on`).

- [2026-12-26] **Deployment prep & pre-deploy fixes (zero Groq calls):**
  - Added `render.yaml` Blueprint (`autoDeployTrigger: checksPass`, `DECOMPOSE_COMPARISONS: "false"`, `sync: false` secrets), `frontend/public/_headers` (strict CSP + security headers; `csp.spec.js` `0` violations), `docs/DEPLOY_WALKTHROUGH.md` (name-taken + troubleshooting), `scripts/smoke_live.py`, `scripts/set_urls.py`, `tests/test_url_consistency.py`.
  - Added background embedder warm-up thread `embedder-warmup` (`app.py`, `tests/test_warmup.py`) so `/status` returns immediately.
  - Audited earlier public repo (27 files, 7 commits, 0 `.env`, 0 `*.pdf`, 0 real secrets); visibility subsequently changed to `PRIVATE` on `2026-12-27`.
  - **Green CI run `51974230986` (pre-rewrite):** `gitleaks` PASS (`15s`), `pytest` PASS (`46/46` in `5.84s`), `docker-512m` PASS (`1m46s`, image `249.4 MiB`, `PORT=10000` single worker `196.2 MiB`, cold start `2,172 ms`, warm-up `239.9 ms`, warmed idle `190.4 MiB`, `FIRST_CHAT_MS=157.9 ms`, post-load `245.7 MiB`, kernel cgroup `memory.peak` `251.3 MiB / 512 MiB`, `OOMKilled=false`).

- [2026-12-27] **Live deployment complete (`0` Groq calls):**
  - Disabled `/docs`, `/redoc`, and `/openapi.json` when `DEMO_MODE=true` (`pytest 47/47`, CI `52004798721` green).
  - **Render Free (`rag-doc-qa-api`):** Deployed via Blueprint to `https://rag-doc-qa-api-9cbp.onrender.com` (Render appended `-9cbp`; `1m 12s` build, warm-up `5,990.3 ms`, `/status` healthy, `ADMIN_API_KEY` unset). Updated `frontend/public/_headers` (`connect-src`) and `tests/test_url_consistency.py` while keeping Blueprint `name: rag-doc-qa-api` unchanged.
  - **Cloudflare Pages Free (`rag-doc-qa`):** Deployed via legacy Pages Git workflow to `https://rag-doc-qa.pages.dev` (`frontend`, `npm run build`, `dist`, `NODE_VERSION=22`, `VITE_API_URL=https://rag-doc-qa-api-9cbp.onrender.com`).
  - **Smoke & security verification:** Added `User-Agent: rag-doc-qa-smoke/1.0` to `scripts/smoke_live.py` (Cloudflare rejects default `Python-urllib` with error `1010`). `smoke_live.py --skip-chat` **`8/8` PASS** (`34 s` incl. wake; warm `/status` `564 ms`, `daily_remaining=30`), `/docs`+`/redoc`+`/openapi.json` `404`, multipart `/upload` & `DELETE` & `/admin/debug/ip` `403`, evil-origin CORS `400`, FE CSP/security headers verified, live bundle contains `-9cbp.onrender.com`.
  - Updated `README.md` with live Pages URL and CI badge, and recorded deployment metrics in `docs/NUMBERS.md`.

- [2026-12-27] **Live verification & demo polish:**
  - **Proxy check (`TRUSTED_PROXY_COUNT`):** Live `/admin/debug/ip` on Render showed 3 hops (`client, cloudflare_edge, render_internal_lb`); `TRUSTED_PROXY_COUNT=1` returned Render's internal IP. Updated `render.yaml` and `Dockerfile` to `3`, verified Blueprint auto-sync matched the caller IP even with spoofed `X-Forwarded-For: 1.1.1.1` (single network tested — laptop was on hotspot), then deleted `ADMIN_API_KEY` and confirmed `/admin/debug/ip` returned `403`. Added live-shape 3-hop RFC 5737 unit test in `tests/test_security.py`.
  - **Live 1-call smoke:** `scripts/smoke_live.py` (no `--skip-chat`) **`8/8` PASS** (`POST /chat` `http=200`, `ans_len=75`, `sources=6`).
  - **Cold start (`~18.5 min` idle, `2026-12-27`):** First `GET /status` = **`29.661 s`** (`daily_remaining=30`, ephemeral `/tmp/rate_limit.db` reset on wake); first full `POST /chat` = **`6.792 s`** (`ans_len=124`, `sources=6`).
  - **Frontend polish:** Added `>3 s` `"Waking up the free server…"` banner with network-error auto-retry, plus 4 clickable synthetic-handbook prompts (`VITE_DEMO_QUESTIONS` env-overridable). Playwright **`12/12` PASS** (`0` axe-core & `0` CSP violations).
  - **Live screenshots:** Saved and inspected `docs/screenshots/06-live-first-load.png` and `docs/screenshots/07-live-answer.png` (`0` personal info/secrets, `0` console errors).

- [2026-12-27] **Narrative-fix complete (`80` total Groq calls: `1` ping + `11` Step 4 + `68` Step 5, `20/100` RPD remaining):**
  - **Step 4 (`Q3`, 5 runs/mode, no judge, `1` cached splitter call returning `3` sub-queries):** Exp 1 `2/5, 1/5, 2/5, 2/5, 1/5` (`8/25`, `mean=0.32`, `0` fa, pages `[16, 10, 6, 13, 5, 14]`) vs Exp 1 + decomp `4/5, 4/5, 3/5, 4/5, 3/5` (`18/25`, `mean=0.72`, `0` fa, pages `[16, 13, 10, 6, 12, 5, 7, 15]`). Pre-registered rule satisfied → enabled `DECOMPOSE_COMPARISONS=true` default in `config.py` (`render.yaml` stays `"false"`).
  - **Step 5 (held-out `n=11` × 3 runs, `--judge`, `2` cached splitter calls):** Triggered `[6, 7]`. Answerable (`n=8`): `chunk_hit` `6/8 → 6/8`, `page_hit` `6/8 → 6/8`, judge `18/24 → 19/24` (`Q7: 0/3 → 1/3`, `0` regressions). Unanswerable (`n=3`): `9/9 → 9/9`.
  - **Step 6:** Wrote `docs/FINDINGS.md` (zero booklet quotes), updated `README.md` and `docs/NUMBERS.md` (zero `[TODO]`s left in README).

- [2026-12-28 UTC] **Logging privacy & comment cleanup:** Removed question text from `POST /chat` logs (`app.py` now logs `q_len`, method, path, status, `ms`, and client IP only; Render retains logs per its own policy); expanded `test_secrets_and_auth_headers_never_logged` across `/chat`, `/upload`, and failed-auth requests; tightened `generate.py:7` and `retrieve.py:67` comments and updated `README.md` / `SECURITY.md`.
- [2026-12-28] **Final public-release prep:** Redacted research-paper `answer` text from `eval/results_baseline.json` and `eval/results_final.json`, paraphrased `eval/questions.json` row 12 `expected_answer`, rewrote history with `git filter-repo` to remove the old email and unredacted eval blobs, added 3-hop RFC 5737 proxy unit test, and audited claims across `README.md`, `docs/FINDINGS.md`, and `docs/NUMBERS.md`. *(Earlier quoted commit hashes removed because history was rewritten.)*

## In Progress
- None (narrative evaluation closed).

## Next
- Run a fully blind factual eval on new PDFs (future work; no blind factual test yet).
- Deploy backend (Render Free) and frontend (Cloudflare Pages Free), verify `TRUSTED_PROXY_COUNT`, and run `scripts/smoke_live.py`.

## Known Issues
- [2026-12-25] **Holdout leakage:** `holdout` results were visible and referenced alongside `tune` when selecting `CHUNK_SIZE=800` and `TOP_K=6`. No fully blind factual test yet (future work).
- [2026-12-25] **Decomposition tested on a saturated eval:** Step 4 ran after `800/160` had already achieved `chunk@6=1.000`, so 0 flips does not prove decomposition wouldn't help on harder multi-entity PDFs.
- [2026-12-25] **Q19 still leads with the wrong-entity number:** On the unanswerable MySQL question, the prompt notes MySQL is absent but still mentions the PostgreSQL `9.38x` figure first, failing the strict judge.
- [2026-12-25] **Q5 (multi-part):** Answered all 3 numbers correctly, but the strict judge marked FAIL for omitting a scope caveat.
- [2026-12-26] **Resolved auth item:** `POST /upload` and `DELETE /documents/{file}` require constant-time `X-API-Key` auth and fail closed (`403`) when `ADMIN_API_KEY` is unset or `DEMO_MODE=true`. Per-user collections remain out of scope (single shared document library).
- [2026-12-26] **`pip-audit` remaining advisories (no upstream fix yet):** `chromadb 1.5.9` (`PYSEC-2026-311`, `3813–3815`, HTTP server/RBAC/multi-tenant — N/A for embedded `PersistentClient`) and `orjson 3.13.0` (`PYSEC-2026-4403–4406`, imported transitively by `chromadb`, never called directly).
- [2026-12-23] `sentence-transformers` logs a harmless Hugging Face Hub warning when no `HF_TOKEN` is set; can optionally set `HF_HUB_OFFLINE=1` after first download.
