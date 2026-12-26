"""FastAPI backend wrapping the reusable Milestone 1 RAG modules."""

from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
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
    UploadResponse,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Pre-load SentenceTransformer once at startup instead of on first request."""
    get_embedder()
    yield


app = FastAPI(title="RAG Document Q&A API", lifespan=lifespan)

# Origins come from ALLOWED_ORIGINS env var so deployments don't need code edits.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Plain def (not async def) so FastAPI runs blocking PDF/embedding work in a threadpool.
@app.post("/upload", response_model=UploadResponse)
def upload_pdf(file: UploadFile = File(...)):
    safe_name = Path(file.filename or "").name
    if not safe_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    # Read at most MAX_UPLOAD_BYTES + 1 so oversized uploads fail without loading all into RAM.
    data = file.file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"File exceeds {config.MAX_UPLOAD_MB} MB limit.")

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
def chat(req: ChatRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be blank.")

    top_k = req.k if req.k is not None else config.TOP_K
    try:
        chunks = retrieve_chunks(question, top_k=top_k, source_file=req.file)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    try:
        answer = generate_answer(question, chunks)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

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
def remove_document(file: str):
    safe_name = Path(file).name
    chunks_deleted, removed_file = delete_document(safe_name)
    if chunks_deleted == 0 and not removed_file:
        raise HTTPException(status_code=404, detail=f"Document not found: '{safe_name}'.")
    return DeleteResponse(
        file=safe_name,
        chunks_deleted=chunks_deleted,
        message="Document deleted successfully.",
    )
