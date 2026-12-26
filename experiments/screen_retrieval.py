"""Zero-API retrieval screen across story dev (4 Qs) + factual set (20 Qs).

Screens: Baseline k=6, Exp 1 (order+dedupe), +/-1 neighbours, and comparison
decomposition (using manual per-character sub-queries for Q3 only to keep 0 API calls).
"""

import json
import sys

sys.path.insert(0, ".")
from eval_story_dev import add_neighbors, order_and_dedupe
from retrieve import retrieve_chunks
from test_q3_subqueries import SUBQUERIES, merge_round_robin

fact_qs = json.loads(open("eval/questions.json", encoding="utf-8").read())
ans = [q for q in fact_qs if q.get("expected_page") is not None]

print("=== 20-Q FACTUAL RETRIEVAL SCREEN (13 answerable, k=6) ===")
for name, mode in [("Base k=6", "base"), ("Exp 1 order+dedupe", "exp1"), ("Exp 3 +/-1 neigh (budget=4200)", "neigh")]:
    ch, ph, chars = 0, 0, []
    for q in ans:
        chunks = retrieve_chunks(q["question"], top_k=6, source_file=q["file"])
        if mode == "neigh":
            chunks = add_neighbors(chunks, max_chars=4200)
        if mode in ("exp1", "neigh"):
            chunks = order_and_dedupe(chunks)
        union_txt = " ".join(c["text"].lower() for c in chunks)
        terms = [t.lower() for t in (q["must_contain"] if isinstance(q["must_contain"], list) else [q["must_contain"]])]
        exp_p = q["expected_page"] if isinstance(q["expected_page"], list) else [q["expected_page"]]
        ch += all(t in union_txt for t in terms)
        ph += all(p in [c["page"] for c in chunks] for p in exp_p)
        chars.append(sum(len(c["text"]) for c in chunks))
    print(f"  {name:32s} | chunk@6={ch}/{len(ans)} | page@6={ph}/{len(ans)} | avg_chars={round(sum(chars)/len(chars))}")
