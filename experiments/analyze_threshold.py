"""Step 7: evaluate similarity threshold on TUNE split only (never holdout)."""
import json

data = json.loads(open("eval/results_step3_c800.json", encoding="utf-8").read())["results"]
tune = [r for r in data if r["split"] != "holdout"]
ans = sorted(r["top1_similarity"] for r in tune if r["expected_pages"])
unans = sorted(r["top1_similarity"] for r in tune if not r["expected_pages"])

print(f"TUNE answerable   (n={len(ans)}): min={ans[0]:.4f}, max={ans[-1]:.4f}, vals={ans}")
print(f"TUNE unanswerable (n={len(unans)}): min={unans[0]:.4f}, max={unans[-1]:.4f}, vals={unans}")
print("\nThreshold sweep on TUNE split:")
for thr in (0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70):
    kept_ans = sum(1 for s in ans if s >= thr)
    blocked_unans = sum(1 for s in unans if s < thr)
    print(f"  thr={thr:.2f}: answerable kept={kept_ans}/{len(ans)} | unanswerable blocked={blocked_unans}/{len(unans)}")
