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

## In Progress
- None — Milestone 4 (frontend + E2E verification) is complete. Ready for unseen eval or deployment.

## Next
- Populate `eval/questions_unseen.json` with new PDFs in `data/` and run one blind eval without changing settings.
- Deploy (Render + Vercel) and write `README.md` with architecture diagram and eval numbers.

## Known Issues
- [2026-12-25] **Holdout leakage:** `holdout` results were visible and referenced alongside `tune` when selecting `CHUNK_SIZE=800` and `TOP_K=6` (and inspecting reranker trade-offs). Treat `eval/questions_unseen.json` as the true blind evaluation once populated.
- [2026-12-25] **Decomposition tested on a saturated eval:** Step 4 (query decomposition) ran after `800/160` had already achieved `chunk@6=1.000`, so the negative result (0 flips) does not prove decomposition wouldn't help on harder, larger multi-document PDFs.
- [2026-12-25] **Q19 still leads with the wrong-entity number:** On the unanswerable MySQL question, the hardened prompt explicitly catches that MySQL is not specified, but still quotes the PostgreSQL `9.38x` figure first, causing the strict judge to fail it. Consider tightening Rule 1 to forbid citing numbers from a different entity/version.
- [2026-12-25] Q5 (multi-part): final run answered all 3 numbers correctly (`INR 140`, `INR 9,860`, `48 GPU hours`), but the strict judge marked FAIL for omitting the caveat that grant funds don't authorize paying library fines.
- [2026-12-24] DELETE and upload endpoints have no auth; add API key or per-user collections before public deployment.
- [2026-12-23] `sentence-transformers` logs a harmless Hugging Face Hub warning when no `HF_TOKEN` is set; can optionally set `HF_HUB_OFFLINE=1` after the first download.
