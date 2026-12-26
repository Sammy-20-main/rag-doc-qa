# TASKS.md

## Done
- [2026-12-22] Created Milestone 1 CLI files (`config.py`, `ingest.py`, `retrieve.py`, `generate.py`, `cli.py`, `.env.example`, `.gitignore`, `requirements.txt`), each under 80 lines with WHY comments.
- [2026-12-22] Set up Python virtual environment (`venv/`) and installed dependencies.
- [2026-12-22] Smoke-tested `py_compile`, `cli.py --help`, ChromaDB `cosine` distance metric, idempotent double `upsert()`, and `chunk_text()`.
- [2026-12-23] Created `PROJECT_CONTEXT.md` and `TASKS.md` to track context, lessons learned, and progress across sessions.
- [2026-12-23] Fixed deprecated Groq model in `config.py` (`LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")`) and documented the optional override in `.env.example` (fallback: `qwen/qwen3.6-27b`).
- [2026-12-23] Verified Milestone 1 end-to-end with `python cli.py ask` on `data/RAG_Test_Document.pdf` (12 chunks in ChromaDB, `cosine`). Retrieved top-4 chunks and got a grounded, page-cited answer from `openai/gpt-oss-120b`.

## In Progress
- None — Milestone 1 is complete. Waiting to start Milestone 2 after approval.

## Next
- Milestone 2: FastAPI backend (`POST /upload`, `POST /chat`) reusing `ingest.py`, `retrieve.py`, and `generate.py`.
- Milestone 3: React chat UI.
- Milestone 4: Deploy (Render + Vercel) and write `README.md` with architecture diagram.

## Known Issues
- [2026-12-23] In `ingest.py`, overlapping chunk starts (`next_start = end - overlap`) can land mid-word (e.g., `"emonstrate"`, `"ht books"`). Consider snapping `next_start` forward to the next space so chunks always start on whole words.
- [2026-12-23] `sentence-transformers` logs a harmless Hugging Face Hub warning when no `HF_TOKEN` is set; can optionally set `HF_HUB_OFFLINE=1` after the first download.
