"""Security helpers: admin auth, rate limiting, PDF validation, and safe logging.

Kept separate from retrieve.py, ingest.py, and generate.py so RAG evaluation
code stays untouched while public API endpoints are hardened.
"""

import hmac
import io
import logging
import re
import threading
import time
from collections import deque
from pathlib import Path
from fastapi import HTTPException
from pypdf import PdfReader
from pypdf.errors import PdfReadError

import config

logger = logging.getLogger("rag_api")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_MINUTE_SEC = 60.0
_DAY_SEC = 86400.0


def uploads_enabled() -> bool:
    """Uploads/deletes are enabled only outside demo mode AND when ADMIN_API_KEY is set."""
    return (not config.DEMO_MODE) and bool(config.ADMIN_API_KEY)


def require_admin(x_api_key: str | None) -> None:
    """Enforce constant-time X-API-Key auth; fail closed (403) when disabled."""
    if config.DEMO_MODE:
        raise HTTPException(
            status_code=403,
            detail="Uploads and deletions are disabled in read-only demo mode.",
        )
    if not config.ADMIN_API_KEY:
        raise HTTPException(
            status_code=403,
            detail="Uploads and deletions are disabled (ADMIN_API_KEY is not configured).",
        )
    # hmac.compare_digest prevents timing attacks on secret comparison.
    if not x_api_key or not hmac.compare_digest(x_api_key, config.ADMIN_API_KEY):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key header.")


def sanitize_pdf_filename(raw_name: str | None) -> str:
    """Reject path traversal or sneaky filenames and return a safe .pdf basename."""
    if not raw_name or "\x00" in raw_name:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    # Reject explicit separators or parent-directory traversal attempts.
    if "/" in raw_name or "\\" in raw_name or ".." in raw_name:
        raise HTTPException(status_code=400, detail="Invalid filename (path characters not allowed).")
    base = Path(raw_name).name.strip()
    if not base.lower().endswith(".pdf") or len(base) <= 4:
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    if len(cleaned) <= 4 or len(cleaned) > 120:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    return cleaned


def validate_pdf_bytes(data: bytes, target_name: str, existing_docs: list[dict]) -> None:
    """Validate magic bytes, page/text/chunk limits, and library storage caps."""
    if not data.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="File does not appear to be a valid PDF.")

    existing_names = {d["file"] for d in existing_docs}
    if target_name not in existing_names and len(existing_docs) >= config.MAX_DOCUMENTS:
        raise HTTPException(
            status_code=400,
            detail=f"Document limit reached ({config.MAX_DOCUMENTS} files). Delete one first.",
        )

    total_existing = sum(
        p.stat().st_size
        for p in (config.DATA_DIR.glob("*.pdf") if config.DATA_DIR.exists() else [])
        if p.name != target_name
    )
    if total_existing + len(data) > config.MAX_TOTAL_STORAGE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Total storage limit exceeded ({config.MAX_TOTAL_STORAGE_MB} MB).",
        )

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise HTTPException(status_code=400, detail="Encrypted PDFs are not supported.")
        if len(reader.pages) > config.MAX_PDF_PAGES:
            raise HTTPException(
                status_code=400,
                detail=f"PDF exceeds the {config.MAX_PDF_PAGES}-page limit.",
            )
        total_chars = 0
        estimated_chunks = 0
        step = max(1, config.CHUNK_SIZE - config.CHUNK_OVERLAP)
        for page in reader.pages:
            txt = " ".join((page.extract_text() or "").split())
            total_chars += len(txt)
            if total_chars > config.MAX_EXTRACTED_CHARS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Extracted text exceeds the {config.MAX_EXTRACTED_CHARS:,}-character limit.",
                )
            if txt:
                estimated_chunks += max(1, (len(txt) + step - 1) // step)
        if estimated_chunks == 0:
            raise HTTPException(
                status_code=400,
                detail="PDF contains no selectable text (empty or scanned).",
            )
        if estimated_chunks > config.MAX_CHUNKS_PER_FILE:
            raise HTTPException(
                status_code=400,
                detail=f"PDF exceeds the {config.MAX_CHUNKS_PER_FILE}-chunk limit per file.",
            )
    except PdfReadError:
        raise HTTPException(status_code=400, detail="Invalid or corrupted PDF file.")


class ChatRateLimiter:
    """Thread-safe in-memory sliding-window limiter (per-IP + global daily budget)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._ip_hits: dict[str, deque[float]] = {}
        self._global_hits: deque[float] = deque()

    def _prune(self, dq: deque[float], cutoff: float) -> None:
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def reset(self) -> None:
        with self._lock:
            self._ip_hits.clear()
            self._global_hits.clear()

    def daily_remaining(self) -> int:
        now = time.monotonic()
        with self._lock:
            self._prune(self._global_hits, now - _DAY_SEC)
            return max(0, config.GLOBAL_DAILY_CHAT_LIMIT - len(self._global_hits))

    def check_and_record(self, client_ip: str) -> tuple[bool, int, str]:
        now = time.monotonic()
        with self._lock:
            self._prune(self._global_hits, now - _DAY_SEC)
            ip_dq = self._ip_hits.setdefault(client_ip, deque())
            self._prune(ip_dq, now - _DAY_SEC)

            if len(self._global_hits) >= config.GLOBAL_DAILY_CHAT_LIMIT:
                retry = max(1, int(self._global_hits[0] + _DAY_SEC - now))
                return False, retry, "Global daily chat limit reached. Please try again later."

            min_hits = [t for t in ip_dq if t > now - _MINUTE_SEC]
            if len(min_hits) >= config.CHAT_RATE_LIMIT_PER_MIN:
                retry = max(1, int(min_hits[0] + _MINUTE_SEC - now))
                return False, retry, "Too many requests per minute. Please slow down and try again."

            if len(ip_dq) >= config.CHAT_RATE_LIMIT_PER_DAY:
                retry = max(1, int(ip_dq[0] + _DAY_SEC - now))
                return False, retry, "Daily chat limit reached for your IP. Please try again tomorrow."

            self._global_hits.append(now)
            ip_dq.append(now)
            return True, 0, ""


rate_limiter = ChatRateLimiter()
