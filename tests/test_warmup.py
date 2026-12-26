"""Tests for startup background warm-up thread (ZERO real Groq calls)."""

import threading
import time
from fastapi.testclient import TestClient

import app as api_app


def test_status_returns_immediately_while_warmup_runs_in_background(monkeypatch):
    gate = threading.Event()
    calls = []

    class SlowEmbedder:
        def encode(self, texts, show_progress_bar=False):
            calls.append(list(texts))
            gate.wait(timeout=3.0)
            return [[0.0] * 3]

    monkeypatch.setattr(api_app, "get_embedder", lambda: SlowEmbedder())
    monkeypatch.setattr(
        api_app,
        "retrieve_chunks",
        lambda q, top_k=6, source_file=None: [
            {"source": "sample.pdf", "page": 1, "similarity": 0.9, "text": "Mock."}
        ],
    )
    monkeypatch.setattr(api_app, "generate_answer", lambda q, c: "Mocked [sample.pdf, p. 1].")

    t0 = time.perf_counter()
    with TestClient(api_app.app) as client:
        resp = client.get("/status")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert resp.status_code == 200
        # /status must NOT block waiting for the gated background warm-up thread.
        assert elapsed_ms < 1000.0
        assert not api_app._warmup_done.is_set()

        # Release warmup and confirm dummy inference completed before first /chat.
        gate.set()
        assert api_app._warmup_done.wait(timeout=3.0)
        assert calls == [["warmup"]]

        r_chat = client.post("/chat", json={"question": "Hello after warmup?"})
        assert r_chat.status_code == 200
        # No extra warm-up call triggered by /chat.
        assert calls == [["warmup"]]
