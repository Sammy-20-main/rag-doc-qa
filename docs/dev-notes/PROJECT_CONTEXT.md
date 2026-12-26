# PROJECT_CONTEXT.md (Dev Notes)

> Internal engineering context moved from repo root; personal and account details removed.

## Project
- **Name:** RAG Document Q&A System
- **Purpose:** Grounded PDF question-answering app built in milestones with local embeddings, ChromaDB vector search, Groq generation, and a React UI.
- **Design goal:** Small, readable, modular codebase with clear comments explaining the **WHY**.

## Stack
- **Backend:** Python 3.13 + FastAPI
- **PDF parsing:** `pypdf`
- **Embeddings:** `all-MiniLM-L6-v2` — `sentence-transformers` (`EMBEDDING_BACKEND=torch`, local default) or Chroma's built-in `ONNXMiniLM_L6_V2` (`EMBEDDING_BACKEND=onnx`, production Docker image)
- **Vector store:** ChromaDB (persistent local store, `hnsw:space: cosine`)
- **LLM API:** Groq API (free tier)
- **Frontend:** React + Vite + plain CSS (no UI component library)
- **Deployment target:** Render Free (Docker backend) + Cloudflare Pages Free (static frontend)

## Constraints
- Free-tier stack (no paid APIs or services).
- Primary dev OS & shell: **Windows 11 + PowerShell**.
- Use the project virtual environment (`venv/`).

## Architecture
Core RAG logic is cleanly separated from the CLI and FastAPI layers so both reuse the same modules:
- `config.py` — Central settings and environment variable loading (`LLM_MODEL`, `EMBEDDING_MODEL`, `EMBEDDING_BACKEND`, chunking, `TOP_K`, security limits, DB paths).
- `ingest.py` — PDF reading, header/footer stripping, word-boundary overlapping chunking, batched embedding (`16`), metadata backend guard, and idempotent `upsert()` into ChromaDB (cosine).
- `retrieve.py` — Embeds the question with the same backend, queries ChromaDB (optionally scoped to one `file`), and supports optional comparison-query decomposition behind `DECOMPOSE_COMPARISONS`.
- `generate.py` — Chronological `(source, page, chunk_index)` ordering, overlap deduplication, grounded prompt with `[file.pdf, p. X]` citations, and Groq API call.
- `security.py` — Proxy-aware client IP, constant-time `X-API-Key` auth with brute-force lockout, SQLite-persisted rate limiter, PDF validation, safe logging.
- `app.py` — FastAPI backend with background embedder warm-up thread, `/status`, `/documents`, `/upload`, `/chat`, `DELETE /documents/{file}`, and admin-gated `/admin/debug/ip`.
- `cli.py` — CLI wrapper (`ingest` and `ask` subcommands).

## Lessons Learned
- **Deprecated Groq model:** Groq retired `llama-3.3-70b-versatile` in Aug 2026.
- **Single source of truth for models:** Never hardcode model names outside `config.py`, and make `LLM_MODEL` overridable via `.env`.
- **Current Groq model:** `openai/gpt-oss-120b` (fallback: `qwen/qwen3.6-27b`).
- **Verify external APIs:** Always verify third-party model names and API details against current docs, not memory.
- **Chunking & embedding window:** `CHUNK_SIZE=800, CHUNK_OVERLAP=160` (`TOP_K=6`) achieved `chunk_hit@6 = 1.000` (13/13) and `12/13` answer pass while staying inside `all-MiniLM-L6-v2`'s 256-token window (`1200` chars risks silent truncation).
- **Similarity thresholds fail on in-domain unanswerables:** Unanswerable questions about the same document overlapped answerable scores (`[0.5476..0.7075]` vs `[0.4327..0.7702]` on tune split). Use grounded prompting rather than score cutoffs.
- **Cross-encoder reranker cost:** `ms-marco-MiniLM-L-6-v2` (pool=30) added `+922.3 ms/query` and `+109.6 MB` RSS (recorded in terminal output during step 6; JSON summary captured `0.0` — tight for 512 MB free tier) and regressed `chunk@6` (`1.000 -> 0.846`); kept the lean bi-encoder.
- **Deployment memory & hosting (2026-12-26):** PyTorch `sentence-transformers` backend measured `539.8 MB` idle / `571.3 MB` peak RSS (exceeds 512 MB free tiers). `EMBEDDING_BACKEND=onnx` (`ONNXMiniLM_L6_V2`, lazy-imported with metadata mismatch guard + batch size `16`) measured `219.0 MB` idle / `235.2 MB` query peak RSS locally and `251.3 MiB` kernel `memory.peak` in Linux Docker CI with exact rounded 20-Q parity (`hit@1=0.462`, `hit@6=0.923`, `chunk@6=1.000`, `0/20` rank/hit diffs, raw float32 max diff `1.51e-07`). `Dockerfile` installs `requirements-onnx-lock.txt` only (`--require-hashes`). New Hugging Face Docker Spaces require PRO (`$9/mo`).

## Working Rules
- Keep engineering decisions and measured results updated in `docs/dev-notes/PROJECT_CONTEXT.md` and `docs/dev-notes/TASKS.md`.
- Keep modules short, comment the **WHY**, and keep secrets strictly in `.env` (gitignored).
- Run and verify before claiming something works.
