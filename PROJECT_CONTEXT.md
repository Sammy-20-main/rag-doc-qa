# PROJECT_CONTEXT.md

## Project
- **Name:** RAG Document Q&A System
- **Purpose:** [redacted]
- **Goal:** [redacted]
- **Skill level:** [redacted]

## Stack
- **Backend:** Python + FastAPI (Milestone 2)
- **PDF parsing:** `pypdf`
- **Embeddings:** `sentence-transformers` (`all-MiniLM-L6-v2`, local and free)
- **Vector store:** ChromaDB (persistent local store, `hnsw:space: cosine`)
- **LLM API:** Groq API (free tier)
- **Frontend:** React chat UI (Milestone 3)
- **Deployment:** Render (backend) + Vercel (frontend) (Milestone 4)

## Constraints
- Everything must be **FREE** (no paid APIs or services).
- OS & shell: **Windows 11 + PowerShell**.
- Always use the project virtual environment (`venv`).

## Architecture
Keep core RAG logic cleanly separated from the CLI so Milestone 2 (FastAPI) can import and reuse these modules directly:
- `config.py` — All settings and environment variable loading (`LLM_MODEL`, `EMBEDDING_MODEL`, chunking, `TOP_K`, DB path).
- `ingest.py` — PDF reading, overlapping chunking, embedding, and idempotent `upsert()` into ChromaDB (cosine).
- `retrieve.py` — Embeds user question with the same model and queries ChromaDB for top-k similar chunks.
- `generate.py` — Builds grounded prompt with page citations and calls Groq API.
- `cli.py` — Interactive CLI wrapper (`ingest` and `ask` subcommands) for Milestone 1.

## Lessons Learned
- **Deprecated Groq model:** Groq retired `llama-3.3-70b-versatile` in Aug 2026.
- **Single source of truth for models:** Never hardcode model names outside `config.py`, and make `LLM_MODEL` overridable via `.env`.
- **Current Groq model:** `openai/gpt-oss-120b` (fallback: `qwen/qwen3.6-27b`).
- **Verify external APIs:** Always verify third-party model names and API details against current docs, not memory.
- **Chunking & embedding window:** `CHUNK_SIZE=800, CHUNK_OVERLAP=160` (`TOP_K=6`) achieved `chunk_hit@6 = 1.000` (13/13) and `12/13` answer pass while staying inside `all-MiniLM-L6-v2`'s 256-token window (`1200` chars risks silent truncation).
- **Similarity thresholds fail on in-domain unanswerables:** Unanswerable questions about the same document overlapped answerable scores (`[0.548..0.708]` vs `[0.433..0.770]` on tune split). Use grounded prompting rather than score cutoffs.
- **Cross-encoder reranker cost:** `ms-marco-MiniLM-L-6-v2` (pool=30) added `+922 ms/query` and `+109.6 MB` RSS (tight for Render's 512 MB free tier) and regressed `chunk@6` (`1.000 -> 0.846`); kept the lean bi-encoder.
- **Deployment memory & hosting (2026-12-26):** PyTorch `sentence-transformers` backend measured `539.8 MB` idle / `571.3 MB` peak RSS (exceeds 512 MB free tiers). `EMBEDDING_BACKEND=onnx` (`chromadb`'s built-in `ONNXMiniLM_L6_V2`, lazy-imported with metadata mismatch guard + batch size `16`) measured `219.0 MB` idle / `235.2 MB` query peak RSS with exact rounded 20-Q parity (`eval.py` ALL-pages metric: `hit@1=0.462`, `hit@6=0.923`, `chunk@6=1.000`, `0/20` rank/hit diffs, raw float32 max diff `1.51e-07`). `Dockerfile` installs `requirements-onnx.txt` only. New Hugging Face Docker Spaces require PRO (`$9/mo`).

## Working Rules
- Read `PROJECT_CONTEXT.md` and `TASKS.md` at the start of every session.
- After finishing any task, update `TASKS.md` (move items, add new issues, date the entry).
- Update `PROJECT_CONTEXT.md` whenever a decision or lesson changes.
- Work one milestone at a time; show a plan first and wait for approval before writing code.
- Keep files short (~80 lines max where practical), comment the **WHY**, and explain what was built after each step in simple language.
- Never put secrets in code; `.env` stays in `.gitignore`.
- Run and verify before claiming something works.
