"""Evaluation harness for Milestone 3 retrieval and answer quality.

Reads eval/questions.json without modifying it and fails loudly if any
referenced PDF is not ingested in ChromaDB.
"""

import argparse
import json
import sys
import time
from pathlib import Path
from groq import Groq

import config
from generate import generate_answer
from ingest import get_embedder, list_documents
from retrieve import retrieve_chunks

QUESTIONS_PATH = config.BASE_DIR / "eval" / "questions.json"
KS = (1, 3, 4, 5, 6, 8, 20, 30)
JUDGE_PROMPT = (
    "You are a strict grading judge. Compare the model answer to the expected answer "
    "for the given question. Respond ONLY with JSON: "
    '{"pass": true/false, "reasoning": "one concise sentence"}.'
)


def expected_pages(item: dict) -> list[int]:
    page = item.get("expected_page")
    if page is None:
        return []
    return page if isinstance(page, list) else [page]


def must_contain_terms(item: dict) -> list[str]:
    val = item.get("must_contain")
    if not val:
        return []
    return [t.lower() for t in (val if isinstance(val, list) else [val])]


def judge_answer(client: Groq, question: str, expected: str, actual: str) -> dict:
    """Use Groq at temperature=0 to grade answer faithfulness against expected_answer."""
    msg = f"Question: {question}\nExpected answer: {expected}\nModel answer: {actual}"
    resp = client.chat.completions.create(
        model=config.LLM_MODEL,
        messages=[{"role": "system", "content": JUDGE_PROMPT}, {"role": "user", "content": msg}],
        temperature=0,
    )
    raw = (resp.choices[0].message.content or "").strip()
    try:
        cleaned = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        data = json.loads(cleaned)
        return {"pass": bool(data.get("pass")), "reasoning": str(data.get("reasoning", ""))}
    except json.JSONDecodeError:
        return {"pass": False, "reasoning": f"Unparseable judge output: {raw[:160]}"}


def summarize(rows: list[dict], run_judge: bool) -> dict:
    ans = [r for r in rows if r["expected_pages"]]
    unans = [r for r in rows if not r["expected_pages"]]
    mc = [r for r in rows if r["must_contain_hit_at_k"]]
    out = {"count": len(rows), "answerable": len(ans), "unanswerable": len(unans)}
    for k in KS:
        out[f"hit_rate@{k}"] = round(sum(1 for r in ans if r["hits_at_k"][str(k)]) / len(ans), 3) if ans else None
        out[f"chunk_hit@{k}"] = round(sum(1 for r in mc if r["must_contain_hit_at_k"][str(k)]) / len(mc), 3) if mc else None
    out["avg_retrieval_ms"] = round(sum(r["retrieval_ms"] for r in rows) / len(rows), 1) if rows else 0.0
    if run_judge:
        out["answer_pass"] = f"{sum(1 for r in ans if r.get('judge', {}).get('pass'))}/{len(ans)}"
        out["unanswerable_pass"] = f"{sum(1 for r in unans if r.get('judge', {}).get('pass'))}/{len(unans)}"
        out["avg_total_ms"] = round(sum(r["total_ms"] for r in rows) / len(rows), 1) if rows else 0.0
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate RAG retrieval and answers")
    parser.add_argument("--questions", default="eval/questions.json", help="Questions JSON path")
    parser.add_argument("--out", default="eval/results_baseline.json", help="Output JSON path")
    parser.add_argument("--k", type=int, default=config.TOP_K, help="Chunks passed to LLM")
    parser.add_argument("--judge", action="store_true", help="Run full generation + LLM judge")
    args = parser.parse_args()

    items = json.loads(Path(args.questions).read_text(encoding="utf-8"))
    ingested = {d["file"] for d in list_documents()}
    missing = sorted({i["file"] for i in items if i["file"] not in ingested})
    if missing:
        sys.exit(f"ERROR: Eval file(s) not ingested in ChromaDB: {missing}")

    client = Groq(api_key=config.GROQ_API_KEY) if args.judge else None
    # Warm up the embedding model so Q1's cold load doesn't skew avg_retrieval_ms.
    get_embedder()
    rows = []
    for i, item in enumerate(items, start=1):
        exp = expected_pages(item)
        terms = must_contain_terms(item)
        t0 = time.perf_counter()
        chunks_max = retrieve_chunks(item["question"], top_k=max(max(KS), args.k), source_file=item["file"])
        ret_ms = (time.perf_counter() - t0) * 1000.0
        pages = [c["page"] for c in chunks_max]
        texts = [c["text"].lower() for c in chunks_max]
        hits = {str(k): all(p in pages[:k] for p in exp) for k in KS} if exp else {}
        mc_hits = {str(k): all(t in " ".join(texts[:k]) for t in terms) for k in KS} if terms else {}
        chunks_k = chunks_max[: args.k]
        row = {
            "id": i, "file": item["file"], "split": item.get("split", "tune"),
            "question": item["question"], "expected_pages": exp,
            "top1_similarity": chunks_max[0]["similarity"] if chunks_max else 0.0,
            "retrieved_pages@8": pages[:8], "hits_at_k": hits,
            "must_contain_hit_at_k": mc_hits, "retrieval_ms": round(ret_ms, 1), "skipped_llm": False,
        }
        if args.judge:
            row["skipped_llm"] = len(chunks_k) == 0
            t1 = time.perf_counter()
            actual = generate_answer(item["question"], chunks_k)
            gen_ms = (time.perf_counter() - t1) * 1000.0
            row["total_ms"] = round(ret_ms + gen_ms, 1)
            row["answer"] = actual
            row["judge"] = judge_answer(client, item["question"], item["expected_answer"], actual)
        rows.append(row)

    summary = {
        "k_for_llm": args.k,
        "all": summarize(rows, args.judge),
        "tune": summarize([r for r in rows if r["split"] != "holdout"], args.judge),
        "holdout": summarize([r for r in rows if r["split"] == "holdout"], args.judge),
    }
    Path(args.out).write_text(json.dumps({"summary": summary, "results": rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
