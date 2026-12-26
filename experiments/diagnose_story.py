"""Diagnose story PDF retrieval (Q1, Q2, Q3, Q7) and run oracle-context controls.

Makes ZERO changes to config, chunk size, TOP_K, prompt, or models.
Saves full retrieved chunk texts (copyrighted booklet) to eval/story_debug.json,
which is listed in .gitignore.
"""

import json
import sys
from pathlib import Path
from pypdf import PdfReader

sys.path.insert(0, ".")
import config
from generate import generate_answer
from ingest import list_documents, strip_repeated_headers_footers
from retrieve import retrieve_chunks

STORY_FILE = "short story for rag system.pdf"
QUESTIONS_PATH = config.BASE_DIR / "eval" / "story_questions.json"
DEBUG_OUT = config.BASE_DIR / "eval" / "story_debug.json"


def load_raw_pages() -> dict[int, str]:
    """Read cleaned PDF pages (same header/footer stripping as ingest.py) for oracle tests."""
    reader = PdfReader(str(config.DATA_DIR / STORY_FILE))
    raw = [p.extract_text() or "" for p in reader.pages]
    cleaned = strip_repeated_headers_footers(raw)
    return {i: " ".join(text.split()) for i, text in enumerate(cleaned, start=1)}


def check_evidence(qid: str, chunks: list[dict]) -> dict:
    """Inspect whether the report's target passages appear in the top-6 retrieved chunks."""
    pages = [c["page"] for c in chunks]
    by_page = {}
    for c in chunks:
        by_page.setdefault(c["page"], []).append(c["text"].lower())

    p6_text = " ".join(by_page.get(6, []))
    p12_text = " ".join(by_page.get(12, []))
    if qid == "Q1":
        return {
            "has_page_6": 6 in pages,
            "has_p6_flowers_dialogue": "flowers" in p6_text,
            "has_p6_big_ears_or_eyes": ("ears" in p6_text or "eyes" in p6_text),
            "has_page_5": 5 in pages,
        }
    if qid in ("Q2", "Q7"):
        return {
            "has_page_12": 12 in pages,
            "has_p12_mirror_alive": ("mirror" in p12_text and "alive" in p12_text),
            "has_p12_mountains": "mountain" in p12_text,
            "has_p12_apple": "apple" in p12_text,
        }
    # Q3 comparison checks
    p7_text = " ".join(by_page.get(7, []))
    p11_text = " ".join(by_page.get(11, []))
    return {
        "pages_retrieved": sorted(set(pages)),
        "has_page_7_alt_ending": 7 in pages and ("woodcutter" in p7_text or "saved" in p7_text),
        "has_page_11_warning": 11 in pages and ("stranger" in p11_text or "door" in p11_text or "open" in p11_text),
        "has_page_12_apple": 12 in pages and "apple" in p12_text,
        "has_page_12_disguise": 12 in pages and ("old" in p12_text or "clothes" in p12_text or "seller" in p12_text),
    }


def main() -> None:
    docs = list_documents()
    print("Ingested documents:", docs)
    if STORY_FILE not in {d["file"] for d in docs}:
        sys.exit(f"ERROR: '{STORY_FILE}' is not ingested in ChromaDB.")

    run_oracle = "--oracle" in sys.argv
    run_normal_llm = "--normal-llm" in sys.argv
    items = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    oracle_pages = load_raw_pages() if run_oracle else {}

    out = []
    for item in items:
        qid = item["id"]
        chunks = retrieve_chunks(item["question"], top_k=config.TOP_K, source_file=STORY_FILE)
        ev = check_evidence(qid, chunks)
        record = {
            "id": qid,
            "question": item["question"],
            "expected_pages": item["expected_pages"],
            "evidence_check": ev,
            "retrieved_k6": [
                {
                    "rank": r,
                    "file": c["source"],
                    "page": c["page"],
                    "chunk_index": c["chunk_index"],
                    "similarity": c["similarity"],
                    "text": c["text"],
                }
                for r, c in enumerate(chunks, start=1)
            ],
        }
        print(f"\n=== {qid} | k={config.TOP_K} ===")
        print("Retrieved (page, sim):", [(c["page"], c["similarity"]) for c in chunks])
        print("Evidence check:", ev)

        if run_normal_llm:
            record["normal_answer"] = generate_answer(item["question"], chunks)
            print("Normal answer:\n", record["normal_answer"][:600])

        if run_oracle:
            oracle_chunks = [
                {"source": STORY_FILE, "page": p, "similarity": 1.0, "text": oracle_pages[p]}
                for p in item["expected_pages"]
                if p in oracle_pages and oracle_pages[p]
            ]
            record["oracle_pages"] = [c["page"] for c in oracle_chunks]
            record["oracle_answer"] = generate_answer(item["question"], oracle_chunks)
            print(f"Oracle answer (pages={record['oracle_pages']}):\n", record["oracle_answer"][:900])

        out.append(record)

    DEBUG_OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved full trace to {DEBUG_OUT}")


if __name__ == "__main__":
    main()
