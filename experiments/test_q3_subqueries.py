"""Zero-API Q3 test: manual per-character sub-queries vs single query.

Checks whether separate sub-queries bring in pages 7, 11, and 12 (the exact
pages missed by single-query retrieval in Q3). Makes 0 Groq API calls.
"""

import sys

sys.path.insert(0, ".")
from retrieve import retrieve_chunks

STORY = "short story for rag system.pdf"
Q3 = "Compare the deception strategies used by the Wolf and the wicked Queen. How did each exploit the protagonist's trust, and what similarities and differences exist in the consequences of their actions?"
SUBQUERIES = [
    "How did the Wolf deceive Grandma and Little Red Riding Hood and what happened in both endings?",
    "How did the wicked Queen disguise herself with a poisoned apple to deceive Snow White despite the Dwarfs' warning?",
]


def merge_round_robin(lists: list[list[dict]], top_k: int) -> list[dict]:
    seen, out = set(), []
    max_len = max(len(x) for x in lists)
    for rank in range(max_len):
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


base = retrieve_chunks(Q3, top_k=6, source_file=STORY)
sub_lists = [retrieve_chunks(sq, top_k=6, source_file=STORY) for sq in SUBQUERIES]
merged = merge_round_robin(sub_lists, top_k=6)

print("Baseline Q3 k=6 pages:", [c["page"] for c in base])
for i, (sq, lst) in enumerate(zip(SUBQUERIES, sub_lists), 1):
    print(f"Sub-query {i} pages   :", [c["page"] for c in lst], "|", sq)
print("Merged k=6 pages    :", [c["page"] for c in merged])
target = {7, 11, 12}
print("Missing {7,11,12} in base  :", sorted(target - {c["page"] for c in base}))
print("Missing {7,11,12} in merged:", sorted(target - {c["page"] for c in merged}))
merged_k8 = merge_round_robin(sub_lists, top_k=8)
print("Merged k=8 pages    :", [c["page"] for c in merged_k8])
print("Missing {7,11,12} in k=8   :", sorted(target - {c["page"] for c in merged_k8}))
