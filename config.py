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
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
CHROMA_PATH = os.getenv("CHROMA_PATH", str(BASE_DIR / "chroma_db"))

# Single collection name shared by ingest.py and retrieve.py so both target
# the same vector index.
COLLECTION_NAME = "documents"

# all-MiniLM-L6-v2 is free, runs locally on CPU, and outputs 384-dim vectors
# that balance speed and semantic quality for a portfolio RAG system.
EMBEDDING_MODEL = "all-MiniLM-L6-v2"

# Embedding runtime backend: "torch" (default, sentence-transformers) or "onnx"
# (chromadb's built-in ONNXMiniLM_L6_V2, ~59% less RSS for 512 MB hosts).
EMBEDDING_BACKEND = os.getenv("EMBEDDING_BACKEND", "torch").strip().lower()
INDEX_BATCH_SIZE = 16

# Groq retired llama-3.3-70b-versatile in Aug 2026. Keeping LLM_MODEL here and
# overridable via .env lets us swap models without touching code.
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

# 800-char chunks (~160-200 tokens) fit inside all-MiniLM-L6-v2's 256-token
# window while avoiding splitting multi-sentence facts (beat 500 and 1200 in eval).
# Overridable via .env so we can benchmark chunking without editing code.
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "800"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "160"))

# Default number of nearest chunks passed to the LLM as grounding context.
# Sweeping 4, 5, 6, 8 showed TOP_K=6 achieves 1.000 chunk_hit at 800/160.
TOP_K = int(os.getenv("TOP_K", "6"))

# Comparison-query decomposition (frozen 2026-12-26; turned on by default 2026-12-27
# after Q3 Step 4: mean key-fact coverage 0.32 -> 0.72, 0 false abstentions).
# render.yaml keeps DECOMPOSE_COMPARISONS=false for the public demo.
DECOMPOSE_COMPARISONS = os.getenv("DECOMPOSE_COMPARISONS", "true").strip().lower() in {"1", "true", "yes"}
DECOMPOSE_MAX_CHUNKS = int(os.getenv("DECOMPOSE_MAX_CHUNKS", "8"))

# Comma-separated frontend origins allowed by CORS (defaults to Vite & CRA ports).
# Wildcard "*" is stripped so credentials/headers can never be opened to all origins.
_default_origins = "http://localhost:5173,http://localhost:3000"
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv("ALLOWED_ORIGINS", _default_origins).split(",")
    if o.strip() and o.strip() != "*"
]

# Cap uploaded PDFs at 20 MB to protect disk/RAM on free-tier hosting.
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "20"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024

# Security & demo hardening (safe by default: uploads/deletes disabled if unset).
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")
DEMO_MODE = os.getenv("DEMO_MODE", "false").strip().lower() in {"1", "true", "yes"}

# Rate limits for public POST /chat to protect the free-tier Groq quota.
CHAT_RATE_LIMIT_PER_MIN = int(os.getenv("CHAT_RATE_LIMIT_PER_MIN", "10"))
CHAT_RATE_LIMIT_PER_DAY = int(os.getenv("CHAT_RATE_LIMIT_PER_DAY", "40"))
GLOBAL_DAILY_CHAT_LIMIT = int(os.getenv("GLOBAL_DAILY_CHAT_LIMIT", "30"))

# Persist global daily chat count so restarts don't reset the free-tier budget.
RATE_LIMIT_DB_PATH = Path(os.getenv("RATE_LIMIT_DB_PATH", str(DATA_DIR / "rate_limit.db")))

# Number of trusted reverse proxies sitting directly in front of FastAPI.
# 0 (default) ignores X-Forwarded-For completely; set to 1 on Render, 2 behind CDN + LB.
TRUSTED_PROXY_COUNT = max(0, int(os.getenv("TRUSTED_PROXY_COUNT", "0")))

# Throttle brute-force guesses against X-API-Key on admin endpoints.
ADMIN_MAX_FAILURES = int(os.getenv("ADMIN_MAX_FAILURES", "5"))
ADMIN_LOCKOUT_SECONDS = int(os.getenv("ADMIN_LOCKOUT_SECONDS", "900"))

# Strict PDF ingestion caps to guard against zip-bomb / huge-text PDFs.
MAX_PDF_PAGES = int(os.getenv("MAX_PDF_PAGES", "100"))
MAX_EXTRACTED_CHARS = int(os.getenv("MAX_EXTRACTED_CHARS", "300000"))
MAX_CHUNKS_PER_FILE = int(os.getenv("MAX_CHUNKS_PER_FILE", "500"))
MAX_DOCUMENTS = int(os.getenv("MAX_DOCUMENTS", "10"))
MAX_TOTAL_STORAGE_MB = int(os.getenv("MAX_TOTAL_STORAGE_MB", "50"))
MAX_TOTAL_STORAGE_BYTES = MAX_TOTAL_STORAGE_MB * 1024 * 1024
