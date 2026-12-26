"""Security helpers: client IP, admin auth/lockout, rate limiting, PDF checks, logging.

Kept separate from retrieve.py, ingest.py, and generate.py so RAG evaluation
code stays untouched while public API endpoints are hardened.
"""

import hmac
import io
import ipaddress
import logging
import re
import sqlite3
import threading
import time
from collections import deque
from pathlib import Path
from fastapi import HTTPException, Request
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


def get_client_ip(request: Request) -> str:
    """Return the caller IP safely, trusting X-Forwarded-For only from known proxies.

    With TRUSTED_PROXY_COUNT=0 (default), X-Forwarded-For is ignored so clients
    cannot spoof headers. With N trusted proxies, each proxy appends the peer IP
    it received from, so the right-most-untrusted entry is hops[-N].
    """
    direct = request.client.host if request.client else "unknown"
    proxy_count = config.TRUSTED_PROXY_COUNT
    if proxy_count <= 0:
        return direct

    # Join repeated X-Forwarded-For header lines to block header-splitting tricks.
    raw_lines = request.headers.getlist("x-forwarded-for")
    hops = [part.strip() for line in raw_lines for part in line.split(",") if part.strip()]
    if len(hops) < proxy_count:
        return direct

    candidate = hops[-proxy_count]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return direct


def uploads_enabled() -> bool:
    """Uploads/deletes are enabled only outside demo mode AND when ADMIN_API_KEY is set."""
    return (not config.DEMO_MODE) and bool(config.ADMIN_API_KEY)


class AdminAuthLimiter:
    """Per-IP failure tracker that locks out brute-force admin-key guesses."""

    def __init__(self):
        self._lock = threading.Lock()
        self._failures: dict[str, deque[float]] = {}
        self._locked_until: dict[str, float] = {}

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()
            self._locked_until.clear()

    def check_locked(self, client_ip: str) -> tuple[bool, int]:
        now = time.time()
        with self._lock:
            until = self._locked_until.get(client_ip, 0.0)
            if until > now:
                return True, max(1, int(until - now))
            if until:
                self._locked_until.pop(client_ip, None)
            return False, 0

    def record_failure(self, client_ip: str) -> bool:
        now = time.time()
        window_start = now - config.ADMIN_LOCKOUT_SECONDS
        with self._lock:
            dq = self._failures.setdefault(client_ip, deque())
            while dq and dq[0] <= window_start:
                dq.popleft()
            dq.append(now)
            if len(dq) >= config.ADMIN_MAX_FAILURES:
                self._locked_until[client_ip] = now + config.ADMIN_LOCKOUT_SECONDS
                dq.clear()
                logger.warning("Admin auth lockout triggered ip=%s", client_ip)
                return True
            return False

    def clear_failures(self, client_ip: str) -> None:
        with self._lock:
            self._failures.pop(client_ip, None)
            self._locked_until.pop(client_ip, None)


admin_auth_limiter = AdminAuthLimiter()


def require_admin(x_api_key: str | None, client_ip: str = "unknown", allow_in_demo: bool = False) -> None:
    """Enforce constant-time X-API-Key auth with per-IP lockout; fail closed (403)."""
    if config.DEMO_MODE and not allow_in_demo:
        raise HTTPException(
            status_code=403,
            detail="Uploads and deletions are disabled in read-only demo mode.",
        )
    if not config.ADMIN_API_KEY:
        raise HTTPException(
            status_code=403,
            detail="Uploads and deletions are disabled (ADMIN_API_KEY is not configured).",
        )

    locked, retry_after = admin_auth_limiter.check_locked(client_ip)
    if locked:
        raise HTTPException(
            status_code=429,
            detail="Too many failed admin authentication attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    # hmac.compare_digest prevents timing attacks on secret comparison.
    if not x_api_key or not hmac.compare_digest(x_api_key, config.ADMIN_API_KEY):
        admin_auth_limiter.record_failure(client_ip)
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key header.")

    admin_auth_limiter.clear_failures(client_ip)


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
    """Thread-safe sliding-window limiter with SQLite-persisted global daily budget.

    Per-IP windows stay in memory for simplicity; global daily hits persist to
    SQLite (wall-clock timestamps) so server restarts cannot reset the quota.
    Falls back cleanly to in-memory tracking if the DB path is not writable.
    """

    def __init__(self, db_path: Path | None = None):
        self._lock = threading.Lock()
        self._ip_hits: dict[str, deque[float]] = {}
        self._global_mem: deque[float] = deque()
        self._db_path: Path | None = None
        self._use_db = False
        self.set_db_path(config.RATE_LIMIT_DB_PATH if db_path is None else db_path)

    def set_db_path(self, db_path: Path | None) -> None:
        with self._lock:
            self._db_path = Path(db_path) if db_path is not None else None
            self._use_db = False
            if self._db_path is None:
                return
            try:
                self._db_path.parent.mkdir(parents=True, exist_ok=True)
                with sqlite3.connect(self._db_path, timeout=5) as conn:
                    conn.execute("CREATE TABLE IF NOT EXISTS global_chat_hits (ts REAL NOT NULL)")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_global_hits_ts ON global_chat_hits (ts)")
                self._use_db = True
            except (OSError, sqlite3.Error) as exc:
                logger.warning(
                    "Rate-limit DB unavailable at %s (%s); falling back to in-memory.",
                    self._db_path,
                    type(exc).__name__,
                )

    def _prune_mem(self, dq: deque[float], cutoff: float) -> None:
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def _load_global_hits(self, cutoff: float) -> tuple[int, float | None]:
        """Return (count, oldest_ts) of global hits after cutoff."""
        if self._use_db and self._db_path is not None:
            try:
                with sqlite3.connect(self._db_path, timeout=5) as conn:
                    conn.execute("DELETE FROM global_chat_hits WHERE ts <= ?", (cutoff,))
                    row = conn.execute(
                        "SELECT COUNT(*), MIN(ts) FROM global_chat_hits WHERE ts > ?",
                        (cutoff,),
                    ).fetchone()
                    return int(row[0]), row[1]
            except (OSError, sqlite3.Error) as exc:
                logger.warning("Rate-limit DB read failed (%s); switching to in-memory.", type(exc).__name__)
                self._use_db = False
        self._prune_mem(self._global_mem, cutoff)
        return len(self._global_mem), (self._global_mem[0] if self._global_mem else None)

    def _record_global_hit(self, now: float) -> None:
        if self._use_db and self._db_path is not None:
            try:
                with sqlite3.connect(self._db_path, timeout=5) as conn:
                    conn.execute("INSERT INTO global_chat_hits (ts) VALUES (?)", (now,))
                return
            except (OSError, sqlite3.Error) as exc:
                logger.warning("Rate-limit DB write failed (%s); switching to in-memory.", type(exc).__name__)
                self._use_db = False
        self._global_mem.append(now)

    def reset(self) -> None:
        with self._lock:
            self._ip_hits.clear()
            self._global_mem.clear()
            if self._use_db and self._db_path is not None:
                try:
                    with sqlite3.connect(self._db_path, timeout=5) as conn:
                        conn.execute("DELETE FROM global_chat_hits")
                except (OSError, sqlite3.Error):
                    self._use_db = False

    def daily_remaining(self, client_ip: str | None = None) -> int:
        """Return min(global remaining, visitor's per-IP daily remaining)."""
        now = time.time()
        cutoff = now - _DAY_SEC
        with self._lock:
            count, _ = self._load_global_hits(cutoff)
            global_rem = max(0, config.GLOBAL_DAILY_CHAT_LIMIT - count)
            if client_ip is None:
                return global_rem
            ip_dq = self._ip_hits.get(client_ip)
            if ip_dq is not None:
                self._prune_mem(ip_dq, cutoff)
                ip_count = len(ip_dq)
            else:
                ip_count = 0
            ip_rem = max(0, config.CHAT_RATE_LIMIT_PER_DAY - ip_count)
            return min(global_rem, ip_rem)

    def check_and_record(self, client_ip: str) -> tuple[bool, int, str]:
        now = time.time()
        with self._lock:
            global_count, global_oldest = self._load_global_hits(now - _DAY_SEC)
            ip_dq = self._ip_hits.setdefault(client_ip, deque())
            self._prune_mem(ip_dq, now - _DAY_SEC)

            if global_count >= config.GLOBAL_DAILY_CHAT_LIMIT:
                oldest = global_oldest if global_oldest is not None else now
                retry = max(1, int(oldest + _DAY_SEC - now))
                return False, retry, "Global daily chat limit reached. Please try again later."

            min_hits = [t for t in ip_dq if t > now - _MINUTE_SEC]
            if len(min_hits) >= config.CHAT_RATE_LIMIT_PER_MIN:
                retry = max(1, int(min_hits[0] + _MINUTE_SEC - now))
                return False, retry, "Too many requests per minute. Please slow down and try again."

            if len(ip_dq) >= config.CHAT_RATE_LIMIT_PER_DAY:
                retry = max(1, int(ip_dq[0] + _DAY_SEC - now))
                return False, retry, "Daily chat limit reached for your IP. Please try again tomorrow."

            self._record_global_hit(now)
            ip_dq.append(now)
            return True, 0, ""


rate_limiter = ChatRateLimiter()
