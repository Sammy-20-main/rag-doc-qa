"""PDF ingestion pipeline: extract text, chunk it, embed it, and upsert.

Separated from the CLI so FastAPI can call ingest_pdf() directly later.
"""

from collections import Counter
from pathlib import Path
import chromadb
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer
import config

_embedder: SentenceTransformer | None = None


def get_embedder() -> SentenceTransformer:
    """Cache and reuse the embedding model so it loads only once."""
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformer(config.EMBEDDING_MODEL)
    return _embedder


def get_collection() -> chromadb.Collection:
    """Open the persistent ChromaDB collection configured for cosine distance.

    ChromaDB defaults to squared L2 distance. Explicitly setting hnsw:space
    to 'cosine' matches how sentence-transformers models are trained.
    """
    client = chromadb.PersistentClient(path=config.CHROMA_PATH)
    return client.get_or_create_collection(
        name=config.COLLECTION_NAME, metadata={"hnsw:space": "cosine"}
    )


def chunk_text(text: str, size: int = config.CHUNK_SIZE, overlap: int = config.CHUNK_OVERLAP) -> list[str]:
    """Split text into overlapping windows that start and end on whole words."""
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    chunks, start = [], 0
    while start < len(cleaned):
        end = start + size
        if end < len(cleaned):
            # Snap back to a space so we do not cut words in half at the end.
            split_at = cleaned.rfind(" ", start, end)
            if split_at > start:
                end = split_at
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        next_start = end - overlap
        # Snap forward to the next space so overlapping chunks never start mid-word.
        if 0 < next_start < len(cleaned) and cleaned[next_start - 1] != " ":
            word_start = cleaned.find(" ", next_start)
            next_start = word_start + 1 if word_start != -1 else end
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
    # Compute embeddings BEFORE deleting old chunks so the window between
    # delete and upsert is just the two fast DB writes.
    embeddings = get_embedder().encode(texts, show_progress_bar=False).tolist()
    collection = get_collection()
    # Delete stale chunks for this filename before upsert so shrunk re-uploads stay clean.
    collection.delete(where={"source": path.name})
    collection.upsert(ids=ids, documents=texts, embeddings=embeddings, metadatas=metadatas)
    return len(texts)


def delete_document(filename: str) -> tuple[int, bool]:
    """Delete a document's chunks from ChromaDB and its PDF from data/."""
    # Path(...).name blocks path-traversal names like ../../secret.
    safe_name = Path(filename).name
    collection = get_collection()
    existing_ids = collection.get(where={"source": safe_name}, include=[])["ids"]
    if existing_ids:
        collection.delete(ids=existing_ids)
    pdf_path = config.DATA_DIR / safe_name
    removed_file = pdf_path.is_file()
    if removed_file:
        pdf_path.unlink()
    return len(existing_ids), removed_file


def list_documents() -> list[dict]:
    """Return unique ingested PDF filenames and their chunk counts."""
    metadatas = get_collection().get(include=["metadatas"])["metadatas"] or []
    counts = Counter(m.get("source", "unknown") for m in metadatas)
    return [{"file": name, "chunks": count} for name, count in sorted(counts.items())]
