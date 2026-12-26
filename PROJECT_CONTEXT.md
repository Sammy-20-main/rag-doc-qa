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

## Working Rules
- Read `PROJECT_CONTEXT.md` and `TASKS.md` at the start of every session.
- After finishing any task, update `TASKS.md` (move items, add new issues, date the entry).
- Update `PROJECT_CONTEXT.md` whenever a decision or lesson changes.
- Work one milestone at a time; show a plan first and wait for approval before writing code.
- Keep files short (~80 lines max where practical), comment the **WHY**, and explain what was built after each step in simple language.
- Never put secrets in code; `.env` stays in `.gitignore`.
- Run and verify before claiming something works.
