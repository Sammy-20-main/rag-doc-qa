"""Interactive CLI entry point for Milestone 1 of the RAG Q&A system."""

import argparse
import config
from generate import generate_answer
from ingest import ingest_pdf
from retrieve import retrieve_chunks


def run_qa_loop(top_k: int, verbose: bool = False, source_file: str | None = None) -> None:
    """Prompt the user for questions until they type 'exit' or 'quit'."""
    scope = f", file={source_file}" if source_file else ""
    print(f"RAG Q&A ready (top_k={top_k}{scope}, model={config.LLM_MODEL}). Type 'exit' to quit.")
    while True:
        try:
            question = input("\nQuestion: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break
        if not question:
            continue
        if question.lower() in {"exit", "quit"}:
            break

        try:
            chunks = retrieve_chunks(question, top_k=top_k, source_file=source_file)
        except FileNotFoundError as exc:
            print(f"Error: {exc}")
            continue
        # Printing retrieved sources makes it easy to debug retrieval vs. LLM quality.
        print("\n--- Retrieved Sources ---")
        for c in chunks:
            snippet = c["text"] if verbose else f"{c['text'][:90]}..."
            print(f"  {c['source']} p.{c['page']} (sim={c['similarity']:.3f}): {snippet}")

        answer = generate_answer(question, chunks)
        print("\n--- Answer ---")
        print(answer)


def main() -> None:
    """Parse subcommands so ingesting and querying stay cleanly separated."""
    parser = argparse.ArgumentParser(description="Milestone 1: Local RAG CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest_cmd = subparsers.add_parser("ingest", help="Chunk and upsert a PDF into ChromaDB")
    ingest_cmd.add_argument("pdf_path", help="Path to the PDF file")

    ask_cmd = subparsers.add_parser("ask", help="Ask questions against ingested PDFs")
    ask_cmd.add_argument("--k", type=int, default=config.TOP_K, help="Number of chunks to retrieve")
    ask_cmd.add_argument("--verbose", action="store_true", help="Print full text of retrieved chunks")
    ask_cmd.add_argument("--file", default=None, help="Optional PDF filename to scope retrieval")

    args = parser.parse_args()
    if args.command == "ingest":
        count = ingest_pdf(args.pdf_path)
        print(f"Upserted {count} chunks from '{args.pdf_path}' into ChromaDB (cosine).")
    elif args.command == "ask":
        run_qa_loop(args.k, verbose=args.verbose, source_file=args.file)


if __name__ == "__main__":
    main()
