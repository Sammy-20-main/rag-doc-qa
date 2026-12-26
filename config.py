"""Central configuration for the RAG pipeline.

Keeping all tunable constants in one file avoids scattering magic numbers
across modules and makes Milestone 2 (FastAPI) reuse trivial.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load variables from .env once at import time so every module sees them.
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CHROMA_PATH = str(BASE_DIR / "chroma_db")

# Single collection name shared by ingest.py and retrieve.py so both target
# the same vector index.
COLLECTION_NAME = "documents"

# all-MiniLM-L6-v2 is free, runs locally on CPU, and outputs 384-dim vectors
# that balance speed and semantic quality for a portfolio RAG system.
EMBEDDING_MODEL = "all-MiniLM-L6-v2"

# Groq retired llama-3.3-70b-versatile in Aug 2026. Keeping LLM_MODEL here and
# overridable via .env lets us swap models without touching code.
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

# 500-char chunks are small enough to keep retrieval focused, while a 100-char
# overlap prevents facts split across chunk boundaries from being lost.
CHUNK_SIZE = 500
CHUNK_OVERLAP = 100

# Default number of nearest chunks passed to the LLM as grounding context.
TOP_K = 4

# Comma-separated frontend origins allowed by CORS (defaults to Vite & CRA ports).
_default_origins = "http://localhost:5173,http://localhost:3000"
ALLOWED_ORIGINS = [
    o.strip() for o in os.getenv("ALLOWED_ORIGINS", _default_origins).split(",") if o.strip()
]

# Cap uploaded PDFs at 20 MB to protect disk/RAM on free-tier hosting.
MAX_UPLOAD_MB = 20
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
