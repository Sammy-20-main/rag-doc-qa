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
- [2026-12-24] Added document scoping: optional `file` filter in `ChatRequest` / `retrieve_chunks()` (with ChromaDB `where={"source": file}` and `404` for unknown files), `DELETE /documents/{file}` (removes ChromaDB chunks + `data/` PDF), `--file` option in `cli.py ask`.
- [2026-12-24] Resolved stale-chunks-on-re-upload issue: `ingest_pdf()` now computes embeddings **before** deleting old chunks for that filename and immediately calling `upsert()`.
- [2026-12-24] Verified unscoped vs. scoped queries on `RAG_Test_Document.pdf` (12 chunks) and `Tuning_as_the_Tenant_-_RLS_index_advisor.pdf` (127 chunks), both `404` cases, and `DELETE /documents/{file}` on a temporary PDF.

## In Progress
- None — document scoping is complete. Waiting for approval on the next task.

## Next
- [2026-12-23] Retrieval quality (after Milestone 2):
  - Query decomposition for multi-part questions.
  - Strip repeated page headers/footers at ingest.
  - Similarity threshold to skip the LLM when nothing is relevant.
  - Cite file+page only (drop "Chunk N").
- Milestone 3: React chat UI.
- Milestone 4: Deploy (Render + Vercel) and write `README.md` with architecture diagram.

## Known Issues
- [2026-12-24] DELETE and upload endpoints have no auth; add API key or per-user collections before public deployment.
- [2026-12-23] `sentence-transformers` logs a harmless Hugging Face Hub warning when no `HF_TOKEN` is set; can optionally set `HF_HUB_OFFLINE=1` after the first download.
