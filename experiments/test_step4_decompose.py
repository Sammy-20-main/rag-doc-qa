"""Step 4 experiment: test query decomposition (temp=0) on top of 800/160."""
import json
import re
import sys
import time
from groq import Groq

sys.path.insert(0, ".")
import config
from retrieve import retrieve_chunks

DECOMPOSE_PROMPT = (
    "Split a compound multi-part question into 2 to 4 short, self-contained "
    "search queries so each distinct fact can be retrieved separately. "
    "If the question asks only one thing, return a 1-item list. "
    'Respond ONLY with a JSON array of strings, e.g. ["q1", "q2"].'
)


def looks_multipart(q: str) -> bool:
    ql = q.lower()
    return (
        q.count("?") > 1
        or (len(q) > 90 and (" and " in ql or " versus " in ql or ", " in ql))
        or (" and " in ql and any(w in ql for w in ("when ", "where ", "how much", "how many", "what is", "what was")))
    )


def decompose(client: Groq, q: str) -> list[str]:
    if not looks_multipart(q):
        return [q]
    resp = client.chat.completions.create(
        model=config.LLM_MODEL,
        messages=[{"role": "system", "content": DECOMPOSE_PROMPT}, {"role": "user", "content": q}],
        temperature=0,
    )
    raw = (resp.choices[0].message.content or "").strip()
    raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        parts = [p.strip() for p in json.loads(raw) if isinstance(p, str) and p.strip()]
        return parts[:4] if parts else [q]
    except Exception:
        return [q]


def retrieve_decomposed(client: Groq, q: str, top_k: int, source_file: str) -> tuple[list[dict], list[str]]:
    subqs = decompose(client, q)
    if len(subqs) == 1:
        return retrieve_chunks(q, top_k=top_k, source_file=source_file), subqs
    # Interleave round-robin across sub-questions so every part gets fair top-k slots.
    lists = [retrieve_chunks(sq, top_k=top_k, source_file=source_file) for sq in subqs]
    seen, merged = set(), []
    max_len = max(len(lst) for lst in lists)
    for rank in range(max_len):
        for lst in lists:
            if rank < len(lst):
                c = lst[rank]
                key = (c["source"], c["page"], c["chunk_index"])
                if key not in seen:
                    seen.add(key)
                    merged.append(c)
    return merged[:top_k], subqs


def main():
    client = Groq(api_key=config.GROQ_API_KEY)
    qs = json.loads(open("eval/questions.json", encoding="utf-8").read())
    ks = (1, 3, 4, 5, 6, 8, 20, 30)
    rows = []
    for i, item in enumerate(qs, 1):
        exp = item.get("expected_page")
        exp = [] if exp is None else (exp if isinstance(exp, list) else [exp])
        mc = item.get("must_contain")
        terms = [] if not mc else [t.lower() for t in (mc if isinstance(mc, list) else [mc])]
        t0 = time.perf_counter()
        chunks, subqs = retrieve_decomposed(client, item["question"], 30, item["file"])
        ms = (time.perf_counter() - t0) * 1000.0
        pages = [c["page"] for c in chunks]
        texts = [c["text"].lower() for c in chunks]
        hits = {str(k): all(p in pages[:k] for p in exp) for k in ks} if exp else {}
        mc_hits = {str(k): all(t in " ".join(texts[:k]) for t in terms) for k in ks} if terms else {}
        if len(subqs) > 1 or i in (5, 6, 15):
            print(f"Q{i:2d} subqs ({len(subqs)}): {subqs} ({ms:.0f} ms)")
            if terms:
                print(f"    chunk(1/3/4/5/6/8): {'/'.join('T' if mc_hits[str(k)] else 'F' for k in (1,3,4,5,6,8))}")
        rows.append({
            "id": i, "file": item["file"], "split": item.get("split", "tune"),
            "question": item["question"], "expected_pages": exp,
            "top1_similarity": chunks[0]["similarity"] if chunks else 0.0,
            "retrieved_pages@8": pages[:8], "hits_at_k": hits,
            "must_contain_hit_at_k": mc_hits, "retrieval_ms": round(ms, 1),
            "subqueries": subqs,
        })

    def summarize(rs):
        ans = [r for r in rs if r["expected_pages"]]
        mc = [r for r in rs if r["must_contain_hit_at_k"]]
        out = {"count": len(rs), "answerable": len(ans), "avg_retrieval_ms": round(sum(r["retrieval_ms"] for r in rs) / len(rs), 1)}
        for k in ks:
            out[f"hit_rate@{k}"] = round(sum(1 for r in ans if r["hits_at_k"][str(k)]) / len(ans), 3)
            out[f"chunk_hit@{k}"] = round(sum(1 for r in mc if r["must_contain_hit_at_k"][str(k)]) / len(mc), 3)
        return out

    summary = {
        "all": summarize(rows),
        "tune": summarize([r for r in rows if r["split"] != "holdout"]),
        "holdout": summarize([r for r in rows if r["split"] == "holdout"]),
    }
    open("eval/results_step4_decompose.json", "w", encoding="utf-8").write(json.dumps({"summary": summary, "results": rows}, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
