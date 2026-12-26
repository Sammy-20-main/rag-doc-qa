"""Rate-limit-safe narrative dev evaluator (Q1, Q2, Q3, Q7; NEVER touches held-out).

Reads live x-ratelimit-* headers on every Groq call and stops cleanly with a
buffer of >= 10 requests before the daily RPD cap. Includes free key-fact checks
alongside the LLM judge and saves full answers to --out (gitignored).
"""

import argparse
import json
import sys
import time
from pathlib import Path
from groq import Groq, RateLimitError

sys.path.insert(0, ".")
import config
from eval import JUDGE_PROMPT
from generate import SYSTEM_PROMPT, format_context
from ingest import get_collection, get_embedder
from retrieve import retrieve_chunks

QUESTIONS_PATH = config.BASE_DIR / "eval" / "story_questions.json"
BUFFER_CALLS = 10
MAX_SESSION_CALLS = 90

# Exp 2: general narrative/multi-part prompt rules (not tied to any document).
NARRATIVE_RULES = (
    "\n5. For multi-part questions, address each part separately. If the retrieved "
    "context does not contain evidence for a part, say 'not stated in the retrieved "
    "context' instead of guessing, and still answer every supported part.\n"
    "6. When quoting or describing dialogue, explicitly identify who speaks each "
    "quoted line by checking the dialogue tag in the context.\n"
    "7. If the context presents alternative versions or endings, distinguish them "
    "explicitly instead of choosing only one.\n"
    "8. Separate explicit facts stated in the context from any inference."
)

DECOMPOSE_COMPARE_PROMPT = (
    "Split this comparison or multi-entity question into 2 short, self-contained search "
    "queries — one focused on each subject's actions, deception, warnings, and outcomes. "
    'Respond ONLY with a JSON array of 2 strings, e.g. ["q1", "q2"].'
)

# Free key-fact checks derived from corrected reference answers in eval/story_questions.json.
# A fact passes if ANY alternative tuple has ALL of its lowercase substrings present.
KEY_FACTS: dict[str, list[tuple[str, list[tuple[str, ...]]]]] = {
    "Q1": [
        ("forest_intel", [("milk", "bread", "butter"), ("sick", "grandmother"), ("sick", "grandma")]),
        ("wolf_as_red", [("pretend", "little red"), ("poses as little red",), ("posing as little red",), ("impersonat", "little red"), ("as little red",)]),
        ("wolf_as_grandma", [("pretend", "grandma"), ("pretend", "grandmother"), ("poses as grandma",), ("posing as grandma",), ("in her bed",), ("grandma's bed",), ("grandmother's bed",)]),
        ("red_flowers_dialogue", [("little red", "flowers"), ("she", "flowers"), ("girl", "flowers")]),
        ("ears_eyes_nose_mouth", [("ears", "eyes", "nose", "mouth")]),
    ],
    "Q2": [
        ("reassurance_fairest", [("reassur",), ("fairest", "mirror"), ("most beautiful", "mirror")]),
        ("huntsman_refuses", [("huntsman", "refus"), ("huntsman", "spare"), ("huntsman", "escap")]),
        ("mirror_alive_mountains", [("mirror", "alive"), ("still alive", "mountains")]),
        ("poisoned_apple", [("poison", "apple")]),
        ("happy_then_wedding_death", [("wedding", "die"), ("wedding", "dies"), ("wedding", "dead"), ("envy", "hate")]),
    ],
    "Q3": [
        ("wolf_impersonation", [("wolf", "pretend"), ("wolf", "poses"), ("wolf", "posing"), ("wolf", "impersonat"), ("wolf", "disguis")]),
        ("queen_huntsman", [("huntsman", "refus"), ("huntsman", "fail"), ("huntsman", "spar")]),
        ("queen_apple_seller", [("apple seller",), ("old woman", "apple"), ("disguis", "apple")]),
        ("dwarfs_warning_window", [("warning",), ("warned",), ("window", "stranger")]),
        ("alt_ending_woodcutter", [("woodcutter", "alternative"), ("woodcutter", "happy ending"), ("woodcutter", "rescu"), ("woodcutter", "saved"), ("woodcutter", "split")]),
    ],
    "Q7": [
        ("proof_missing", [("does not state",), ("not state",), ("not stated",), ("not mentioned",), ("missing",), ("does not provide",), ("no mention",)]),
        ("mirror_alive", [("mirror", "alive"), ("mirror", "mountains")]),
        ("poisoned_apple", [("poison", "apple")]),
        ("wedding_sighting", [("wedding",)]),
    ],
}

_ABSTAIN_PHRASES = (
    "does not contain enough information",
    "not stated in the retrieved context",
    "cannot determine from the provided",
    "not mentioned in the provided",
)


def score_key_facts(qid: str, answer: str) -> dict:
    low = answer.lower()
    checks = {}
    for name, alts in KEY_FACTS.get(qid, []):
        checks[name] = any(all(tok in low for tok in grp) for grp in alts)
    passed = sum(1 for v in checks.values() if v)
    return {"passed": passed, "total": len(checks), "facts": checks}


def is_false_abstention(qid: str, answer: str) -> bool:
    """Flag full/unwarranted abstentions on answerable dev questions."""
    low = answer.lower()
    if qid in {"Q1", "Q2", "Q3"}:
        # On fully answerable questions, declining to answer counts as false abstention.
        return any(p in low for p in _ABSTAIN_PHRASES) and len(low.strip()) < 350
    if qid == "Q7":
        # Q7 should abstain on proof, NOT on the mirror revelation.
        return "mirror" not in low or "alive" not in low
    return False


def is_comparison_question(q: str) -> bool:
    ql = q.lower()
    return any(w in ql for w in ("compare ", "contrast ", "similarities and differences"))


def order_and_dedupe(chunks: list[dict]) -> list[dict]:
    """Exp 1: sort chronologically by (source, page, chunk_index) & trim overlap."""
    ordered = sorted(chunks, key=lambda c: (c["source"], int(c["page"]), int(c["chunk_index"])))
    out = []
    for c in ordered:
        txt = c["text"]
        if (
            out
            and out[-1]["source"] == c["source"]
            and int(out[-1]["page"]) == int(c["page"])
            and int(c["chunk_index"]) == int(out[-1]["chunk_index"]) + 1
        ):
            prev = out[-1]["text"]
            max_ov = min(len(prev), len(txt), config.CHUNK_OVERLAP + 60)
            ov = next((n for n in range(max_ov, 10, -1) if prev.endswith(txt[:n])), 0)
            if ov:
                txt = txt[ov:].lstrip()
        if txt:
            out.append({**c, "text": txt})
    return out


def merge_round_robin(lists: list[list[dict]], top_k: int) -> list[dict]:
    seen, out = set(), []
    for rank in range(max(len(x) for x in lists)):
        for lst in lists:
            if rank < len(lst):
                c = lst[rank]
                key = (c["source"], int(c["page"]), int(c["chunk_index"]))
                if key not in seen:
                    seen.add(key)
                    out.append(c)
                    if len(out) >= top_k:
                        return out
    return out


def add_neighbors(chunks: list[dict], max_chars: int) -> list[dict]:
    """Exp 3: add +/-1 adjacent chunks from the same file & page up to max_chars."""
    if not chunks:
        return chunks
    src = chunks[0]["source"]
    all_rows = get_collection().get(where={"source": src}, include=["documents", "metadatas"])
    by_key = {
        (m["source"], int(m["page"]), int(m["chunk_index"])): {
            "source": m["source"], "page": int(m["page"]),
            "chunk_index": int(m["chunk_index"]), "text": d, "similarity": 0.0,
        }
        for d, m in zip(all_rows["documents"], all_rows["metadatas"])
    }
    seen, out, total = set(), [], 0
    for c in chunks:
        k = (c["source"], int(c["page"]), int(c["chunk_index"]))
        if k not in seen and k in by_key:
            seen.add(k)
            out.append(c)
            total += len(c["text"])
    for c in chunks:
        for delta in (-1, 1):
            k = (c["source"], int(c["page"]), int(c["chunk_index"]) + delta)
            if k not in seen and k in by_key:
                cand = by_key[k]
                if total + len(cand["text"]) <= max_chars:
                    seen.add(k)
                    out.append(cand)
                    total += len(cand["text"])
    return out


class BudgetedGroq:
    """Wrapper tracking exact API calls and live x-ratelimit-* headers."""

    def __init__(self, api_key: str, max_calls: int = MAX_SESSION_CALLS):
        self.client = Groq(api_key=api_key)
        self.calls = 0
        self.max_calls = max_calls
        self.last_headers: dict[str, str] = {}
        self.printed_headers = False

    def _check_buffer(self):
        if self.calls >= self.max_calls:
            raise RuntimeError(f"Stopped at session call budget ({self.calls}/{self.max_calls}).")
        rem = self.last_headers.get("x-ratelimit-remaining-requests")
        if rem is not None and int(rem) <= BUFFER_CALLS:
            raise RuntimeError(
                f"Stopped at RPD safety buffer: remaining={rem} (<= {BUFFER_CALLS}), "
                f"reset={self.last_headers.get('x-ratelimit-reset-requests')}"
            )

    def chat(self, messages: list[dict], temperature: float = 0.2) -> str:
        delay = 2.0
        for attempt in range(1, 7):
            self._check_buffer()
            try:
                raw_resp = self.client.chat.completions.with_raw_response.create(
                    model=config.LLM_MODEL,
                    messages=messages,
                    temperature=temperature,
                )
                self.calls += 1
                self.last_headers = {
                    k.lower(): v for k, v in raw_resp.headers.items() if k.lower().startswith("x-ratelimit")
                }
                if not self.printed_headers:
                    print("[Live Groq Rate-Limit Headers]:", json.dumps(self.last_headers), flush=True)
                    self.printed_headers = True
                return raw_resp.parse().choices[0].message.content or ""
            except RateLimitError as exc:
                msg = str(exc)
                if "requests per day" in msg.lower() or "rpd" in msg.lower():
                    raise RuntimeError(f"Hit Groq RPD cap: {msg}") from exc
                if attempt == 6:
                    raise
                print(f"  [TPM/RPM 429 backoff #{attempt}] sleeping {delay:.1f}s", flush=True)
                time.sleep(delay)
                delay = min(delay * 2, 30.0)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    parser.add_argument("--ids", default="Q1,Q2,Q3,Q7")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--k", type=int, default=config.TOP_K)
    parser.add_argument("--order-dedupe", action="store_true")
    parser.add_argument("--narrative-prompt", action="store_true")
    parser.add_argument("--neighbors", action="store_true")
    parser.add_argument("--neighbor-budget", type=int, default=4200)
    parser.add_argument("--decompose-compare", action="store_true")
    parser.add_argument("--decompose-only", action="store_true")
    parser.add_argument("--max-calls", type=int, default=MAX_SESSION_CALLS)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    wanted = {s.strip() for s in args.ids.split(",") if s.strip()}
    items = [q for q in json.loads(QUESTIONS_PATH.read_text(encoding="utf-8")) if q["id"] in wanted]
    sys_prompt = SYSTEM_PROMPT + (NARRATIVE_RULES if args.narrative_prompt else "")

    get_embedder()
    groq = BudgetedGroq(config.GROQ_API_KEY, max_calls=args.max_calls)
    rows, gen_ms_list, prompt_chars, ret_ms_list = [], [], [], []
    decomp_calls = 0

    for item in items:
        t0 = time.perf_counter()
        subqueries = [item["question"]]
        if (args.decompose_compare or args.decompose_only) and is_comparison_question(item["question"]):
            raw_sq = groq.chat(
                [{"role": "system", "content": DECOMPOSE_COMPARE_PROMPT}, {"role": "user", "content": item["question"]}],
                temperature=0,
            )
            decomp_calls += 1
            try:
                cleaned = raw_sq.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                parsed = [s.strip() for s in json.loads(cleaned) if isinstance(s, str) and s.strip()]
                if len(parsed) >= 2:
                    subqueries = parsed[:2]
            except json.JSONDecodeError:
                pass
            print(f"[{args.label}] {item['id']} subqueries: {subqueries}", flush=True)

        if args.decompose_only:
            base = retrieve_chunks(item["question"], top_k=args.k, source_file=item["file"])
            lists = [retrieve_chunks(sq, top_k=8, source_file=item["file"]) for sq in subqueries]
            merged6 = merge_round_robin(lists, top_k=6)
            merged8 = merge_round_robin(lists, top_k=8)
            print(f"  base k={args.k} pages: {[c['page'] for c in base]}", flush=True)
            print(f"  sq1 pages@8: {[c['page'] for c in lists[0]]}", flush=True)
            if len(lists) > 1:
                print(f"  sq2 pages@8: {[c['page'] for c in lists[1]]}", flush=True)
            p6, p8 = sorted({c["page"] for c in merged6}), sorted({c["page"] for c in merged8})
            print(f"  merged@6 pages: {[c['page'] for c in merged6]} (missing 7/11/12: {[p for p in (7,11,12) if p not in p6]})", flush=True)
            print(f"  merged@8 pages: {[c['page'] for c in merged8]} (missing 7/11/12: {[p for p in (7,11,12) if p not in p8]})", flush=True)
            print(f"  API calls used: {groq.calls} | remaining_rpd: {groq.last_headers.get('x-ratelimit-remaining-requests')}", flush=True)
            continue

        if len(subqueries) > 1:
            lists = [retrieve_chunks(sq, top_k=args.k, source_file=item["file"]) for sq in subqueries]
            chunks = merge_round_robin(lists, top_k=args.k)
        else:
            chunks = retrieve_chunks(item["question"], top_k=args.k, source_file=item["file"])

        if args.neighbors:
            chunks = add_neighbors(chunks, max_chars=args.neighbor_budget)
        if args.order_dedupe:
            chunks = order_and_dedupe(chunks)
        ret_ms = (time.perf_counter() - t0) * 1000.0
        ret_ms_list.append(ret_ms)

        ctx = format_context(chunks)
        p_chars = len(sys_prompt) + len(ctx) + len(item["question"]) + 20
        prompt_chars.append(p_chars)
        user_msg = f"Context:\n{ctx}\n\nQuestion: {item['question']}"

        runs = []
        for r in range(1, args.runs + 1):
            t1 = time.perf_counter()
            ans = groq.chat([{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}], temperature=0.2)
            gen_ms = (time.perf_counter() - t1) * 1000.0
            gen_ms_list.append(gen_ms)

            kf = score_key_facts(item["id"], ans)
            fa = is_false_abstention(item["id"], ans)

            j_msg = f"Question: {item['question']}\nExpected answer: {item['expected_answer']}\nModel answer: {ans}"
            j_raw = groq.chat([{"role": "system", "content": JUDGE_PROMPT}, {"role": "user", "content": j_msg}], temperature=0).strip()
            try:
                j_data = json.loads(j_raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip())
                j = {"pass": bool(j_data.get("pass")), "reasoning": str(j_data.get("reasoning", ""))}
            except json.JSONDecodeError:
                j = {"pass": False, "reasoning": f"Unparseable: {j_raw[:120]}"}

            runs.append({
                "run": r, "pass": j["pass"], "reasoning": j["reasoning"],
                "key_facts": kf, "false_abstention": fa, "answer": ans,
            })
            print(
                f"[{args.label}] {item['id']} run {r}/{args.runs} | "
                f"judge={'PASS' if j['pass'] else 'FAIL'} | facts={kf['passed']}/{kf['total']} | "
                f"false_abstain={fa} | {j['reasoning'][:100]}",
                flush=True,
            )
            time.sleep(0.6)

        rows.append({
            "id": item["id"],
            "pages": [c["page"] for c in chunks],
            "chunks_count": len(chunks),
            "subqueries": subqueries,
            "prompt_est_tokens": round(p_chars / 4),
            "passes": sum(1 for rn in runs if rn["pass"]),
            "key_facts_passed": sum(rn["key_facts"]["passed"] for rn in runs),
            "key_facts_total": sum(rn["key_facts"]["total"] for rn in runs),
            "false_abstentions": sum(1 for rn in runs if rn["false_abstention"]),
            "runs": runs,
        })

    if args.decompose_only:
        return

    summary = {
        "label": args.label,
        "k": args.k,
        "flags": {
            "order_dedupe": args.order_dedupe,
            "narrative_prompt": args.narrative_prompt,
            "neighbors": args.neighbors,
            "decompose_compare": args.decompose_compare,
        },
        "total_passes": f"{sum(r['passes'] for r in rows)}/{sum(len(r['runs']) for r in rows)}",
        "total_key_facts": f"{sum(r['key_facts_passed'] for r in rows)}/{sum(r['key_facts_total'] for r in rows)}",
        "total_false_abstentions": sum(r["false_abstentions"] for r in rows),
        "per_q": {
            r["id"]: f"judge={r['passes']}/{len(r['runs'])} facts={r['key_facts_passed']}/{r['key_facts_total']} fa={r['false_abstentions']} pages={r['pages']} tok~{r['prompt_est_tokens']}"
            for r in rows
        },
        "avg_prompt_est_tokens": round(sum(prompt_chars) / len(prompt_chars) / 4),
        "avg_retrieval_ms": round(sum(ret_ms_list) / len(ret_ms_list), 1),
        "avg_gen_ms": round(sum(gen_ms_list) / len(gen_ms_list), 1),
        "decomp_calls": decomp_calls,
        "total_api_calls": groq.calls,
        "remaining_rpd": groq.last_headers.get("x-ratelimit-remaining-requests"),
    }
    print("\nSUMMARY:", json.dumps(summary, indent=2), flush=True)
    if args.out:
        Path(args.out).write_text(json.dumps({"summary": summary, "results": rows}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
