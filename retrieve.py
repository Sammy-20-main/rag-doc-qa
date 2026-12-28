"""Semantic retrieval: embed the user's question and query ChromaDB.

Optionally decomposes comparison/multi-entity questions behind the
DECOMPOSE_COMPARISONS env flag (default on locally; render.yaml keeps it false
for the public demo), with safe fallback to normal single-query retrieval on
any splitter error or rate limit.
"""

import json
import logging
import re

import config
from ingest import get_collection, get_embedder

logger = logging.getLogger("rag_api")

# Frozen comparison-trigger patterns (2026-12-26; see docs/dev-notes/TASKS.md).
# Bare "versus" is intentionally excluded so factual metric modifiers (e.g. Q15)
# do not trigger extra LLM calls.
_COMPARISON_PATTERNS = (
    re.compile(r"\bcompare\b", re.IGNORECASE),
    re.compile(r"\bcontrast\b", re.IGNORECASE),
    re.compile(r"\bsimilarities and differences\b", re.IGNORECASE),
    re.compile(r"\bdifferences between\b", re.IGNORECASE),
    re.compile(r"\bsimilarities between\b", re.IGNORECASE),
    re.compile(r"\bhow (?:does|do|did|is|are|was|were)\b.+\bdiffer from\b", re.IGNORECASE),
)

_DECOMPOSE_PROMPT = (
    "Split this comparison or multi-entity question into 2 to 3 short, self-contained "
    "search queries — one focused on each subject's actions, deception, warnings, and "
    'outcomes. Respond ONLY with a JSON array of 2 to 3 strings, e.g. ["q1", "q2"].'
)


def is_comparison_question(question: str) -> bool:
    """Return True when question matches a frozen comparison/multi-entity directive."""
    return any(pat.search(question) for pat in _COMPARISON_PATTERNS)


def _split_comparison_query(question: str) -> list[str]:
    """Ask the configured LLM (temp=0) for 2-3 sub-queries; return [] on any failure."""
    if not config.GROQ_API_KEY:
        logger.warning("Comparison decomposition skipped: GROQ_API_KEY unset.")
        return []
    try:
        from groq import Groq

        client = Groq(api_key=config.GROQ_API_KEY)
        resp = client.chat.completions.create(
            model=config.LLM_MODEL,
            messages=[
                {"role": "system", "content": _DECOMPOSE_PROMPT},
                {"role": "user", "content": question},
            ],
            temperature=0,
        )
        raw = (resp.choices[0].message.content or "").strip()
        cleaned = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        parsed = json.loads(cleaned)
        if not isinstance(parsed, list):
            return []
        subs = [s.strip() for s in parsed if isinstance(s, str) and s.strip()]
        return subs[:3] if len(subs) >= 2 else []
    except Exception as exc:
        # Never fail a user request or leak secrets on splitter errors (e.g., 429 or invalid JSON).
        logger.warning("Comparison decomposition fallback (%s).", type(exc).__name__)
        return []


def _query_once(collection, question: str, n_results: int, where: dict | None) -> list[dict]:
    """Embed one query string and return formatted ChromaDB hits."""
    query_vector = get_embedder().encode([question], show_progress_bar=False).tolist()
    raw = collection.query(
        query_embeddings=query_vector,
        n_results=n_results,
        where=where,
        include=["documents", "metadatas", "distances"],
    )
    results = []
    for doc, meta, dist in zip(raw["documents"][0], raw["metadatas"][0], raw["distances"][0]):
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


def _merge_round_robin(lists: list[list[dict]], max_chunks: int) -> list[dict]:
    """Interleave sub-query results, deduplicating by (source, page, chunk_index)."""
    if not lists:
        return []
    seen: set[tuple[str, int, int]] = set()
    merged: list[dict] = []
    max_len = max(len(lst) for lst in lists)
    for rank in range(max_len):
        for lst in lists:
            if rank >= len(lst):
                continue
            item = lst[rank]
            key = (str(item["source"]), int(item["page"]), int(item.get("chunk_index", 0)))
            if key not in seen:
                seen.add(key)
                merged.append(item)
                if len(merged) >= max_chunks:
                    return merged
    return merged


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

    if config.DECOMPOSE_COMPARISONS and is_comparison_question(question):
        subqueries = _split_comparison_query(question)
        if len(subqueries) >= 2:
            lists = [_query_once(collection, sq, n_results, where) for sq in subqueries]
            cap = min(config.DECOMPOSE_MAX_CHUNKS, total_stored)
            return _merge_round_robin(lists, max_chunks=cap)

    return _query_once(collection, question, n_results, where)
