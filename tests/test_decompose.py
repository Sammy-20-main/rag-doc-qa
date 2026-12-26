"""Unit tests for frozen comparison-query decomposition (ZERO real Groq calls)."""

import json
from pathlib import Path
from types import SimpleNamespace
import httpx
import numpy as np
import pytest
from groq import RateLimitError

import config
import retrieve


class _FakeEmbedder:
    def encode(self, texts, show_progress_bar=False):
        return np.zeros((len(texts), 3), dtype=np.float32)


class _FakeCollection:
    """Returns deterministic chunks keyed by the query call sequence."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0

    def count(self):
        return 20

    def get(self, where=None, include=None):
        return {"ids": [f"id{i}" for i in range(20)]}

    def query(self, query_embeddings, n_results, where=None, include=None):
        idx = min(self.calls, len(self._responses) - 1)
        self.calls += 1
        items = self._responses[idx][:n_results]
        return {
            "documents": [[x["text"] for x in items]],
            "metadatas": [[{"source": x["source"], "page": x["page"], "chunk_index": x["chunk_index"]} for x in items]],
            "distances": [[x["dist"] for x in items]],
        }


def _chunk(page: int, ci: int, dist: float = 0.2):
    return {"source": "doc.pdf", "page": page, "chunk_index": ci, "text": f"p{page}c{ci}", "dist": dist}


def _mock_groq(monkeypatch, content=None, error=None):
    seen = {}

    class FakeCompletions:
        def create(self, **kwargs):
            seen.update(kwargs)
            if error is not None:
                raise error
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )

    class FakeGroq:
        def __init__(self, api_key):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    import groq
    monkeypatch.setattr(groq, "Groq", FakeGroq)
    return seen


@pytest.mark.parametrize(
    "q",
    [
        "Compare entity A and entity B.",
        "Contrast the two approaches used.",
        "What are the similarities and differences between X and Y?",
        "Explain the differences between plan A and plan B.",
        "List the similarities between alpha and beta.",
        "How does X differ from Y in its outcome?",
    ],
)
def test_comparison_trigger_matches_general_patterns(q):
    assert retrieve.is_comparison_question(q) is True


def test_comparison_trigger_fires_on_zero_factual_questions():
    questions = json.loads(Path("eval/questions.json").read_text(encoding="utf-8"))
    triggered = [i + 1 for i, q in enumerate(questions) if retrieve.is_comparison_question(q["question"])]
    assert triggered == []


def test_flag_off_never_calls_splitter(monkeypatch):
    col = _FakeCollection([[_chunk(1, 0)]])
    monkeypatch.setattr(config, "DECOMPOSE_COMPARISONS", False)
    monkeypatch.setattr(config, "GROQ_API_KEY", "fake-key")
    monkeypatch.setattr(retrieve, "get_collection", lambda: col)
    monkeypatch.setattr(retrieve, "get_embedder", lambda: _FakeEmbedder())
    seen = _mock_groq(monkeypatch, content='["sub1", "sub2"]')

    out = retrieve.retrieve_chunks("Compare A and B.", top_k=6)
    assert len(out) == 1
    assert seen == {}


def test_decompose_merges_dedupes_and_caps_at_8(monkeypatch):
    q1 = [_chunk(1, 0), _chunk(2, 0), _chunk(3, 0), _chunk(4, 0), _chunk(5, 0)]
    q2 = [_chunk(2, 0), _chunk(6, 0), _chunk(7, 0), _chunk(8, 0), _chunk(9, 0)]
    q3 = [_chunk(10, 0), _chunk(11, 0), _chunk(1, 0)]
    col = _FakeCollection([q1, q2, q3])

    monkeypatch.setattr(config, "DECOMPOSE_COMPARISONS", True)
    monkeypatch.setattr(config, "DECOMPOSE_MAX_CHUNKS", 8)
    monkeypatch.setattr(config, "GROQ_API_KEY", "fake-key")
    monkeypatch.setattr(retrieve, "get_collection", lambda: col)
    monkeypatch.setattr(retrieve, "get_embedder", lambda: _FakeEmbedder())
    seen = _mock_groq(monkeypatch, content='["subject A", "subject B", "subject C"]')

    out = retrieve.retrieve_chunks("Compare A, B, and C.", top_k=6)
    assert seen["temperature"] == 0
    assert seen["model"] == config.LLM_MODEL
    assert col.calls == 3
    assert len(out) == 8
    keys = [(c["source"], c["page"], c["chunk_index"]) for c in out]
    assert len(keys) == len(set(keys))
    # Round-robin order: rank 0 from q1/q2/q3 -> p1, p2, p10; rank 1 -> p2(dup skipped), p6, p11...
    assert [c["page"] for c in out] == [1, 2, 10, 6, 11, 3, 7, 4]


@pytest.mark.parametrize(
    "setup_kind",
    ["missing_key", "rate_limit", "exception", "bad_json", "too_few"],
)
def test_splitter_failures_fall_back_to_normal_retrieval(monkeypatch, setup_kind):
    fallback_hits = [_chunk(5, 0), _chunk(6, 0)]
    col = _FakeCollection([fallback_hits])
    monkeypatch.setattr(config, "DECOMPOSE_COMPARISONS", True)
    monkeypatch.setattr(config, "GROQ_API_KEY", "" if setup_kind == "missing_key" else "fake-key")
    monkeypatch.setattr(retrieve, "get_collection", lambda: col)
    monkeypatch.setattr(retrieve, "get_embedder", lambda: _FakeEmbedder())

    if setup_kind == "rate_limit":
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        err = RateLimitError("rate limit", response=httpx.Response(429, request=req), body=None)
        _mock_groq(monkeypatch, error=err)
    elif setup_kind == "exception":
        _mock_groq(monkeypatch, error=RuntimeError("network down"))
    elif setup_kind == "bad_json":
        _mock_groq(monkeypatch, content="not valid json")
    elif setup_kind == "too_few":
        _mock_groq(monkeypatch, content='["only one query"]')

    out = retrieve.retrieve_chunks("Compare X and Y.", top_k=6)
    assert col.calls == 1
    assert [c["page"] for c in out] == [5, 6]
