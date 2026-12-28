"""Grounded answer generation using the Groq API."""

from groq import Groq
import config

# System prompt constrains the LLM to retrieved facts, enforces exact entity/version
# matching (targets MySQL vs PostgreSQL mismatches; Q19 still leads with the other entity's metric), and cites file + page only.
SYSTEM_PROMPT = (
    "You are a helpful document Q&A assistant. Answer the user's question using ONLY "
    "the provided context excerpts.\n"
    "Rules:\n"
    "1. Verify that the context matches the EXACT entity, system, product, or version "
    "asked about in the question (e.g., do NOT report PostgreSQL results for MySQL, or "
    "PostgreSQL 16 results for PostgreSQL 17).\n"
    "2. Quote the key supporting phrase or sentence verbatim when stating a number or claim.\n"
    "3. Cite ONLY the filename and page number like [file.pdf, p. 2]. Never write 'Chunk N'.\n"
    "4. If the exact entity or fact is not in the context, say clearly that the provided "
    "document does not contain enough information."
)


def order_and_dedupe_chunks(chunks: list[dict]) -> list[dict]:
    """Order context by (source, page, chunk_index) and trim adjacent overlap text.

    Chronological order keeps narrative timelines coherent, and trimming exact
    overlap saves tokens without dropping facts (verified in Exp 1 dev eval).
    """
    ordered = sorted(
        chunks, key=lambda c: (c["source"], int(c["page"]), int(c.get("chunk_index", 0)))
    )
    out = []
    for c in ordered:
        txt = c["text"]
        if (
            out
            and out[-1]["source"] == c["source"]
            and int(out[-1]["page"]) == int(c["page"])
            and int(c.get("chunk_index", 0)) == int(out[-1].get("chunk_index", -99)) + 1
        ):
            prev = out[-1]["text"]
            max_ov = min(len(prev), len(txt), config.CHUNK_OVERLAP + 60)
            ov = next((n for n in range(max_ov, 10, -1) if prev.endswith(txt[:n])), 0)
            if ov:
                txt = txt[ov:].lstrip()
        if txt:
            out.append({**c, "text": txt})
    return out


def format_context(chunks: list[dict]) -> str:
    """Format chronologically ordered, deduplicated chunks with filename + page only."""
    cleaned = order_and_dedupe_chunks(chunks)
    return "\n\n".join(f"[{c['source']}, p.{c['page']}]\n{c['text']}" for c in cleaned)


def generate_answer(question: str, chunks: list[dict]) -> str:
    """Send the question and retrieved context chunks to Groq's Llama model."""
    if not config.GROQ_API_KEY:
        raise ValueError(
            "Missing GROQ_API_KEY. Copy .env.example to .env and add your key."
        )
    if not chunks:
        return "No relevant context was found in the database. Ingest a PDF first."

    client = Groq(api_key=config.GROQ_API_KEY)
    context_block = format_context(chunks)
    user_message = f"Context:\n{context_block}\n\nQuestion: {question}"

    response = client.chat.completions.create(
        model=config.LLM_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        # Low temperature keeps answers factual and grounded in the context.
        temperature=0.2,
    )
    return response.choices[0].message.content or ""
