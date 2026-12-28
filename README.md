# RAG Document Q&A

[![CI & 512 MB Container Validation](https://github.com/Sammy-20-main/rag-doc-qa/actions/workflows/ci.yml/badge.svg)](https://github.com/Sammy-20-main/rag-doc-qa/actions/workflows/ci.yml)

Upload PDFs, ask questions, and get grounded answers with clickable page citations. Built with **FastAPI**, **ChromaDB** (`cosine`), local **`all-MiniLM-L6-v2`** embeddings (dual **PyTorch / ONNX** backend), **Groq** generation (`openai/gpt-oss-120b`), and a **React + Vite** UI with zero component libraries.

> **Live Demo:** [https://rag-doc-qa.pages.dev](https://rag-doc-qa.pages.dev) — read-only synthetic handbook demo; free-tier server may take ~30 s to wake after idle (see [Demo Notes](#demo-notes)).

![Live answer on the synthetic handbook with clickable citation chip and collapsed sources tray](docs/screenshots/07-live-answer.png)

## Highlights

- Grounded answers cite exact file names and page numbers as clickable chips that open and highlight the supporting excerpt.
- Evidence recall in the top 6 results (does the retrieved text contain the answer?) rose from 69% to 100% on the 13 answerable test questions I tuned on, not a blind test.
- Runs locally and fits inside a 512 MiB free-tier container (peaks around 250 MiB in a CI load test with the LLM mocked) by switching from PyTorch to Chroma's built-in ONNX embeddings with no ranking loss on the 20-question eval.
- Evaluation scripts drive every major choice, keeping what helped and documenting rejected experiments alongside their latency and memory costs.
- Hardened for public sharing with fail-closed API-key auth, proxy-aware rate limits, strict CSP headers, a hashed Linux lockfile, and CI memory and secret checks.

More live views: [answer with sources](docs/screenshots/07b-live-answer-sources.png) · [first load](docs/screenshots/06-live-first-load.png) · [mobile chat](docs/screenshots/08-live-mobile-answer.png) · [mobile drawer](docs/screenshots/09-live-mobile-drawer.png)

---

## Architecture

```mermaid
flowchart LR
    U["Browser (React + Vite on Cloudflare Pages)"] -->|"HTTPS + CORS / CSP"| API["FastAPI (Render Free Docker, 512 MiB)"]
    subgraph Backend["Single-worker container (app:app)"]
        API --> SEC["security.py (API key, IP/global rate limits, PDF checks)"]
        API --> RET["retrieve.py (cosine search, optional file filter)"]
        API --> GEN["generate.py (chronological order, overlap dedupe, citations)"]
        API --> ING["ingest.py (header strip, word-boundary 800/160 chunks, batch 16)"]
        WU["embedder-warmup daemon thread"] -.->|"preloads ONNX"| EMB["ONNXMiniLM_L6_V2 (384-dim, offline baked)"]
        ING --> EMB
        RET --> EMB
        ING --> DB[("ChromaDB (cosine, metadata backend guard)")]
        RET --> DB
        SEC --> SQL[("SQLite daily quota (/tmp/rate_limit.db)")]
    end
    GEN -->|"Groq API"| LLM["openai/gpt-oss-120b"]
```

---

## Demo Notes

- **Scope & config:** The live demo runs in `DEMO_MODE=true` using the **synthetic handbook only** (`demo_docs/RAG_Test_Document.pdf`) with **comparison decomposition disabled** (`DECOMPOSE_COMPARISONS=false` in [render.yaml](render.yaml)) to conserve free-tier Groq quota.
- **Cold starts:** Render Free sleeps after about 15 min idle. On one measurement (`2026-12-26T22:01Z` / `2026-12-26 UTC`, ~18.5 min idle), the first `GET /status` took 29.661 s and the first `POST /chat` right after wake took 6.792 s (warm `/status`: 0.564 s — [docs/NUMBERS.md](docs/NUMBERS.md)). The UI shows a `"Waking up the free server…"` banner after 3 s and retries automatically on network errors.
- **Daily limits:** Per-day demo limits (30 global / 40 per-IP / 10 per min) are stored in `/tmp/rate_limit.db` on ephemeral disk, so **per-day demo limits reset when the free host sleeps**.

---

## Features

- **Document scoping:** Query across all ingested PDFs or scope answers to a single file (`file` filter in `POST /chat` via ChromaDB `where={"source": file}`; 404 on unknown files).
- **Clean ingestion:** Repeated running headers/footers stripped automatically, word-boundary overlapping chunks (800 chars, 160 overlap), batched embedding (16), and stale-chunk cleanup (embeddings computed before delete + `upsert()`).
- **Grounded answers with clickable citations:** Enforces exact entity/version matching, chronological `(source, page, chunk_index)` ordering with overlap deduplication, and `[file.pdf, p. X]` citations rendered as clickable chips that open and highlight the matching source card.
- **Dual embedding backend (`EMBEDDING_BACKEND=torch|onnx`):** Local dev defaults to `torch` (`sentence-transformers`); Docker installs only `onnx` (Chroma's `ONNXMiniLM_L6_V2`, lazy-imported so `torch` is never loaded), cutting idle RSS from 539.8 MB to 219.0 MB ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)). A metadata guard refuses to mix indexes built with different backends.
- **Responsive React UI:** Plain CSS with design tokens, viewport-locked chat thread (`100dvh`), independent document list scroll, tolerant citation parsing, inline delete confirm, `prefers-reduced-motion`, 4 clickable synthetic-handbook sample questions in demo mode (configurable via `VITE_DEMO_QUESTIONS`), and zero axe-core violations ([docs/dev-notes/TASKS.md](docs/dev-notes/TASKS.md)).

---

## How Retrieval Quality Was Measured

Evaluation used a frozen 20-question benchmark ([eval/questions.json](eval/questions.json)) spanning two PDFs (10 questions on a synthetic 5-page campus handbook, 10 on a technical PostgreSQL RLS research paper): 13 answerable and 7 unanswerable, split into 16 `tune` (11 answerable, 5 unanswerable) and 4 `holdout` (2 answerable, 2 unanswerable).

- **`hit_rate@k`:** 1 only when **ALL** expected pages appear in the top-k retrieved chunks.
- **`chunk_hit@k`:** 1 only when **ALL** `must_contain` answer strings appear across the **union** of the top-k chunk texts.
- **LLM judge (`openai/gpt-oss-120b`, `temperature=0`):** Same model as the generator; scores full-pipeline answers (`answer_pass`) and abstentions on unanswerable questions (`unanswerable_pass`).
- **One change at a time:** Swept `TOP_K`, added header/footer stripping, swept chunk size (500/100, 800/160, 1200/240), hardened grounding/citation rules, and tested (then rejected) factual query decomposition, cross-encoder reranking, and similarity thresholds.
- **Full evidence ledger:** See [docs/NUMBERS.md](docs/NUMBERS.md) for sample sizes and limitations of every metric.

---

## Results

All n=13 answerable questions below (11 `tune` + 2 inspected `holdout`) are from the **tuned-on set — not a blind test**: `answer_pass` improved **9/13 → 12/13** (+3 flips, 0 regressions), `unanswerable_pass` stayed **6/7**, and `chunk_hit@6` rose **0.692 → 1.000** (mean retrieval 24.9 ms; `avg_total_ms` 6,664.1 ms, **retrieval + generation only, excludes judge time** — single live post-wake `POST /chat` took 6.792 s on `2026-12-26 UTC`).
Per-document breakdown: technical paper (n=10) `chunk@6` 7/7, `answer_pass` 7/7, `unanswerable_pass` 2/3; synthetic handbook (n=10) `chunk@6` 6/6, `answer_pass` 5/6, `unanswerable_pass` 4/4.
Held-out narrative story evaluation (`after` bundles Exp 1 reading-order/dedupe + comparison decomposition, n=11 × 3 runs, cached splitter): **no regressions, no meaningful gain** (answerable 18/24 → 19/24, `chunk_hit` 6/8 → 6/8; unanswerable 9/9 → 9/9; [docs/FINDINGS.md](docs/FINDINGS.md)).

<details>
<summary>Show tuned-on split table (<code>tune</code>, n=16: 11 answerable / 5 unanswerable)</summary>

| Run | `chunk_hit@4` | `chunk_hit@6` | `hit_rate@6` | `chunk_hit@8` | `avg_retrieval_ms` | `answer_pass` | `unanswerable_pass` | Source |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Baseline (500/100, k=4) | 0.455 (5/11) | 0.727 (8/11) | 1.000 | 0.818 | 27.7 | 7/11 | 4/5 | [results_baseline.json](eval/results_baseline.json), [results_baseline_v2.json](eval/results_baseline_v2.json) |
| + Header/footer strip (500/100) | 0.545 | 0.727 | 1.000 | 0.818 | 26.4 | — | — | [results_step2_headers.json](eval/results_step2_headers.json) |
| + 800/160 chunks | 0.636 | **1.000** (11/11) | 0.909 | **1.000** | 23.4 | — | — | [results_step3_c800.json](eval/results_step3_c800.json) |
| **Final (800/160, k=6, hardened prompt)** | 0.636 | **1.000** (11/11) | 0.909 | **1.000** | 25.3 | **10/11** | **4/5** | [results_final.json](eval/results_final.json) |

</details>

<details>
<summary>Show holdout split table (<code>holdout</code>, n=4: 2 answerable / 2 unanswerable — inspected during selection, not blind)</summary>

| Run | `hit_rate@1` | `chunk_hit@4` | `chunk_hit@6` | `hit_rate@6` | `avg_retrieval_ms` | `answer_pass` | `unanswerable_pass` | Source |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Baseline (500/100, k=4) | 0.500 | 0.500 (1/2) | 0.500 (1/2) | 1.000 | 26.7 | 2/2 | 2/2 | [results_baseline.json](eval/results_baseline.json), [results_baseline_v2.json](eval/results_baseline_v2.json) |
| **Final (800/160, k=6, hardened prompt)** | **1.000** | **1.000** | **1.000** (2/2) | **1.000** | 23.0 | **2/2** | **2/2** | [results_final.json](eval/results_final.json) |

</details>

- *Redaction note:* Third-party research-paper `answer` text was redacted from [results_baseline.json](eval/results_baseline.json) and [results_final.json](eval/results_final.json), and row 12's `expected_answer` in [questions.json](eval/questions.json) was paraphrased; metrics, verdicts, pages, scores, and synthetic-handbook results remain complete.

---

## What Did Not Work

- **1200/240 chunks (`CHUNK_SIZE=1200, CHUNK_OVERLAP=240`):** Dropped `chunk_hit@6` to 0.923 (vs 1.000 at 800/160, 22.0 ms, [results_step3_c1200.json](eval/results_step3_c1200.json)) and risks exceeding `all-MiniLM-L6-v2`'s 256-token window.
- **Factual query decomposition (Step 4):** Produced 0 flips across all k while adding +283.1 ms/query (22.6 → 305.7 ms, [results_step4_decompose.json](eval/results_step4_decompose.json)) plus an extra Groq call; rejected on the factual benchmark.
- **Comparison-only decomposition (`DECOMPOSE_COMPARISONS`):** Default `true` in [config.py](config.py), disabled (`false`) on the public demo ([render.yaml](render.yaml)). Produced an **in-sample, single-question (Q3), 5-runs-each** gain (8/25 → 18/25, mean 0.32 → 0.72, 0 false abstentions — cannot prove a small effect), while the held-out narrative run showed **no regressions, no meaningful gain** (18/24 → 19/24, [docs/FINDINGS.md](docs/FINDINGS.md)).
- **Cross-encoder reranker (`ms-marco-MiniLM-L-6-v2`, pool=30):** Helped `chunk@1` (0.385 → 0.538) and `chunk@5` (0.769 → 0.846), but regressed `chunk@6` (1.000 → 0.846) and `chunk@8` (1.000 → 0.923), added +922.3 ms/query (954.7 ms total, [results_step6_rerank.json](eval/results_step6_rerank.json)), and pushed RSS up +109.6 MB (387.1 → 496.7 MB printed in stdout; JSON recorded 0.0, [docs/dev-notes/TASKS.md](docs/dev-notes/TASKS.md)).
- **Cosine similarity threshold (Step 7):** On `tune`, answerable scores (0.4327–0.7702) overlapped unanswerable scores (0.5476–0.7075). At threshold 0.55, only 1/5 unanswerables were blocked while dropping 6/11 answerables ([results_step3_c800.json](eval/results_step3_c800.json), [experiments/analyze_threshold.py](experiments/analyze_threshold.py)).
- **`MIN_CHUNK_LEN >= 100`:** Dropped short tail chunks (40 and 32 chars) containing factual values ([docs/dev-notes/TASKS.md](docs/dev-notes/TASKS.md)).
- **Blanket narrative prompt rules (Exp 2):** Regressed dev passes from 3/12 (Exp 1) to 2/12 (34/57 facts, 0/12 false abstentions, [docs/dev-notes/TASKS.md](docs/dev-notes/TASKS.md)).

---

## Known Limitations

- **No fully blind factual test yet (future work):** The 4-question `holdout` split on the 20-question factual benchmark was visible when selecting `CHUNK_SIZE=800` and `TOP_K=6`.
- **Self-judging bias:** Evaluation uses `openai/gpt-oss-120b` as both generator and `temperature=0` judge ([eval.py](eval.py)), so judge pass rates may carry self-preference or shared blind-spot bias.
- **Saturated factual eval for decomposition:** Step 4 ran after 800/160 already hit `chunk@6` = 1.000.
- **Two strict-judge misses in `results_final.json`:** One unanswerable wrong-entity query still leads with the other entity's metric before stating the requested entity is absent; one 3-part query answered all three values but omitted a scope caveat ([docs/dev-notes/TASKS.md](docs/dev-notes/TASKS.md)).
- **No OCR (scanned/image-only PDFs rejected):** Extraction uses `pypdf` text only; uploading a PDF with no selectable text returns HTTP 400 (`"PDF contains no selectable text (empty or scanned)."`).
- **Narrative PDFs & illustrations:** Text extraction ignores embedded illustrations, untagged dialogue complicates speaker attribution, and two held-out narrative queries still missed target chunks ([docs/FINDINGS.md](docs/FINDINGS.md)).
- **Single shared document library:** No per-user accounts or isolated collections.
- **Free-tier hosting tradeoffs:** Render Free sleeps after ~15 min idle (measured cold start about 30 s on `2026-12-26 UTC`, not a guaranteed latency) and uses ephemeral disk (`/tmp/rate_limit.db` resets per-day demo limits when the free host sleeps).
- **Transitive dependency advisories (no upstream fix yet):** `chromadb 1.5.9` and `orjson 3.13.0` are at their latest PyPI releases with advisories (20 Dependabot alerts / 8 distinct CVEs: 16 `chromadb` dismissed as `not_used`, 4 `orjson` open; `npm audit` and `requirements-dev.txt` have 0). See [SECURITY.md](SECURITY.md) for reachability evidence, caveats, and private reporting.

---

## Security Notes

- **Admin auth (fail-closed):** `POST /upload`, `DELETE /documents/{file}`, and `GET /admin/debug/ip` require an `X-API-Key` header verified with `hmac.compare_digest`. Leaving `ADMIN_API_KEY` unset — or setting `DEMO_MODE=true` — disables upload/delete with 403. Failed attempts trigger a per-IP lockout (5 failures → 900 s 429).
- **Rate limiting & quota protection:** Sliding-window per-IP limits (10/min, 40/day) plus a SQLite-persisted global daily budget (30/day default, `Retry-After` on 429, in-memory fallback with `WARNING` log if unwritable). On Render Free's ephemeral disk, **per-day demo limits reset when the free host sleeps**.
- **Proxy-aware IP extraction:** `TRUSTED_PROXY_COUNT` defaults to 0 (ignores `X-Forwarded-For` to prevent spoofing); set to 3 on Render (verified empirically via `/admin/debug/ip`: client → Cloudflare edge → Render LB, [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).
- **Upload & PDF hardening:** `%PDF` magic bytes check, 20 MB cap (413), page/text/chunk/document/storage limits, and strict filename sanitization rejecting path traversal.
- **Safe logging, CORS & CSP:** Logs request metadata only (method, path, status, timing, client IP for rate limiting, and question length on `/chat`) — never request bodies, question text, or `Authorization`/`X-API-Key` headers (Render retains runtime logs per its own policy); wildcard CORS `*` stripped; strict CSP and security headers in [frontend/public/_headers](frontend/public/_headers) verified by `frontend/e2e/csp.spec.js`.
- **Supply chain:** Reproducible Linux image installs from [requirements-onnx-lock.txt](requirements-onnx-lock.txt) with `--require-hashes`, non-root `appuser` (UID 1000), and full-history `gitleaks` scanning on every CI push.

---

## Run Locally (Windows PowerShell)

```powershell
# 1. Create and activate venv, install deps
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Configure environment (paste your own Groq key in .env; never commit it)
Copy-Item .env.example .env

# 3. CLI usage (Milestone 1)
python cli.py ingest demo_docs\RAG_Test_Document.pdf
python cli.py ask --file RAG_Test_Document.pdf --verbose

# 4. Backend API (http://127.0.0.1:8000/docs)
uvicorn app:app --reload

# 5. Frontend UI in a second PowerShell terminal (http://localhost:5173)
cd frontend
npm install
npm run dev
```

*Tip:* Add `EMBEDDING_BACKEND=onnx` to `.env` if you want the low-memory ONNX backend locally (rebuild `chroma_db/` when switching backends).

---

## Run with Docker

The [Dockerfile](Dockerfile) builds a read-only demo image with `EMBEDDING_BACKEND=onnx` (zero `torch`), baked offline ONNX weights, and `demo_docs/RAG_Test_Document.pdf` pre-ingested:

```powershell
docker build -t rag-doc-qa .
docker run --rm -p 8000:8000 --memory=512m -e GROQ_API_KEY="YOUR_KEY" rag-doc-qa
```

Check `http://127.0.0.1:8000/status` (`{"uploads_enabled":false,"daily_remaining":30,"demo_mode":true}`). Deployment blueprint and checklist: [render.yaml](render.yaml), [docs/DEPLOY_WALKTHROUGH.md](docs/DEPLOY_WALKTHROUGH.md).

---

## Tests & CI

```powershell
# Backend unit, security, decomposition, backend-guard, warm-up, and URL-sync tests (0 Groq calls)
.\venv\Scripts\python.exe -m pytest tests/ -v

# Frontend layout, demo-mode, axe-core accessibility, and CSP tests
cd frontend
npm run test:e2e
```

[![CI & 512 MB Container Validation](https://github.com/Sammy-20-main/rag-doc-qa/actions/workflows/ci.yml/badge.svg)](https://github.com/Sammy-20-main/rag-doc-qa/actions/workflows/ci.yml) See the [GitHub Actions CI page](https://github.com/Sammy-20-main/rag-doc-qa/actions/workflows/ci.yml) for current job status — all three jobs (`gitleaks`, `pytest`, and offline `docker-512m`) run on every push to `main`. Run-specific metrics (labelled with run ID and UTC date): [docs/NUMBERS.md](docs/NUMBERS.md).

---

## Repo Layout

```text
app.py, schemas.py, security.py   FastAPI server, Pydantic models, auth/rate limits
config.py                         Central env-driven configuration
ingest.py, retrieve.py            PDF parsing, chunking, dual torch/onnx embeddings, retrieval
generate.py, cli.py               Grounded Groq prompt + ordering + citations, CLI wrapper
eval.py, eval/                    Evaluation harness + frozen benchmark & result JSONs
experiments/                      Reproducible sweep & diagnosis scripts
demo_docs/                        Redistributable synthetic PDF baked into Docker demo
frontend/                         React + Vite UI, plain CSS tokens, CSP _headers, Playwright E2E
scripts/                          build_demo_index.py, set_urls.py, smoke_live.py
tests/                            48 mocked pytest checks (security, warm-up, backend, decompose, URLs)
docs/                             DEPLOYMENT.md, DEPLOY_WALKTHROUGH.md, FINDINGS.md, NUMBERS.md, screenshots/, dev-notes/
SECURITY.md                       Private reporting policy & Dependabot reachability triage
Dockerfile, render.yaml           Production ONNX Docker image & Render Blueprint
requirements-*.txt                Split torch, onnx, dev, and hashed Linux ONNX lockfile
.github/workflows/ci.yml          gitleaks + pytest + 512 MiB offline Docker CI
```

## License

[MIT](LICENSE) — © 2026 Sammy-20-main
