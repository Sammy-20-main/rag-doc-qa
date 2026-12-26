"""Pydantic schemas for FastAPI request validation and response contracts.

Defining explicit models powers FastAPI's automatic /docs UI and catches
bad inputs (like a missing question or invalid k) before our logic runs.
"""

from pydantic import BaseModel, Field


class UploadResponse(BaseModel):
    filename: str
    chunks_added: int
    message: str


class ChatRequest(BaseModel):
    # min_length=1 rejects empty strings with a clear 422 validation error.
    question: str = Field(..., min_length=1, max_length=2000, description="Question to ask about your PDFs")
    k: int | None = Field(default=None, ge=1, le=20, description="Optional override for top-k chunks")
    file: str | None = Field(default=None, description="Optional PDF filename to scope retrieval")


class SourceChunk(BaseModel):
    file: str
    page: int
    similarity: float
    text: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceChunk]


class DocumentInfo(BaseModel):
    file: str
    chunks: int


class DocumentsResponse(BaseModel):
    documents: list[DocumentInfo]


class DeleteResponse(BaseModel):
    file: str
    chunks_deleted: int
    message: str


class StatusResponse(BaseModel):
    uploads_enabled: bool
    daily_remaining: int
    demo_mode: bool
