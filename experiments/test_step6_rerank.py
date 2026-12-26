"""Step 6 experiment: cross-encoder reranker (candidate pool=30 -> top 5)."""
import ctypes
import ctypes.wintypes
import json
import sys
import time
from sentence_transformers import CrossEncoder

sys.path.insert(0, ".")
from ingest import get_embedder
from retrieve import retrieve_chunks


def rss_mb() -> float:
    """Read current process working-set memory (MB) on Windows without psutil."""
    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.wintypes.DWORD),
            ("PageFaultCount", ctypes.wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]
    pmc = PROCESS_MEMORY_COUNTERS()
    pmc.cb = ctypes.sizeof(pmc)
    ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
    return pmc.WorkingSetSize / (1024 * 1024)


def main():
    get_embedder()
    mem_before = rss_mb()
    t_load = time.perf_counter()
    reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    load_s = time.perf_counter() - t_load
    mem_after = rss_mb()
    print(f"Reranker loaded in {load_s:.2f}s | RSS before={mem_before:.1f} MB -> after={mem_after:.1f} MB (+{mem_after - mem_before:.1f} MB)")

    qs = json.loads(open("eval/questions.json", encoding="utf-8").read())
    ks = (1, 3, 4, 5, 6, 8, 20, 30)
    rows = []
    rerank_ms_list = []
    for i, item in enumerate(qs, 1):
        exp = item.get("expected_page")
        exp = [] if exp is None else (exp if isinstance(exp, list) else [exp])
        mc = item.get("must_contain")
        terms = [] if not mc else [t.lower() for t in (mc if isinstance(mc, list) else [mc])]

        t0 = time.perf_counter()
        cands = retrieve_chunks(item["question"], top_k=30, source_file=item["file"])
        ret_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        pairs = [(item["question"], c["text"]) for c in cands]
        scores = reranker.predict(pairs, show_progress_bar=False)
        for c, s in zip(cands, scores):
            c["rerank_score"] = round(float(s), 4)
        ranked = sorted(cands, key=lambda c: c["rerank_score"], reverse=True)
        rr_ms = (time.perf_counter() - t1) * 1000.0
        rerank_ms_list.append(rr_ms)

        pages = [c["page"] for c in ranked]
        texts = [c["text"].lower() for c in ranked]
        hits = {str(k): all(p in pages[:k] for p in exp) for k in ks} if exp else {}
        mc_hits = {str(k): all(t in " ".join(texts[:k]) for t in terms) for k in ks} if terms else {}
        rows.append({
            "id": i, "file": item["file"], "split": item.get("split", "tune"),
            "question": item["question"], "expected_pages": exp,
            "top1_similarity": cands[0]["similarity"] if cands else 0.0,
            "top1_rerank": ranked[0]["rerank_score"] if ranked else 0.0,
            "retrieved_pages@8": pages[:8], "hits_at_k": hits,
            "must_contain_hit_at_k": mc_hits,
            "retrieval_ms": round(ret_ms + rr_ms, 1),
            "rerank_ms": round(rr_ms, 1),
        })

    def summarize(rs):
        ans = [r for r in rs if r["expected_pages"]]
        mc = [r for r in rs if r["must_contain_hit_at_k"]]
        out = {
            "count": len(rs), "answerable": len(ans),
            "avg_retrieval_ms": round(sum(r["retrieval_ms"] for r in rs) / len(rs), 1),
            "avg_rerank_ms": round(sum(r["rerank_ms"] for r in rs) / len(rs), 1),
        }
        for k in ks:
            out[f"hit_rate@{k}"] = round(sum(1 for r in ans if r["hits_at_k"][str(k)]) / len(ans), 3)
            out[f"chunk_hit@{k}"] = round(sum(1 for r in mc if r["must_contain_hit_at_k"][str(k)]) / len(mc), 3)
        return out

    summary = {
        "rss_before_mb": round(mem_before, 1),
        "rss_after_mb": round(mem_after, 1),
        "rss_delta_mb": round(mem_after - mem_before, 1),
        "all": summarize(rows),
        "tune": summarize([r for r in rows if r["split"] != "holdout"]),
        "holdout": summarize([r for r in rows if r["split"] == "holdout"]),
    }
    open("eval/results_step6_rerank.json", "w", encoding="utf-8").write(json.dumps({"summary": summary, "results": rows}, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
