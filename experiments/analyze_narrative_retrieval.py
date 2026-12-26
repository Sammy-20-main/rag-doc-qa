"""Zero-API local benchmark for Experiments 1, 3, and 4.

Tests on story dev set (Q1, Q2, Q3, Q7) and 20-Q factual eval (eval/questions.json).
Never touches eval/questions_story_heldout.json and makes 0 Groq API calls.
"""

import json
import sys

sys.path.insert(0, ".")
import config
from ingest import get_collection
from retrieve import retrieve_chunks


def order_and_dedupe_overlap(chunks: list[dict]) -> list[dict]:
    """Sort by (source, page, chunk_index) and trim exact suffix/prefix overlaps."""
    ordered = sorted(chunks, key=lambda c: (c["source"], int(c["page"]), int(c["chunk_index"])))
    out = []
    for c in ordered:
        txt = c["text"]
        if out and out[-1]["source"] == c["source"] and out[-1]["page"] == c["page"] and int(c["chunk_index"]) == int(out[-1]["chunk_index"]) + 1:
            prev = out[-1]["text"]
            max_ov = min(len(prev), len(txt), config.CHUNK_OVERLAP + 60)
            ov = 0
            for n in range(max_ov, 10, -1):
                if prev.endswith(txt[:n]):
                    ov = n
                    break
            if ov:
                txt = txt[ov:].lstrip()
        if txt:
            out.append({**c, "text": txt})
    return out


def fetch_neighbors(chunks: list[dict], max_chars: int) -> list[dict]:
    """Add +/-1 adjacent chunks (same source & page) around retrieved hits, deduped and capped."""
    col = get_collection()
    if not chunks:
        return []
    src = chunks[0]["source"]
    all_rows = col.get(where={"source": src}, include=["documents", "metadatas"])
    by_key = {
        (m["source"], int(m["page"]), int(m["chunk_index"])): {
            "source": m["source"], "page": int(m["page"]),
            "chunk_index": int(m["chunk_index"]), "text": d, "similarity": 0.0,
        }
        for d, m in zip(all_rows["documents"], all_rows["metadatas"])
    }
    # Keep hits first in priority order, then expand +/-1 neighbors up to max_chars.
    seen, picked, total = set(), [], 0
    for c in chunks:
        k = (c["source"], int(c["page"]), int(c["chunk_index"]))
        if k not in seen and k in by_key:
            seen.add(k)
            picked.append({**c})
            total += len(c["text"])
    for c in chunks:
        for delta in (-1, 1):
            k = (c["source"], int(c["page"]), int(c["chunk_index"]) + delta)
            if k not in seen and k in by_key:
                cand = by_key[k]
                if total + len(cand["text"]) <= max_chars:
                    seen.add(k)
                    picked.append(cand)
                    total += len(cand["text"])
    return picked


def main() -> None:
    story_qs = json.loads(open("eval/story_questions.json", encoding="utf-8").read())
    fact_qs = json.loads(open("eval/questions.json", encoding="utf-8").read())

    print("=== STORY DEV SET (Q1, Q2, Q3, Q7) ===")
    for item in story_qs:
        qid, q, f, exp = item["id"], item["question"], item["file"], set(item["expected_pages"])
        base = retrieve_chunks(q, top_k=6, source_file=f)
        base_chars = sum(len(c["text"]) for c in base)
        dedup = order_and_dedupe_overlap(base)
        dedup_chars = sum(len(c["text"]) for c in dedup)

        k8 = retrieve_chunks(q, top_k=8, source_file=f)
        k8_dedup = order_and_dedupe_overlap(k8)
        budget = sum(len(c["text"]) for c in k8)

        nb = order_and_dedupe_overlap(fetch_neighbors(base, max_chars=budget))
        filtered = [c for c in retrieve_chunks(q, top_k=10, source_file=f) if len(c["text"]) >= 100][:6]
        filt_dedup = order_and_dedupe_overlap(filtered)

        print(f"\n{qid} (expected pages={sorted(exp)}):")
        print(f"  Base k=6         : pages={[c['page'] for c in base]} | miss={sorted(exp - {c['page'] for c in base})} | chars={base_chars}")
        print(f"  Exp1 order+dedup : pages={[c['page'] for c in dedup]} | miss={sorted(exp - {c['page'] for c in dedup})} | chars={dedup_chars} ({dedup_chars - base_chars:+d})")
        print(f"  Exp3 k=8         : pages={[c['page'] for c in k8_dedup]} | miss={sorted(exp - {c['page'] for c in k8_dedup})} | chars={sum(len(c['text']) for c in k8_dedup)}")
        print(f"  Exp3 +/-1 neigh  : pages={[c['page'] for c in nb]} | miss={sorted(exp - {c['page'] for c in nb})} | chars={sum(len(c['text']) for c in nb)}")
        print(f"  Exp4 minlen>=100 : pages={[c['page'] for c in filt_dedup]} | miss={sorted(exp - {c['page'] for c in filt_dedup})} | chars={sum(len(c['text']) for c in filt_dedup)}")

    print("\n=== CHECK MIN_CHUNK_LEN >= 100 ON ALL 3 PDFS ===")
    col = get_collection()
    for src in ("RAG_Test_Document.pdf", "Tuning_as_the_Tenant_-_RLS_index_advisor.pdf", "short story for rag system.pdf"):
        rows = col.get(where={"source": src}, include=["documents", "metadatas"])
        short = [(m["page"], len(d), d[:60]) for d, m in zip(rows["documents"], rows["metadatas"]) if len(d) < 100]
        print(f"  {src}: {len(short)}/{len(rows['documents'])} chunks < 100 chars -> {short}")

    print("\n=== 20-Q FACTUAL RETRIEVAL IMPACT OF MIN_CHUNK_LEN >= 100 (k=6) ===")
    ans = [q for q in fact_qs if q.get("expected_page") is not None]
    base_hits, filt_hits = 0, 0
    for i, q in enumerate(ans, 1):
        terms = [t.lower() for t in (q["must_contain"] if isinstance(q["must_contain"], list) else [q["must_contain"]])]
        b = retrieve_chunks(q["question"], top_k=6, source_file=q["file"])
        fl = [c for c in retrieve_chunks(q["question"], top_k=10, source_file=q["file"]) if len(c["text"]) >= 100][:6]
        bh = all(t in " ".join(c["text"].lower() for c in b) for t in terms)
        fh = all(t in " ".join(c["text"].lower() for c in fl) for t in terms)
        base_hits += bh
        filt_hits += fh
        if bh != fh:
            print(f"  Flip on Q{i}: {bh} -> {fh}")
    print(f"  Factual chunk@6: base={base_hits}/{len(ans)}, minlen>=100={filt_hits}/{len(ans)}")


if __name__ == "__main__":
    main()
