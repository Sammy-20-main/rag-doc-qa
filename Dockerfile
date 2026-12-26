# Production Docker image for the read-only public RAG Document Q&A demo.
# Installs ONLY the lean ONNX embedding path (no torch, no sentence-transformers)
# so runtime RSS stays comfortably inside 512 MB free-tier RAM limits.
# Before building, place ONLY redistributable PDFs inside demo_docs/ (e.g. RAG_Test_Document.pdf).

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/appuser \
    EMBEDDING_BACKEND=onnx \
    DATA_DIR=/app/data \
    CHROMA_PATH=/app/chroma_db \
    RATE_LIMIT_DB_PATH=/tmp/rate_limit.db \
    DEMO_MODE=true \
    GLOBAL_DAILY_CHAT_LIMIT=30 \
    TRUSTED_PROXY_COUNT=3 \
    PORT=8000

# Create an unprivileged runtime user (UID 1000 matches Hugging Face / Render conventions).
RUN useradd -m -u 1000 appuser

WORKDIR /app

# Install reproducible hashed Linux ONNX dependencies (91 pkgs, >=14 days old,
# zero torch, zero dev tools) and capture runtime pip freeze for auditability.
COPY requirements-onnx-lock.txt ./
RUN pip install --upgrade pip==26.3.1 \
    && pip install --require-hashes -r requirements-onnx-lock.txt \
    && pip freeze > /app/requirements-linux-lock.txt

# Copy only backend runtime modules and demo build script (never .env, eval/, or data/*.pdf).
COPY config.py ingest.py retrieve.py generate.py schemas.py security.py app.py ./
COPY scripts/build_demo_index.py ./scripts/build_demo_index.py
COPY demo_docs/ ./demo_docs/

# Ensure runtime and ONNX cache directories are owned by appuser, then switch to non-root
# BEFORE baking the ONNX model files and pre-ingested demo ChromaDB index.
RUN mkdir -p /app/data /app/chroma_db /home/appuser/.cache/chroma/onnx_models \
    && chown -R appuser:appuser /app /home/appuser

USER appuser

# Pre-download and extract all-MiniLM-L6-v2 ONNX files into /home/appuser/.cache/chroma/onnx_models,
# remove the redundant .tar.gz archive (~79 MB) after extraction, and build the demo index.
RUN python -c "from ingest import get_embedder; get_embedder().encode(['warmup'])" \
    && rm -f /home/appuser/.cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx.tar.gz \
    && python scripts/build_demo_index.py --docs-dir /app/demo_docs --chroma-path /app/chroma_db --reset

# Lock Hugging Face Hub off (defensive) — ONNX files are already baked into the image.
ENV HF_HUB_OFFLINE=1

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; p = os.getenv('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{p}/status', timeout=4).read()" || exit 1

CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
