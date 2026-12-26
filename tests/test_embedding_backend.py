"""Tests for EMBEDDING_BACKEND=torch|onnx lazy imports, metadata guard, and batching."""

import shutil
import subprocess
import sys
from pathlib import Path

import chromadb
import numpy as np
import pytest

import config
import ingest
import retrieve

SAMPLE_PDF = Path("demo_docs/RAG_Test_Document.pdf")


def test_onnx_path_never_imports_torch_or_sentence_transformers(tmp_path):
    """Run in a fresh Python interpreter so prior pytest imports cannot taint sys.modules."""
    code = f"""
import os, sys, shutil
from pathlib import Path
os.environ['EMBEDDING_BACKEND'] = 'onnx'
os.environ['CHROMA_PATH'] = {str(tmp_path / 'chroma_onnx')!r}
import ingest, retrieve
pdf_copy = Path({str(tmp_path / 'sample.pdf')!r})
shutil.copy2({str(SAMPLE_PDF)!r}, pdf_copy)
added = ingest.ingest_pdf(pdf_copy)
assert added == 8, added
hits = retrieve.retrieve_chunks('What is the overdue fine?', top_k=3)
assert hits and hits[0]['page'] == 2
assert 'torch' not in sys.modules, 'torch leaked into onnx path!'
assert 'sentence_transformers' not in sys.modules, 'sentence_transformers leaked!'
print('ONNX_SUBPROCESS_OK')
"""
    env = {"PATH": sys.executable, **__import__("os").environ}
    env["EMBEDDING_BACKEND"] = "onnx"
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "ONNX_SUBPROCESS_OK" in proc.stdout


def test_metadata_mismatch_raises_clear_error(tmp_path, monkeypatch):
    chroma_dir = tmp_path / "chroma_mismatch"
    monkeypatch.setattr(config, "CHROMA_PATH", str(chroma_dir))
    monkeypatch.setattr(config, "EMBEDDING_BACKEND", "torch")
    client = chromadb.PersistentClient(path=str(chroma_dir))
    col = client.get_or_create_collection(
        name=config.COLLECTION_NAME,
        metadata={"hnsw:space": "cosine", "embedding_backend": "torch"},
    )
    col.upsert(
        ids=["id1"],
        documents=["hello world"],
        embeddings=[[0.1] * 384],
        metadatas=[{"source": "a.pdf", "page": 1, "chunk_index": 0}],
    )

    monkeypatch.setattr(config, "EMBEDDING_BACKEND", "onnx")
    with pytest.raises(RuntimeError, match="embedding_backend='torch'.*EMBEDDING_BACKEND='onnx'"):
        retrieve.retrieve_chunks("hello", top_k=1)


def test_legacy_untagged_index_treated_as_torch(tmp_path, monkeypatch):
    chroma_dir = tmp_path / "chroma_legacy"
    monkeypatch.setattr(config, "CHROMA_PATH", str(chroma_dir))
    client = chromadb.PersistentClient(path=str(chroma_dir))
    col = client.get_or_create_collection(
        name=config.COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )
    col.upsert(
        ids=["id1"],
        documents=["legacy chunk"],
        embeddings=[[0.1] * 384],
        metadatas=[{"source": "a.pdf", "page": 1, "chunk_index": 0}],
    )

    monkeypatch.setattr(config, "EMBEDDING_BACKEND", "onnx")
    with pytest.raises(RuntimeError, match="embedding_backend='torch'.*EMBEDDING_BACKEND='onnx'"):
        ingest.get_collection()


def test_invalid_embedding_backend_rejected(monkeypatch):
    monkeypatch.setattr(config, "EMBEDDING_BACKEND", "bogus")
    with pytest.raises(ValueError, match="Unsupported EMBEDDING_BACKEND"):
        ingest.get_embedder()


def test_ingest_batches_by_16(tmp_path, monkeypatch):
    seen_batch_sizes = []

    class FakeEmbedder:
        def encode(self, texts, show_progress_bar=False):
            seen_batch_sizes.append(len(texts))
            return np.zeros((len(texts), 384), dtype=np.float32)

    class FakePage:
        def __init__(self, idx):
            self.idx = idx

        def extract_text(self):
            # Include >=5 lines so body line is outside the top-2/bottom-2 header/footer zone.
            return f"hdr a\nhdr b\nUnique synthetic section {self.idx} with sample facts.\nftr a\nftr b"

    class FakeReader:
        def __init__(self, _path):
            # 83 distinct pages -> 83 chunks -> expects batches [16, 16, 16, 16, 16, 3].
            self.pages = [FakePage(i) for i in range(83)]

    monkeypatch.setattr(config, "CHROMA_PATH", str(tmp_path / "chroma_batch"))
    monkeypatch.setattr(config, "EMBEDDING_BACKEND", "onnx")
    monkeypatch.setattr(ingest, "get_embedder", lambda backend=None: FakeEmbedder())
    monkeypatch.setattr(ingest, "PdfReader", FakeReader)
    pdf_copy = tmp_path / "synthetic_83.pdf"
    shutil.copy2(SAMPLE_PDF, pdf_copy)
    added = ingest.ingest_pdf(pdf_copy)
    assert added == 83
    assert seen_batch_sizes == [16, 16, 16, 16, 16, 3]
