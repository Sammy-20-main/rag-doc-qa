"""PDF ingestion pipeline: extract text, chunk it, embed it, and upsert.

Separated from the CLI so FastAPI can call ingest_pdf() directly.
Supports EMBEDDING_BACKEND=torch (default) or onnx with lazy imports so the
onnx path never imports torch or sentence_transformers.
"""

from collections import Counter
from pathlib import Path
import re
import chromadb
from pypdf import PdfReader
import config

_embedders: dict[str, object] = {}


def _resolve_backend(backend: str | None = None) -> str:
    selected = (config.EMBEDDING_BACKEND if backend is None else backend).strip().lower()
    if selected not in {"torch", "onnx"}:
        raise ValueError(f"Unsupported EMBEDDING_BACKEND='{selected}'. Use 'torch' or 'onnx'.")
    return selected


class _OnnxEmbedder:
    """Thin adapter around Chroma's ONNXMiniLM_L6_V2 matching .encode()."""

    def __init__(self):
        # Lazy imports keep torch/sentence_transformers completely unloaded in onnx mode.
        import numpy as np
        from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

        self._np = np
        self._ef = ONNXMiniLM_L6_V2()

    def encode(self, texts: list[str], show_progress_bar: bool = False):
        del show_progress_bar
        return self._np.asarray(self._ef(texts), dtype=self._np.float32)


def get_embedder(backend: str | None = None):
    """Cache and reuse the embedding model per backend so it loads only once."""
    selected = _resolve_backend(backend)
    if selected not in _embedders:
        if selected == "onnx":
            _embedders[selected] = _OnnxEmbedder()
        else:
            # Lazy import so EMBEDDING_BACKEND=onnx never touches torch or sentence_transformers.
            from sentence_transformers import SentenceTransformer

            _embedders[selected] = SentenceTransformer(config.EMBEDDING_MODEL)
    return _embedders[selected]


def _verify_collection_backend(collection: chromadb.Collection, expected_backend: str) -> None:
    """Fail loudly if a non-empty index was built with a different embedding backend."""
    if collection.count() == 0:
        return
    meta = collection.metadata or {}
    # Legacy indexes created before this tag was stored were built with torch.
    stored = meta.get("embedding_backend", "torch")
    if stored != expected_backend:
        raise RuntimeError(
            f"Collection '{config.COLLECTION_NAME}' was built with embedding_backend='{stored}', "
            f"but EMBEDDING_BACKEND='{expected_backend}'. Rebuild the index before mixing backends."
        )


def get_collection(backend: str | None = None) -> chromadb.Collection:
    """Open the persistent ChromaDB collection configured for cosine distance.

    ChromaDB defaults to squared L2 distance. Explicitly setting hnsw:space
    to 'cosine' matches how all-MiniLM-L6-v2 is trained.
    """
    selected = _resolve_backend(backend)
    client = chromadb.PersistentClient(path=config.CHROMA_PATH)
    collection = client.get_or_create_collection(
        name=config.COLLECTION_NAME,
        metadata={"hnsw:space": "cosine", "embedding_backend": selected},
    )
    _verify_collection_backend(collection, selected)
    return collection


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


def _norm_line(line: str) -> str:
    """Normalize whitespace and digits so page numbers match across running headers."""
    return re.sub(r"\d+", "#", " ".join(line.split())).lower()


def strip_repeated_headers_footers(pages_text: list[str]) -> list[str]:
    """Drop header/footer lines repeated in the top/bottom 2 lines of >=50% of pages."""
    if len(pages_text) < 2:
        return pages_text
    edge_counts: Counter[str] = Counter()
    page_lines = [[ln.strip() for ln in t.splitlines() if ln.strip()] for t in pages_text]
    for lines in page_lines:
        edges = set(_norm_line(ln) for ln in (lines[:2] + lines[-2:]))
        edge_counts.update(edges)
    threshold = max(2, (len(pages_text) + 1) // 2)
    repeated = {ln for ln, cnt in edge_counts.items() if cnt >= threshold}
    if not repeated:
        return pages_text
    cleaned_pages = []
    for lines in page_lines:
        kept = [
            ln for idx, ln in enumerate(lines)
            if not ((idx < 2 or idx >= len(lines) - 2) and _norm_line(ln) in repeated)
        ]
        cleaned_pages.append("\n".join(kept))
    return cleaned_pages


def ingest_pdf(pdf_path: str | Path) -> int:
    """Read a PDF page by page, embed its chunks in batches of 16, and upsert into ChromaDB."""
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF not found: {path}")
    reader = PdfReader(str(path))
    raw_pages = [page.extract_text() or "" for page in reader.pages]
    # Remove running headers/footers before chunking so boilerplate doesn't dilute embeddings.
    clean_pages = strip_repeated_headers_footers(raw_pages)
    ids, texts, metadatas = [], [], []
    for page_num, page_text in enumerate(clean_pages, start=1):
        for idx, chunk in enumerate(chunk_text(page_text)):
            # Deterministic IDs make re-ingesting the same PDF idempotent.
            ids.append(f"{path.stem}_p{page_num}_c{idx}")
            texts.append(chunk)
            metadatas.append({"source": path.name, "page": page_num, "chunk_index": idx})
    if not texts:
        return 0
    # Compute embeddings BEFORE deleting old chunks so the window between
    # delete and upsert is just the two fast DB writes. Batch by 16 to cap peak RAM.
    embedder = get_embedder()
    batch_size = config.INDEX_BATCH_SIZE
    embeddings = []
    for i in range(0, len(texts), batch_size):
        embeddings.extend(embedder.encode(texts[i : i + batch_size], show_progress_bar=False).tolist())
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
