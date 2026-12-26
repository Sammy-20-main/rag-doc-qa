"""Security & demo-hardening test suite (ZERO real Groq calls — all mocked)."""

import logging
from pathlib import Path
from unittest.mock import patch
import httpx
import pytest
from fastapi.testclient import TestClient
from groq import RateLimitError

import app as api_app
import config
import security

ADMIN_SECRET = "super-secret-admin-key-987654"
GROQ_SECRET = "gsk_fake_groq_secret_123456"
AUTH_SECRET = "Bearer fake-auth-token-55555"
SAMPLE_PDF = Path("data/RAG_Test_Document.pdf").read_bytes()


@pytest.fixture(autouse=True)
def reset_state(monkeypatch, tmp_path):
    """Isolate config, DATA_DIR, rate limiter, and mock embedder/DB/LLM per test."""
    security.rate_limiter.reset()
    monkeypatch.setattr(config, "ADMIN_API_KEY", ADMIN_SECRET)
    monkeypatch.setattr(config, "GROQ_API_KEY", GROQ_SECRET)
    monkeypatch.setattr(config, "DEMO_MODE", False)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_MIN", 10)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_DAY", 40)
    monkeypatch.setattr(config, "GLOBAL_DAILY_CHAT_LIMIT", 60)
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 20 * 1024 * 1024)
    monkeypatch.setattr(config, "MAX_PDF_PAGES", 100)
    monkeypatch.setattr(config, "MAX_EXTRACTED_CHARS", 300_000)
    monkeypatch.setattr(config, "MAX_CHUNKS_PER_FILE", 500)
    monkeypatch.setattr(config, "MAX_DOCUMENTS", 10)
    monkeypatch.setattr(config, "MAX_TOTAL_STORAGE_BYTES", 50 * 1024 * 1024)
    monkeypatch.setattr(api_app, "get_embedder", lambda: None)
    monkeypatch.setattr(api_app, "list_documents", lambda: [{"file": "sample.pdf", "chunks": 4}])
    monkeypatch.setattr(
        api_app,
        "retrieve_chunks",
        lambda q, top_k=6, source_file=None: [
            {"source": "sample.pdf", "page": 1, "similarity": 0.81, "text": "Mock chunk text."}
        ],
    )
    monkeypatch.setattr(api_app, "generate_answer", lambda q, chunks: "Mocked answer [sample.pdf, p. 1].")
    monkeypatch.setattr(api_app, "ingest_pdf", lambda path: 4)
    monkeypatch.setattr(api_app, "delete_document", lambda name: (4, True))
    yield


@pytest.fixture
def client():
    with TestClient(api_app.app, raise_server_exceptions=False) as c:
        yield c


def test_auth_disabled_when_admin_key_unset(client, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_API_KEY", "")
    r_up = client.post("/upload", files={"file": ("a.pdf", SAMPLE_PDF, "application/pdf")})
    r_del = client.delete("/documents/sample.pdf")
    r_st = client.get("/status")
    assert r_up.status_code == 403
    assert r_del.status_code == 403
    assert r_st.json()["uploads_enabled"] is False


def test_demo_mode_blocks_upload_and_delete_even_with_valid_key(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    headers = {"X-API-Key": ADMIN_SECRET}
    r_up = client.post("/upload", headers=headers, files={"file": ("a.pdf", SAMPLE_PDF, "application/pdf")})
    r_del = client.delete("/documents/sample.pdf", headers=headers)
    r_st = client.get("/status")
    assert r_up.status_code == 403
    assert r_del.status_code == 403
    assert r_st.json()["demo_mode"] is True
    assert r_st.json()["uploads_enabled"] is False


def test_auth_missing_wrong_correct_key(client):
    assert client.post("/upload", files={"file": ("a.pdf", SAMPLE_PDF, "application/pdf")}).status_code == 401
    assert client.delete("/documents/sample.pdf").status_code == 401
    assert client.post("/upload", headers={"X-API-Key": "wrong"}, files={"file": ("a.pdf", SAMPLE_PDF, "application/pdf")}).status_code == 401
    assert client.delete("/documents/sample.pdf", headers={"X-API-Key": "wrong"}).status_code == 401

    good = {"X-API-Key": ADMIN_SECRET}
    r_up = client.post("/upload", headers=good, files={"file": ("a.pdf", SAMPLE_PDF, "application/pdf")})
    r_del = client.delete("/documents/sample.pdf", headers=good)
    assert r_up.status_code == 200
    assert r_del.status_code == 200


def test_public_endpoints_and_status_decrement(client):
    assert client.get("/documents").status_code == 200
    before = client.get("/status").json()
    assert before == {"uploads_enabled": True, "daily_remaining": 60, "demo_mode": False}
    r_chat = client.post("/chat", json={"question": "Hello?"})
    assert r_chat.status_code == 200
    assert r_chat.json()["answer"].startswith("Mocked answer")
    assert client.get("/status").json()["daily_remaining"] == 59


def test_per_ip_minute_rate_limit(client, monkeypatch):
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_MIN", 2)
    assert client.post("/chat", json={"question": "q1"}).status_code == 200
    assert client.post("/chat", json={"question": "q2"}).status_code == 200
    r3 = client.post("/chat", json={"question": "q3"})
    assert r3.status_code == 429
    assert int(r3.headers["Retry-After"]) >= 1
    assert "minute" in r3.json()["detail"].lower()


def test_per_ip_daily_rate_limit(client, monkeypatch):
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_MIN", 100)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_DAY", 2)
    assert client.post("/chat", json={"question": "q1"}).status_code == 200
    assert client.post("/chat", json={"question": "q2"}).status_code == 200
    r3 = client.post("/chat", json={"question": "q3"})
    assert r3.status_code == 429
    assert int(r3.headers["Retry-After"]) >= 1
    assert "daily" in r3.json()["detail"].lower()


def test_global_daily_budget(client, monkeypatch):
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_MIN", 100)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_DAY", 100)
    monkeypatch.setattr(config, "GLOBAL_DAILY_CHAT_LIMIT", 2)
    assert client.post("/chat", json={"question": "q1"}).status_code == 200
    assert client.post("/chat", json={"question": "q2"}).status_code == 200
    r3 = client.post("/chat", json={"question": "q3"})
    assert r3.status_code == 429
    assert int(r3.headers["Retry-After"]) >= 1
    assert "global" in r3.json()["detail"].lower()
    assert client.get("/status").json()["daily_remaining"] == 0


def test_groq_rate_limit_and_internal_error_no_stacktrace(client, monkeypatch):
    fake_req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    fake_resp = httpx.Response(429, request=fake_req)
    rl_err = RateLimitError("rate limit exceeded", response=fake_resp, body=None)
    monkeypatch.setattr(api_app, "generate_answer", lambda q, c: (_ for _ in ()).throw(rl_err))
    r = client.post("/chat", json={"question": "trigger 429"})
    assert r.status_code == 429
    assert r.headers.get("Retry-After") == "60"
    assert "Traceback" not in r.text

    monkeypatch.setattr(api_app, "generate_answer", lambda q, c: (_ for _ in ()).throw(RuntimeError("secret db password")))
    r2 = client.post("/chat", json={"question": "trigger 503"})
    assert r2.status_code == 503
    assert "secret db password" not in r2.text
    assert "Traceback" not in r2.text


def test_fake_oversized_and_pdf_limits(client, monkeypatch):
    headers = {"X-API-Key": ADMIN_SECRET}
    # Fake PDF (missing %PDF magic bytes)
    r_fake = client.post("/upload", headers=headers, files={"file": ("fake.pdf", b"not actually a pdf", "application/pdf")})
    assert r_fake.status_code == 400
    assert "valid pdf" in r_fake.json()["detail"].lower()

    # Oversized PDF
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 1024)
    r_big = client.post("/upload", headers=headers, files={"file": ("big.pdf", SAMPLE_PDF, "application/pdf")})
    assert r_big.status_code == 413

    # Page cap
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 20 * 1024 * 1024)
    monkeypatch.setattr(config, "MAX_PDF_PAGES", 1)
    r_pages = client.post("/upload", headers=headers, files={"file": ("many.pdf", SAMPLE_PDF, "application/pdf")})
    assert r_pages.status_code == 400
    assert "page limit" in r_pages.json()["detail"].lower()

    # Extracted text cap
    monkeypatch.setattr(config, "MAX_PDF_PAGES", 100)
    monkeypatch.setattr(config, "MAX_EXTRACTED_CHARS", 50)
    r_chars = client.post("/upload", headers=headers, files={"file": ("long.pdf", SAMPLE_PDF, "application/pdf")})
    assert r_chars.status_code == 400
    assert "character limit" in r_chars.json()["detail"].lower()

    # Chunk cap
    monkeypatch.setattr(config, "MAX_EXTRACTED_CHARS", 300_000)
    monkeypatch.setattr(config, "MAX_CHUNKS_PER_FILE", 1)
    r_chunks = client.post("/upload", headers=headers, files={"file": ("chunky.pdf", SAMPLE_PDF, "application/pdf")})
    assert r_chunks.status_code == 400
    assert "chunk limit" in r_chunks.json()["detail"].lower()

    # Document count cap
    monkeypatch.setattr(config, "MAX_CHUNKS_PER_FILE", 500)
    monkeypatch.setattr(config, "MAX_DOCUMENTS", 1)
    r_docs = client.post("/upload", headers=headers, files={"file": ("second.pdf", SAMPLE_PDF, "application/pdf")})
    assert r_docs.status_code == 400
    assert "document limit" in r_docs.json()["detail"].lower()


@pytest.mark.parametrize("bad_name", ["../../etc/passwd.pdf", "..\\evil.pdf", "sub/dir.pdf", "notes.pdf.txt"])
def test_path_traversal_filenames_rejected(client, bad_name):
    headers = {"X-API-Key": ADMIN_SECRET}
    r_up = client.post("/upload", headers=headers, files={"file": (bad_name, SAMPLE_PDF, "application/pdf")})
    assert r_up.status_code == 400
    r_del = client.delete(f"/documents/{bad_name}", headers=headers)
    assert r_del.status_code in (400, 404)


def test_secrets_and_auth_headers_never_logged(client, caplog):
    with caplog.at_level(logging.INFO, logger="rag_api"):
        client.post(
            "/upload",
            headers={"X-API-Key": ADMIN_SECRET, "Authorization": AUTH_SECRET},
            files={"file": ("ok.pdf", SAMPLE_PDF, "application/pdf")},
        )
        client.post(
            "/chat",
            headers={"Authorization": AUTH_SECRET},
            json={"question": "Safe question to log"},
        )
    all_logs = caplog.text
    assert ADMIN_SECRET not in all_logs
    assert GROQ_SECRET not in all_logs
    assert AUTH_SECRET not in all_logs
    assert "X-API-Key" not in all_logs
    assert "Authorization" not in all_logs
    assert "Safe question to log" in all_logs


def test_cors_has_no_wildcard():
    assert "*" not in config.ALLOWED_ORIGINS
