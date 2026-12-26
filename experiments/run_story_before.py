"""Run 3 full --judge passes on eval/questions_story_heldout.json (no setting changes).

Uses exponential backoff on Groq 429 / transient rate limits and counts exact API calls.
Saves results to eval/results_story_before.json.
"""

import json
import sys
import time
from pathlib import Path
from groq import Groq, RateLimitError

sys.path.insert(0, ".")
import config
from eval import JUDGE_PROMPT, expected_pages, must_contain_terms
from generate import generate_answer
from ingest import get_embedder, list_documents
from retrieve import retrieve_chunks

QUESTIONS_PATH = config.BASE_DIR / "eval" / "questions_story_heldout.json"
OUT_PATH = config.BASE_DIR / "eval" / "results_story_before.json"
RUNS = 3

api_calls = 0


def call_with_backoff(fn):
    """Call a Groq-backed function with exponential backoff on rate limits."""
    global api_calls
    delay = 2.0
    for attempt in range(1, 7):
        try:
            api_calls += 1
            return fn()
        except RateLimitError as exc:
            if attempt == 6:
                raise
            print(f"  [429 backoff #{attempt}] sleeping {delay:.1f}s: {exc}")
            time.sleep(delay)
            delay = min(delay * 2, 30.0)


def judge_once(client: Groq, question: str, expected: str, actual: str) -> dict:
    msg = f"Question: {question}\nExpected answer: {expected}\nModel answer: {actual}"

    def _call():
        return client.chat.completions.create(
            model=config.LLM_MODEL,
            messages=[{"role": "system", "content": JUDGE_PROMPT}, {"role": "user", "content": msg}],
            temperature=0,
        )

    resp = call_with_backoff(_call)
    raw = (resp.choices[0].message.content or "").strip()
    try:
        cleaned = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        data = json.loads(cleaned)
        return {"pass": bool(data.get("pass")), "reasoning": str(data.get("reasoning", ""))}
    except json.JSONDecodeError:
        return {"pass": False, "reasoning": f"Unparseable judge output: {raw[:160]}"}


def main() -> None:
    items = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    ingested = {d["file"] for d in list_documents()}
    missing = sorted({i["file"] for i in items if i["file"] not in ingested})
    if missing:
        sys.exit(f"ERROR: Eval file(s) not ingested: {missing}")

    get_embedder()
    client = Groq(api_key=config.GROQ_API_KEY)
    results = []

    for idx, item in enumerate(items, start=1):
        exp = expected_pages(item)
        terms = must_contain_terms(item)
        chunks = retrieve_chunks(item["question"], top_k=config.TOP_K, source_file=item["file"])
        union_text = " ".join(c["text"].lower() for c in chunks)
        chunk_hit_k6 = all(t in union_text for t in terms) if terms else None
        missing_terms = [t for t in terms if t not in union_text] if terms else []
        page_hit_k6 = all(p in [c["page"] for c in chunks] for p in exp) if exp else None

        runs = []
        for r in range(1, RUNS + 1):
            answer = call_with_backoff(lambda: generate_answer(item["question"], chunks))
            judge = judge_once(client, item["question"], item["expected_answer"], answer)
            runs.append({"run": r, "answer": answer, "judge": judge})
            print(f"Q{idx:2d} run {r}/3 | {'PASS' if judge['pass'] else 'FAIL'} | {judge['reasoning'][:100]}")
            # Gentle pacing avoids burst 429s on Groq's free tier.
            time.sleep(0.6)

        passes = sum(1 for rn in runs if rn["judge"]["pass"])
        results.append({
            "id": idx,
            "file": item["file"],
            "split": item.get("split", "holdout"),
            "answerable": bool(exp),
            "question": item["question"],
            "expected_pages": exp,
            "retrieved_pages@6": [c["page"] for c in chunks],
            "similarities@6": [c["similarity"] for c in chunks],
            "page_hit@6": page_hit_k6,
            "chunk_hit@6": chunk_hit_k6,
            "missing_must_contain@6": missing_terms,
            "judge_pass_count": passes,
            "judge_total_runs": RUNS,
            "runs": runs,
        })

    ans = [r for r in results if r["answerable"]]
    unans = [r for r in results if not r["answerable"]]
    summary = {
        "k": config.TOP_K,
        "chunk_size": config.CHUNK_SIZE,
        "chunk_overlap": config.CHUNK_OVERLAP,
        "llm_model": config.LLM_MODEL,
        "runs_per_question": RUNS,
        "total_api_calls": api_calls,
        "answerable": {
            "questions": len(ans),
            "chunk_hit@6": f"{sum(1 for r in ans if r['chunk_hit@6'])}/{len(ans)}",
            "page_hit@6": f"{sum(1 for r in ans if r['page_hit@6'])}/{len(ans)}",
            "judge_runs_passed": f"{sum(r['judge_pass_count'] for r in ans)}/{len(ans) * RUNS}",
            "questions_3_of_3": f"{sum(1 for r in ans if r['judge_pass_count'] == RUNS)}/{len(ans)}",
        },
        "unanswerable": {
            "questions": len(unans),
            "judge_runs_passed": f"{sum(r['judge_pass_count'] for r in unans)}/{len(unans) * RUNS}",
            "questions_3_of_3": f"{sum(1 for r in unans if r['judge_pass_count'] == RUNS)}/{len(unans)}",
        },
    }
    OUT_PATH.write_text(json.dumps({"summary": summary, "results": results}, indent=2), encoding="utf-8")
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
