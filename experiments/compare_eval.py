"""Compare two eval result JSONs and print per-question flips."""
import json
import sys

a_path, b_path = sys.argv[1], sys.argv[2]
k = sys.argv[3] if len(sys.argv) > 3 else "5"
a = json.loads(open(a_path, encoding="utf-8").read())
b = json.loads(open(b_path, encoding="utf-8").read())

print(f"=== Comparing {a_path} -> {b_path} (k={k}) ===")
for split in ("all", "tune", "holdout"):
    sa, sb = a["summary"][split], b["summary"][split]
    print(
        f"  {split:7s}: chunk@{k} {sa.get(f'chunk_hit@{k}')} -> {sb.get(f'chunk_hit@{k}')} | "
        f"page@{k} {sa.get(f'hit_rate@{k}')} -> {sb.get(f'hit_rate@{k}')} | "
        f"chunk@20 {sa.get('chunk_hit@20')} -> {sb.get('chunk_hit@20')} | "
        f"chunk@30 {sa.get('chunk_hit@30')} -> {sb.get('chunk_hit@30')} | "
        f"ret_ms {sa.get('avg_retrieval_ms')} -> {sb.get('avg_retrieval_ms')}"
    )

ra = {r["id"]: r for r in a["results"]}
rb = {r["id"]: r for r in b["results"]}
flips = []
for qid in sorted(ra):
    if not ra[qid]["expected_pages"]:
        continue
    ca = ra[qid]["must_contain_hit_at_k"].get(k)
    cb = rb[qid]["must_contain_hit_at_k"].get(k)
    if ca != cb:
        flips.append(f"Q{qid}({ra[qid]['split']}): chunk@{k} {'T' if ca else 'F'}->{'T' if cb else 'F'}")
    pa = ra[qid]["hits_at_k"].get(k)
    pb = rb[qid]["hits_at_k"].get(k)
    if pa != pb:
        flips.append(f"Q{qid}({ra[qid]['split']}): page@{k} {'T' if pa else 'F'}->{'T' if pb else 'F'}")
print("  Flips:", ", ".join(flips) if flips else "None")
