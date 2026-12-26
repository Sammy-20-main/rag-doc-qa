# Production Docker image for the read-only public RAG Document Q&A demo.
# NOTE: Production dependencies use CPU-only PyTorch from the official CPU index
# (see requirements.txt; dev tools live in requirements-dev.txt and stay out).
# Before building, place ONLY redistributable PDFs inside demo_docs/ (e.g. RAG_Test_Document.pdf).

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/appuser \
    HF_HOME=/app/.cache/huggingface \
    SENTENCE_TRANSFORMERS_HOME=/app/.cache/sentence_transformers \
    DATA_DIR=/app/data \
    CHROMA_PATH=/app/chroma_db \
    RATE_LIMIT_DB_PATH=/tmp/rate_limit.db \
    DEMO_MODE=true \
    GLOBAL_DAILY_CHAT_LIMIT=30 \
    TRUSTED_PROXY_COUNT=1 \
    PORT=8000

# Create an unprivileged runtime user (UID 1000 matches Hugging Face / Render conventions).
RUN useradd -m -u 1000 appuser

WORKDIR /app

# Install CPU-only PyTorch FIRST (pinned >=14 days old) so sentence-transformers
# never pulls multi-GB CUDA wheels on Linux.
RUN pip install --upgrade pip==26.3.1 \
    && pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu

# Install pinned production dependencies only (no pytest / pip-audit) and capture
# a true Linux lock file generated inside the container build environment.
COPY requirements.txt ./
RUN pip install -r requirements.txt \
    && pip freeze > /app/requirements-linux-lock.txt

# Copy only the backend runtime files and demo build script (never .env, eval/, or data/*.pdf).
COPY config.py ingest.py retrieve.py generate.py schemas.py security.py app.py ./
COPY scripts/build_demo_index.py ./scripts/build_demo_index.py
COPY demo_docs/ ./demo_docs/

# Ensure runtime directories are owned by appuser, then switch to non-root BEFORE
# baking the embedding model cache and pre-ingested demo ChromaDB index.
RUN mkdir -p /app/data /app/chroma_db /app/.cache/huggingface /app/.cache/sentence_transformers \
    && chown -R appuser:appuser /app

USER appuser

# Pre-download all-MiniLM-L6-v2 and build the demo index into /app/chroma_db so
# container cold starts do zero network model downloads and need no persistent disk.
RUN python -c "from ingest import get_embedder; get_embedder()" \
    && python scripts/build_demo_index.py --docs-dir /app/demo_docs --chroma-path /app/chroma_db --reset

# Lock model cache to offline mode at runtime to avoid unnecessary HF Hub calls.
ENV HF_HUB_OFFLINE=1

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os, urllib.request; p = os.getenv('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{p}/status', timeout=4).read()" || exit 1

CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
