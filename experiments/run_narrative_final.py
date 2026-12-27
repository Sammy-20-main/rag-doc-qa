"""Final narrative evaluation runner (Steps 4 & 5).

- Step 4: Q3 only (5 runs Exp 1, 1 cached splitter call, 5 runs Exp 1 + decomp),
  scored with free key-fact checks & false-abstention detector (NO judge calls).
- Step 5: Held-out set (eval/questions_story_heldout.json), 3 runs each with
  --judge at temperature=0, caching splitter output per question text (1 call
  per triggered question).

Respects a >=10-call RPD safety buffer on every call via live headers.
"""

import argparse
import json
import sys
import time
from pathlib import Path
from groq import Groq, RateLimitError

sys.path.insert(0, ".")
import config
from eval import JUDGE_PROMPT, expected_pages, must_contain_terms
from experiments.eval_story_dev import is_false_abstention, score_key_facts
from generate import SYSTEM_PROMPT, format_context
from ingest import get_collection, get_embedder, list_documents
from retrieve import _DECOMPOSE_PROMPT, _merge_round_robin, _query_once, is_comparison_question

DEV_PATH = config.BASE_DIR / "eval" / "story_questions.json"
HELDOUT_PATH = config.BASE_DIR / "eval" / "questions_story_heldout.json"
BEFORE_PATH = config.BASE_DIR / "eval" / "results_story_before.json"
Q3_OUT = config.BASE_DIR / "eval" / "results_story_q3_decomp.json"
AFTER_OUT = config.BASE_DIR / "eval" / "results_story_after.json"
BUFFER_CALLS = 10


class SafeGroq:
    """Groq client tracking exact calls, TPM backoff, and >=10 RPD safety buffer."""

    def __init__(self, api_key: str):
        self.client = Groq(api_key=api_key)
        self.calls = 0
        self.splitter_calls = 0
        self.last_headers: dict[str, str] = {}

    def _check_buffer(self) -> None:
        rem = self.last_headers.get("x-ratelimit-remaining-requests")
        if rem is not None and int(rem) <= BUFFER_CALLS:
            raise RuntimeError(
                f"Stopped at RPD safety buffer: remaining={rem} (<= {BUFFER_CALLS}), "
                f"reset={self.last_headers.get('x-ratelimit-reset-requests')}"
            )

    def chat(self, messages: list[dict], temperature: float = 0.2, is_splitter: bool = False) -> str:
        delay = 2.0
        for attempt in range(1, 7):
            self._check_buffer()
            try:
                raw = self.client.chat.completions.with_raw_response.create(
                    model=config.LLM_MODEL,
                    messages=messages,
                    temperature=temperature,
                )
                self.calls += 1
                if is_splitter:
                    self.splitter_calls += 1
                self.last_headers = {
                    k.lower(): v for k, v in raw.headers.items() if k.lower().startswith("x-ratelimit")
                }
                return raw.parse().choices[0].message.content or ""
            except RateLimitError as exc:
                msg = str(exc)
                if "requests per day" in msg.lower() or "rpd" in msg.lower():
                    raise RuntimeError(f"Hit Groq RPD cap: {msg}") from exc
                if attempt == 6:
                    raise
                print(f"  [TPM/RPM 429 backoff #{attempt}] sleeping {delay:.1f}s", flush=True)
                time.sleep(delay)
                delay = min(delay * 2, 30.0)
        raise RuntimeError("Exhausted retries.")


def cached_split(groq: SafeGroq, cache: dict[str, list[str]], question: str) -> list[str]:
    """Call production _DECOMPOSE_PROMPT at temp=0 at most once per unique question text."""
    if question in cache:
        return cache[question]
    raw = groq.chat(
        [
            {"role": "system", "content": _DECOMPOSE_PROMPT},
            {"role": "user", "content": question},
        ],
        temperature=0,
        is_splitter=True,
    )
    subs: list[str] = []
    try:
        cleaned = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            cleaned_items = [s.strip() for s in parsed if isinstance(s, str) and s.strip()]
            if len(cleaned_items) >= 2:
                subs = cleaned_items[:3]
    except json.JSONDecodeError:
        subs = []
    cache[question] = subs
    return subs


def retrieve_with_flag(
    question: str,
    source_file: str,
    top_k: int,
    use_decompose: bool,
    groq: SafeGroq,
    cache: dict[str, list[str]],
) -> tuple[list[dict], bool, list[str]]:
    """Mirror production retrieve.retrieve_chunks() with cached temp=0 splitter."""
    collection = get_collection()
    where = {"source": source_file}
    total_stored = len(collection.get(where=where, include=[])["ids"])
    if total_stored == 0:
        raise FileNotFoundError(f"Document not found: '{source_file}'")
    n_results = min(top_k, total_stored)

    triggered = use_decompose and is_comparison_question(question)
    if triggered:
        subs = cached_split(groq, cache, question)
        if len(subs) >= 2:
            lists = [_query_once(collection, sq, n_results, where) for sq in subs]
            cap = min(config.DECOMPOSE_MAX_CHUNKS, total_stored)
            return _merge_round_robin(lists, max_chunks=cap), True, subs
        return _query_once(collection, question, n_results, where), True, []
    return _query_once(collection, question, n_results, where), False, []


def generate_once(groq: SafeGroq, question: str, chunks: list[dict]) -> str:
    ctx = format_context(chunks)
    return groq.chat(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Context:\n{ctx}\n\nQuestion: {question}"},
        ],
        temperature=0.2,
    )


def judge_once(groq: SafeGroq, question: str, expected: str, actual: str) -> dict:
    msg = f"Question: {question}\nExpected answer: {expected}\nModel answer: {actual}"
    raw = groq.chat(
        [
            {"role": "system", "content": JUDGE_PROMPT},
            {"role": "user", "content": msg},
        ],
        temperature=0,
    ).strip()
    try:
        cleaned = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        data = json.loads(cleaned)
        return {"pass": bool(data.get("pass")), "reasoning": str(data.get("reasoning", ""))}
    except json.JSONDecodeError:
        return {"pass": False, "reasoning": f"Unparseable judge output: {raw[:160]}"}


def run_step4(groq: SafeGroq) -> None:
    """Q3 only: 5 runs Exp 1 vs 5 runs Exp 1 + decomposition (key facts only, no judge)."""
    dev_items = json.loads(DEV_PATH.read_text(encoding="utf-8"))
    q3 = next(i for i in dev_items if i["id"] == "Q3")
    cache: dict[str, list[str]] = {}
    out_modes = {}

    for mode, use_decomp in (("exp1", False), ("exp1_decomp", True)):
        chunks, triggered, subs = retrieve_with_flag(
            q3["question"], q3["file"], config.TOP_K, use_decomp, groq, cache
        )
        pages = [c["page"] for c in chunks]
        runs = []
        for r in range(1, 6):
            ans = generate_once(groq, q3["question"], chunks)
            kf = score_key_facts("Q3", ans)
            fa = is_false_abstention("Q3", ans)
            runs.append({
                "run": r,
                "key_facts": kf,
                "false_abstention": fa,
                "answer": ans,
            })
            print(f"[Step4:{mode}] run {r}/5 | facts={kf['passed']}/{kf['total']} | fa={fa}", flush=True)
            time.sleep(0.5)
        mean_cov = sum(rn["key_facts"]["passed"] / rn["key_facts"]["total"] for rn in runs) / len(runs)
        out_modes[mode] = {
            "triggered": triggered,
            "subqueries_count": len(subs),
            "subqueries": subs,
            "pages": pages,
            "chunks_count": len(chunks),
            "mean_fact_coverage": round(mean_cov, 4),
            "total_facts_passed": sum(rn["key_facts"]["passed"] for rn in runs),
            "total_facts": sum(rn["key_facts"]["total"] for rn in runs),
            "false_abstentions": sum(1 for rn in runs if rn["false_abstention"]),
            "runs": runs,
        }

    e1 = out_modes["exp1"]
    e2 = out_modes["exp1_decomp"]
    turn_on = (
        e2["mean_fact_coverage"] >= e1["mean_fact_coverage"]
        and e2["false_abstentions"] <= e1["false_abstentions"]
    )
    summary = {
        "question_id": "Q3",
        "runs_per_mode": 5,
        "exp1_mean_coverage": e1["mean_fact_coverage"],
        "exp1_facts": f"{e1['total_facts_passed']}/{e1['total_facts']}",
        "exp1_false_abstentions": e1["false_abstentions"],
        "exp1_pages": e1["pages"],
        "exp1_decomp_mean_coverage": e2["mean_fact_coverage"],
        "exp1_decomp_facts": f"{e2['total_facts_passed']}/{e2['total_facts']}",
        "exp1_decomp_false_abstentions": e2["false_abstentions"],
        "exp1_decomp_pages": e2["pages"],
        "exp1_decomp_subqueries_count": e2["subqueries_count"],
        "pre_registered_turn_on": turn_on,
        "caveat": "5 runs per mode cannot prove a small effect.",
        "splitter_calls": groq.splitter_calls,
        "total_api_calls": groq.calls,
        "remaining_rpd": groq.last_headers.get("x-ratelimit-remaining-requests"),
        "reset_requests": groq.last_headers.get("x-ratelimit-reset-requests"),
    }
    Q3_OUT.write_text(json.dumps({"summary": summary, "modes": out_modes}, indent=2), encoding="utf-8")
    print("\nSTEP4_SUMMARY:", json.dumps(summary, indent=2), flush=True)


def run_step5(groq: SafeGroq, use_decompose: bool) -> None:
    """Held-out story set once, 3 runs each with --judge, cached splitter per question."""
    items = json.loads(HELDOUT_PATH.read_text(encoding="utf-8"))
    ingested = {d["file"] for d in list_documents()}
    missing = sorted({i["file"] for i in items if i["file"] not in ingested})
    if missing:
        sys.exit(f"ERROR: Held-out file(s) not ingested: {missing}")

    cache: dict[str, list[str]] = {}
    results = []
    triggered_ids = []
    for idx, item in enumerate(items, start=1):
        exp = expected_pages(item)
        terms = must_contain_terms(item)
        chunks, triggered, subs = retrieve_with_flag(
            item["question"], item["file"], config.TOP_K, use_decompose, groq, cache
        )
        if triggered:
            triggered_ids.append(idx)
        union_text = " ".join(c["text"].lower() for c in chunks)
        chunk_hit = all(t in union_text for t in terms) if terms else None
        page_hit = all(p in [c["page"] for c in chunks] for p in exp) if exp else None

        runs = []
        for r in range(1, 4):
            ans = generate_once(groq, item["question"], chunks)
            j = judge_once(groq, item["question"], item["expected_answer"], ans)
            runs.append({"run": r, "answer": ans, "judge": j})
            print(f"[Step5] Q{idx:2d} run {r}/3 | trig={triggered} | {'PASS' if j['pass'] else 'FAIL'}", flush=True)
            time.sleep(0.5)

        passes = sum(1 for rn in runs if rn["judge"]["pass"])
        results.append({
            "id": idx,
            "answerable": bool(exp),
            "triggered_decomposition": triggered,
            "subqueries_count": len(subs),
            "retrieved_pages": [c["page"] for c in chunks],
            "chunks_count": len(chunks),
            "expected_pages": exp,
            "page_hit": page_hit,
            "chunk_hit": chunk_hit,
            "judge_pass_count": passes,
            "judge_total_runs": 3,
            "runs": runs,
        })

    ans = [r for r in results if r["answerable"]]
    unans = [r for r in results if not r["answerable"]]
    summary = {
        "k": config.TOP_K,
        "chunk_size": config.CHUNK_SIZE,
        "chunk_overlap": config.CHUNK_OVERLAP,
        "llm_model": config.LLM_MODEL,
        "decompose_comparisons": use_decompose,
        "decompose_max_chunks": config.DECOMPOSE_MAX_CHUNKS,
        "triggered_questions": triggered_ids,
        "splitter_calls": groq.splitter_calls,
        "total_api_calls": groq.calls,
        "remaining_rpd": groq.last_headers.get("x-ratelimit-remaining-requests"),
        "reset_requests": groq.last_headers.get("x-ratelimit-reset-requests"),
        "answerable": {
            "questions": len(ans),
            "chunk_hit": f"{sum(1 for r in ans if r['chunk_hit'])}/{len(ans)}",
            "page_hit": f"{sum(1 for r in ans if r['page_hit'])}/{len(ans)}",
            "judge_runs_passed": f"{sum(r['judge_pass_count'] for r in ans)}/{len(ans) * 3}",
            "questions_3_of_3": f"{sum(1 for r in ans if r['judge_pass_count'] == 3)}/{len(ans)}",
        },
        "unanswerable": {
            "questions": len(unans),
            "judge_runs_passed": f"{sum(r['judge_pass_count'] for r in unans)}/{len(unans) * 3}",
            "questions_3_of_3": f"{sum(1 for r in unans if r['judge_pass_count'] == 3)}/{len(unans)}",
        },
    }
    AFTER_OUT.write_text(json.dumps({"summary": summary, "results": results}, indent=2), encoding="utf-8")
    print("\nSTEP5_SUMMARY:", json.dumps(summary, indent=2), flush=True)

    # Print before/after comparison table without any story text.
    if BEFORE_PATH.is_file():
        before = json.loads(BEFORE_PATH.read_text(encoding="utf-8"))
        bmap = {r["id"]: r for r in before["results"]}
        print("\nBEFORE vs AFTER (per question):")
        for r in results:
            b = bmap.get(r["id"], {})
            kind = "ans" if r["answerable"] else "unans"
            print(
                f"  Q{r['id']:2d} ({kind:5s}, trig={str(r['triggered_decomposition']):5s}): "
                f"before={b.get('judge_pass_count')}/3 (chunk={b.get('chunk_hit@6')}) -> "
                f"after={r['judge_pass_count']}/3 (chunk={r['chunk_hit']}, pages={r['retrieved_pages']})"
            )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", choices=("4", "5"), required=True)
    parser.add_argument("--decompose", action="store_true", help="Enable DECOMPOSE_COMPARISONS in step 5.")
    args = parser.parse_args()
    get_embedder()
    groq = SafeGroq(config.GROQ_API_KEY)
    if args.step == "4":
        run_step4(groq)
    else:
        run_step5(groq, use_decompose=args.decompose)


if __name__ == "__main__":
    main()
