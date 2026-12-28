"""FastAPI backend wrapping the reusable Milestone 1 RAG modules."""

from contextlib import asynccontextmanager
import threading
import time
from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from groq import RateLimitError
from pypdf.errors import PdfReadError

import config
from generate import generate_answer
from ingest import delete_document, get_embedder, ingest_pdf, list_documents
from retrieve import retrieve_chunks
from schemas import (
    ChatRequest,
    ChatResponse,
    DeleteResponse,
    DocumentInfo,
    DocumentsResponse,
    SourceChunk,
    StatusResponse,
    UploadResponse,
)
from security import (
    get_client_ip,
    logger,
    rate_limiter,
    require_admin,
    sanitize_pdf_filename,
    uploads_enabled,
    validate_pdf_bytes,
)


_warmup_done = threading.Event()


def _warmup_embedder() -> None:
    """Load the embedding model and run one dummy inference off the main startup path."""
    t0 = time.perf_counter()
    try:
        embedder = get_embedder()
        if embedder is not None:
            embedder.encode(["warmup"], show_progress_bar=False)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        logger.info("Embedder warm-up completed in %.1f ms", elapsed_ms)
    except Exception as exc:
        logger.warning("Embedder warm-up failed type=%s", type(exc).__name__)
    finally:
        _warmup_done.set()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Warm the embedder in a background thread so /status responds immediately."""
    _warmup_done.clear()
    thread = threading.Thread(target=_warmup_embedder, name="embedder-warmup", daemon=True)
    thread.start()
    yield


# Disable interactive API docs/schema in public DEMO_MODE to shrink attack surface.
app = FastAPI(
    title="RAG Document Q&A API",
    lifespan=lifespan,
    docs_url=None if config.DEMO_MODE else "/docs",
    redoc_url=None if config.DEMO_MODE else "/redoc",
    openapi_url=None if config.DEMO_MODE else "/openapi.json",
)

# Origins come strictly from ALLOWED_ORIGINS (wildcards stripped in config.py).
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
    # Expose Retry-After so the browser JS can display the wait time on 429s.
    expose_headers=["Retry-After"],
)


@app.middleware("http")
async def safe_request_log(request: Request, call_next):
    """Log request metadata only (method, path, status, timing, client IP) — never bodies, question text, or auth headers."""
    client_ip = get_client_ip(request)
    t0 = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    logger.info(
        "%s %s ip=%s status=%s ms=%.1f",
        request.method,
        request.url.path,
        client_ip,
        response.status_code,
        elapsed_ms,
    )
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    """Never leak stack traces or internal exception details to callers."""
    logger.error("Unhandled error type=%s", type(exc).__name__)
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


# Plain def because status checks are synchronous reads of limiter state.
@app.get("/status", response_model=StatusResponse)
def get_status(request: Request):
    return StatusResponse(
        uploads_enabled=uploads_enabled(),
        daily_remaining=rate_limiter.daily_remaining(get_client_ip(request)),
        demo_mode=config.DEMO_MODE,
    )


# Admin-only diagnostic endpoint to verify TRUSTED_PROXY_COUNT post-deploy.
# Disabled (403) when ADMIN_API_KEY is unset; allowed in DEMO_MODE when keyed.
@app.get("/admin/debug/ip")
def debug_ip(request: Request, x_api_key: str | None = Header(default=None)):
    require_admin(x_api_key, get_client_ip(request), allow_in_demo=True)
    return {
        "x_forwarded_for": ", ".join(request.headers.getlist("x-forwarded-for")),
        "client_ip": get_client_ip(request),
        "trusted_proxy_count": config.TRUSTED_PROXY_COUNT,
    }


# Plain def (not async def) so FastAPI runs blocking PDF/embedding work in a threadpool.
@app.post("/upload", response_model=UploadResponse)
def upload_pdf(request: Request, file: UploadFile = File(...), x_api_key: str | None = Header(default=None)):
    require_admin(x_api_key, get_client_ip(request))
    safe_name = sanitize_pdf_filename(file.filename)

    # Read at most MAX_UPLOAD_BYTES + 1 so oversized uploads fail without loading all into RAM.
    data = file.file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"File exceeds {config.MAX_UPLOAD_MB} MB limit.")

    validate_pdf_bytes(data, safe_name, list_documents())

    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    dest = config.DATA_DIR / safe_name
    dest.write_bytes(data)

    try:
        chunks_added = ingest_pdf(dest)
    except PdfReadError:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Invalid or corrupted PDF file.")

    if chunks_added == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="PDF contains no selectable text (empty or scanned).")

    return UploadResponse(filename=safe_name, chunks_added=chunks_added, message="PDF ingested successfully.")


# Plain def (not async def) so blocking embedding and Groq calls don't stall the event loop.
@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, request: Request):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be blank.")

    client_ip = get_client_ip(request)
    allowed, retry_after, reason = rate_limiter.check_and_record(client_ip)
    if not allowed:
        return JSONResponse(
            status_code=429,
            content={"detail": reason},
            headers={"Retry-After": str(retry_after)},
        )

    logger.info("chat q_len=%d", len(question))
    top_k = req.k if req.k is not None else config.TOP_K
    try:
        chunks = retrieve_chunks(question, top_k=top_k, source_file=req.file)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    try:
        answer = generate_answer(question, chunks)
    except RateLimitError:
        return JSONResponse(
            status_code=429,
            content={"detail": "The LLM provider rate limit was reached. Please wait a moment and retry."},
            headers={"Retry-After": "60"},
        )
    except ValueError:
        raise HTTPException(status_code=503, detail="The LLM service is not configured on the server.")
    except Exception as exc:
        logger.error("LLM call failed type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="The LLM service is temporarily unavailable.")

    sources = [
        SourceChunk(file=c["source"], page=c["page"], similarity=c["similarity"], text=c["text"])
        for c in chunks
    ]
    return ChatResponse(answer=answer, sources=sources)


# Plain def (not async def) because ChromaDB reads are synchronous disk I/O.
@app.get("/documents", response_model=DocumentsResponse)
def get_documents():
    docs = [DocumentInfo(**d) for d in list_documents()]
    return DocumentsResponse(documents=docs)


# Plain def (not async def) because ChromaDB deletion and file unlink are blocking I/O.
@app.delete("/documents/{file}", response_model=DeleteResponse)
def remove_document(file: str, request: Request, x_api_key: str | None = Header(default=None)):
    require_admin(x_api_key, get_client_ip(request))
    safe_name = sanitize_pdf_filename(file)
    chunks_deleted, removed_file = delete_document(safe_name)
    if chunks_deleted == 0 and not removed_file:
        raise HTTPException(status_code=404, detail=f"Document not found: '{safe_name}'.")
    return DeleteResponse(
        file=safe_name,
        chunks_deleted=chunks_deleted,
        message="Document deleted successfully.",
    )
