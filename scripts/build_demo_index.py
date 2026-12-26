"""Build a pre-ingested read-only ChromaDB demo index from redistributable PDFs.

Run during Docker image build (never with private/copyrighted files in data/).
Defaults to demo_docs/ so copyrighted PDFs in gitignored data/ are never baked in.
"""

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config
from ingest import ingest_pdf, list_documents


def main() -> int:
    parser = argparse.ArgumentParser(description="Build pre-ingested demo ChromaDB index.")
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=ROOT / "demo_docs",
        help="Directory containing ONLY redistributable sample PDFs (default: demo_docs/).",
    )
    parser.add_argument(
        "--chroma-path",
        type=Path,
        default=Path(config.CHROMA_PATH),
        help="Target ChromaDB directory (default: config.CHROMA_PATH).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete existing target ChromaDB directory before ingesting.",
    )
    args = parser.parse_args()

    if not args.docs_dir.is_dir():
        print(f"ERROR: Demo docs directory not found: {args.docs_dir}", file=sys.stderr)
        return 1

    pdfs = sorted(p for p in args.docs_dir.glob("*.pdf") if p.is_file())
    if not pdfs:
        print(
            f"ERROR: No PDF files found in {args.docs_dir}. Copy only redistributable sample PDFs there.",
            file=sys.stderr,
        )
        return 1

    if args.reset and args.chroma_path.exists():
        shutil.rmtree(args.chroma_path)
    args.chroma_path.mkdir(parents=True, exist_ok=True)
    config.CHROMA_PATH = str(args.chroma_path)

    total_chunks = 0
    for pdf in pdfs:
        added = ingest_pdf(pdf)
        total_chunks += added
        print(f"Ingested {pdf.name}: {added} chunks")

    print(f"Done. Target={args.chroma_path} | Docs={list_documents()} | Total chunks={total_chunks}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
