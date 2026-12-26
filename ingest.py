"""PDF ingestion pipeline: extract text, chunk it, embed it, and upsert.

Separated from the CLI so FastAPI can call ingest_pdf() directly later.
"""

from pathlib import Path
import chromadb
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer

import config

_embedder: SentenceTransformer | None = None


def get_embedder() -> SentenceTransformer:
    """Lazy-load the embedding model so CLI help/errors stay fast."""
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformer(config.EMBEDDING_MODEL)
    return _embedder


def get_collection() -> chromadb.Collection:
    """Open the persistent ChromaDB collection configured for cosine distance.

    ChromaDB defaults to squared L2 distance. Explicitly setting hnsw:space
    to 'cosine' ensures vector similarity compares angle/direction, which
    matches how sentence-transformers models are trained and evaluated.
    """
    client = chromadb.PersistentClient(path=config.CHROMA_PATH)
    return client.get_or_create_collection(
        name=config.COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def chunk_text(text: str, size: int = config.CHUNK_SIZE, overlap: int = config.CHUNK_OVERLAP) -> list[str]:
    """Split text into overlapping windows, preferring sentence/word breaks."""
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    chunks, start = [], 0
    while start < len(cleaned):
        end = start + size
        if end < len(cleaned):
            # Snap back to a space so we do not cut words in half mid-embedding.
            split_at = cleaned.rfind(" ", start, end)
            if split_at > start:
                end = split_at
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        # Advance with overlap so boundary context appears in both adjacent chunks.
        next_start = end - overlap
        start = next_start if next_start > start else end
    return chunks


def ingest_pdf(pdf_path: str | Path) -> int:
    """Read a PDF page by page, embed its chunks, and upsert into ChromaDB."""
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF not found: {path}")

    reader = PdfReader(str(path))
    ids, texts, metadatas = [], [], []
    for page_num, page in enumerate(reader.pages, start=1):
        for idx, chunk in enumerate(chunk_text(page.extract_text() or "")):
            # Deterministic IDs make re-ingesting the same PDF idempotent.
            ids.append(f"{path.stem}_p{page_num}_c{idx}")
            texts.append(chunk)
            metadatas.append({"source": path.name, "page": page_num, "chunk_index": idx})
    if not texts:
        return 0
    embeddings = get_embedder().encode(texts, show_progress_bar=False).tolist()
    # upsert updates existing IDs instead of crashing on duplicates like add() would.
    get_collection().upsert(ids=ids, documents=texts, embeddings=embeddings, metadatas=metadatas)
    return len(texts)
