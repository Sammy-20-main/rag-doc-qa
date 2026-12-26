"""Semantic retrieval: embed the user's question and query ChromaDB."""

import config
from ingest import get_collection, get_embedder


def retrieve_chunks(
    question: str, top_k: int = config.TOP_K, source_file: str | None = None
) -> list[dict]:
    """Return the top_k most semantically similar chunks from ChromaDB.

    Uses the exact same embedding model and collection helper as ingest.py
    so question vectors live in the same vector space as document vectors.
    """
    collection = get_collection()
    where = {"source": source_file} if source_file else None
    if where:
        matching_count = len(collection.get(where=where, include=[])["ids"])
        if matching_count == 0:
            raise FileNotFoundError(f"Document not found: '{source_file}'. Check GET /documents.")
        total_stored = matching_count
    else:
        total_stored = collection.count()
        if total_stored == 0:
            return []

    # Guard against asking ChromaDB for more neighbors than exist in the scope.
    n_results = min(top_k, total_stored)
    query_vector = get_embedder().encode([question], show_progress_bar=False).tolist()

    raw = collection.query(
        query_embeddings=query_vector,
        n_results=n_results,
        where=where,
        include=["documents", "metadatas", "distances"],
    )

    results = []
    docs = raw["documents"][0]
    metas = raw["metadatas"][0]
    dists = raw["distances"][0]

    for doc, meta, dist in zip(docs, metas, dists):
        # With hnsw:space='cosine', Chroma returns cosine distance (0 = identical,
        # 2 = opposite), so similarity = 1 - distance is easier for humans to read.
        results.append({
            "text": doc,
            "source": meta.get("source", "unknown"),
            "page": meta.get("page", "?"),
            "chunk_index": meta.get("chunk_index", 0),
            "distance": round(dist, 4),
            "similarity": round(1.0 - dist, 4),
        })
    return results
