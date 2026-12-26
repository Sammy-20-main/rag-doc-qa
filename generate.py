"""Grounded answer generation using the Groq API."""

from groq import Groq
import config

# System prompt constrains the LLM to retrieved facts to reduce hallucinations.
SYSTEM_PROMPT = (
    "You are a helpful document Q&A assistant. Answer the user's question "
    "using ONLY the provided context chunks. Cite page numbers like [p. 2] "
    "when referencing facts. If the answer is not in the context, say clearly "
    "that the provided document does not contain enough information."
)


def format_context(chunks: list[dict]) -> str:
    """Format retrieved chunks with source labels so the LLM can cite pages."""
    blocks = []
    for i, chunk in enumerate(chunks, start=1):
        blocks.append(
            f"[Chunk {i} | {chunk['source']} p.{chunk['page']}]\n{chunk['text']}"
        )
    return "\n\n".join(blocks)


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
