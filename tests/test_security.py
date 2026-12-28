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
SAMPLE_PDF = Path("demo_docs/RAG_Test_Document.pdf").read_bytes()


@pytest.fixture(autouse=True)
def reset_state(monkeypatch, tmp_path):
    """Isolate config, DATA_DIR, rate limiter DB, auth lockout, and mocks per test."""
    monkeypatch.setattr(config, "RATE_LIMIT_DB_PATH", tmp_path / "rate_limit.db")
    security.rate_limiter.set_db_path(tmp_path / "rate_limit.db")
    security.rate_limiter.reset()
    security.admin_auth_limiter.reset()
    monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", 0)
    monkeypatch.setattr(config, "ADMIN_MAX_FAILURES", 5)
    monkeypatch.setattr(config, "ADMIN_LOCKOUT_SECONDS", 900)
    monkeypatch.setattr(config, "ADMIN_API_KEY", ADMIN_SECRET)
    monkeypatch.setattr(config, "GROQ_API_KEY", GROQ_SECRET)
    monkeypatch.setattr(config, "DEMO_MODE", False)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_MIN", 10)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_DAY", 40)
    monkeypatch.setattr(config, "GLOBAL_DAILY_CHAT_LIMIT", 30)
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
    assert before == {"uploads_enabled": True, "daily_remaining": 30, "demo_mode": False}
    r_chat = client.post("/chat", json={"question": "Hello?"})
    assert r_chat.status_code == 200
    assert r_chat.json()["answer"].startswith("Mocked answer")
    assert client.get("/status").json()["daily_remaining"] == 29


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
    sample_question = "Sensitive question text 987654"
    bad_key = "wrong-admin-key-xyzzy"
    with caplog.at_level(logging.INFO, logger="rag_api"):
        r_up = client.post(
            "/upload",
            headers={"X-API-Key": ADMIN_SECRET, "Authorization": AUTH_SECRET},
            files={"file": ("ok.pdf", SAMPLE_PDF, "application/pdf")},
        )
        r_bad = client.post(
            "/upload",
            headers={"X-API-Key": bad_key, "Authorization": AUTH_SECRET},
            files={"file": ("bad.pdf", SAMPLE_PDF, "application/pdf")},
        )
        r_chat = client.post(
            "/chat",
            headers={"Authorization": AUTH_SECRET},
            json={"question": sample_question},
        )
    assert r_up.status_code == 200
    assert r_bad.status_code == 401
    assert r_chat.status_code == 200
    all_logs = caplog.text
    assert ADMIN_SECRET not in all_logs
    assert GROQ_SECRET not in all_logs
    assert AUTH_SECRET not in all_logs
    assert bad_key not in all_logs
    assert sample_question not in all_logs
    assert "X-API-Key" not in all_logs
    assert "Authorization" not in all_logs
    assert f"q_len={len(sample_question)}" in all_logs
    assert "ip=" in all_logs
    assert "status=200" in all_logs
    assert "status=401" in all_logs
    assert "ms=" in all_logs


def test_cors_has_no_wildcard():
    assert "*" not in config.ALLOWED_ORIGINS


def test_default_demo_global_budget_is_30():
    # Verify module-level default matches demo hardening expectation when env var unset.
    assert config.GLOBAL_DAILY_CHAT_LIMIT == 30


def test_proxy_xff_ignored_when_trusted_proxy_count_is_zero(client, monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", 0)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_MIN", 2)
    # Spoofing a fresh X-Forwarded-For on every request must NOT bypass the limit.
    assert client.post("/chat", headers={"X-Forwarded-For": "1.1.1.1"}, json={"question": "q1"}).status_code == 200
    assert client.post("/chat", headers={"X-Forwarded-For": "2.2.2.2"}, json={"question": "q2"}).status_code == 200
    r3 = client.post("/chat", headers={"X-Forwarded-For": "3.3.3.3"}, json={"question": "q3"})
    assert r3.status_code == 429


def test_proxy_xff_uses_rightmost_untrusted_ip(client, monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", 1)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_MIN", 2)
    # Spoofed left-most IP changes each time, but right-most hop (203.0.113.10) stays the same.
    assert client.post("/chat", headers={"X-Forwarded-For": "1.1.1.1, 203.0.113.10"}, json={"question": "q1"}).status_code == 200
    assert client.post("/chat", headers={"X-Forwarded-For": "9.9.9.9, 203.0.113.10"}, json={"question": "q2"}).status_code == 200
    r3 = client.post("/chat", headers={"X-Forwarded-For": "8.8.8.8, 203.0.113.10"}, json={"question": "q3"})
    assert r3.status_code == 429
    # A different real client behind the same proxy gets its own bucket.
    r_other = client.post("/chat", headers={"X-Forwarded-For": "8.8.8.8, 203.0.113.99"}, json={"question": "q4"})
    assert r_other.status_code == 200


def test_proxy_two_hops_and_short_header_fallback(client, monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", 2)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_MIN", 1)
    # With 2 trusted proxies: [spoofed, real_client, proxy1] -> picks real_client.
    r1 = client.post("/chat", headers={"X-Forwarded-For": "5.5.5.5, 198.51.100.7, 10.0.0.2"}, json={"question": "q1"})
    r2 = client.post("/chat", headers={"X-Forwarded-For": "6.6.6.6, 198.51.100.7, 10.0.0.3"}, json={"question": "q2"})
    assert r1.status_code == 200
    assert r2.status_code == 429
    # Short header (< TRUSTED_PROXY_COUNT) ignores XFF and falls back to direct client.
    r_short1 = client.post("/chat", headers={"X-Forwarded-For": "7.7.7.7"}, json={"question": "q3"})
    r_short2 = client.post("/chat", headers={"X-Forwarded-For": "8.8.8.8"}, json={"question": "q4"})
    assert r_short1.status_code == 200
    assert r_short2.status_code == 429


def test_proxy_three_hops_live_render_header_shape(client, monkeypatch):
    """Exact live Render shape: client, Cloudflare edge, Render LB (TRUSTED_PROXY_COUNT=3)."""
    monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", 3)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_MIN", 1)

    # Documentation-range IPs (RFC 5737): client=203.0.113.10, CF edge=198.51.100.x, Render LB=192.0.2.x.
    r1 = client.post(
        "/chat",
        headers={"X-Forwarded-For": "203.0.113.10, 198.51.100.20, 192.0.2.30"},
        json={"question": "q1"},
    )
    # Spoofed leading IP + rotated proxy hops must still hit the same client bucket (429).
    r2 = client.post(
        "/chat",
        headers={"X-Forwarded-For": "198.51.100.99, 203.0.113.10, 198.51.100.21, 192.0.2.31"},
        json={"question": "q2"},
    )
    # A different client behind the same CF/Render proxies gets its own bucket (200).
    r3 = client.post(
        "/chat",
        headers={"X-Forwarded-For": "203.0.113.42, 198.51.100.21, 192.0.2.31"},
        json={"question": "q3"},
    )
    assert r1.status_code == 200
    assert r2.status_code == 429
    assert r3.status_code == 200


def test_global_daily_counter_persists_across_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "GLOBAL_DAILY_CHAT_LIMIT", 3)
    db_file = tmp_path / "persisted.db"
    first = security.ChatRateLimiter(db_path=db_file)
    assert first.check_and_record("1.2.3.4")[0] is True
    assert first.check_and_record("5.6.7.8")[0] is True
    assert first.daily_remaining() == 1

    # Simulate process restart with a fresh limiter instance pointing at the same SQLite file.
    restarted = security.ChatRateLimiter(db_path=db_file)
    assert restarted.daily_remaining() == 1
    assert restarted.check_and_record("9.9.9.9")[0] is True
    allowed, retry_after, _ = restarted.check_and_record("10.10.10.10")
    assert allowed is False
    assert retry_after >= 1


def test_global_daily_counter_falls_back_to_memory_if_unwritable(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(config, "GLOBAL_DAILY_CHAT_LIMIT", 2)
    # A regular file path used as a parent directory fails mkdir/connect cross-platform.
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("file", encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="rag_api"):
        limiter = security.ChatRateLimiter(db_path=blocker / "rate_limit.db")
    assert limiter._use_db is False
    assert "falling back to in-memory" in caplog.text.lower()
    assert limiter.check_and_record("1.2.3.4")[0] is True
    assert limiter.check_and_record("1.2.3.4")[0] is True
    assert limiter.check_and_record("1.2.3.4")[0] is False


def test_status_daily_remaining_is_min_of_ip_and_global(client, monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", 1)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_MIN", 100)
    monkeypatch.setattr(config, "CHAT_RATE_LIMIT_PER_DAY", 3)
    monkeypatch.setattr(config, "GLOBAL_DAILY_CHAT_LIMIT", 30)
    ip_a = {"X-Forwarded-For": "203.0.113.10"}
    ip_b = {"X-Forwarded-For": "203.0.113.20"}

    # Visitor A starts capped by per-IP (3), never the higher global (30).
    assert client.get("/status", headers=ip_a).json()["daily_remaining"] == 3
    assert client.post("/chat", headers=ip_a, json={"question": "q1"}).status_code == 200
    assert client.post("/chat", headers=ip_a, json={"question": "q2"}).status_code == 200
    assert client.get("/status", headers=ip_a).json()["daily_remaining"] == 1
    # Visitor B still has full per-IP allowance (3), less than global remaining (28).
    assert client.get("/status", headers=ip_b).json()["daily_remaining"] == 3

    # When global remaining drops below per-IP remaining, global caps both visitors.
    monkeypatch.setattr(config, "GLOBAL_DAILY_CHAT_LIMIT", 3)
    assert client.get("/status", headers=ip_a).json()["daily_remaining"] == 1
    assert client.get("/status", headers=ip_b).json()["daily_remaining"] == 1


def test_admin_auth_lockout_after_five_failures_per_ip(client, monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", 1)
    monkeypatch.setattr(config, "ADMIN_MAX_FAILURES", 5)
    monkeypatch.setattr(config, "ADMIN_LOCKOUT_SECONDS", 900)
    bad = {"X-API-Key": "wrong-key", "X-Forwarded-For": "203.0.113.50"}
    good = {"X-API-Key": ADMIN_SECRET, "X-Forwarded-For": "203.0.113.50"}
    other_ip_good = {"X-API-Key": ADMIN_SECRET, "X-Forwarded-For": "203.0.113.51"}

    for _ in range(5):
        assert client.delete("/documents/sample.pdf", headers=bad).status_code == 401

    # 6th attempt is locked out with 429 + Retry-After, even with the correct key.
    locked_resp = client.delete("/documents/sample.pdf", headers=good)
    assert locked_resp.status_code == 429
    assert int(locked_resp.headers["Retry-After"]) >= 800

    # Another IP is unaffected.
    assert client.delete("/documents/sample.pdf", headers=other_ip_good).status_code == 200


def test_admin_debug_ip_auth_demo_mode_and_no_key_logging(client, monkeypatch, caplog):
    # Disabled (403) when ADMIN_API_KEY is unset.
    monkeypatch.setattr(config, "ADMIN_API_KEY", "")
    assert client.get("/admin/debug/ip").status_code == 403

    # Requires valid X-API-Key even in DEMO_MODE=true; rejects missing/wrong key with 401.
    monkeypatch.setattr(config, "ADMIN_API_KEY", ADMIN_SECRET)
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", 1)
    assert client.get("/admin/debug/ip").status_code == 401
    assert client.get("/admin/debug/ip", headers={"X-API-Key": "wrong"}).status_code == 401

    with caplog.at_level(logging.INFO, logger="rag_api"):
        resp = client.get(
            "/admin/debug/ip",
            headers={"X-API-Key": ADMIN_SECRET, "X-Forwarded-For": "1.2.3.4, 203.0.113.77"},
        )
    assert resp.status_code == 200
    assert resp.json() == {
        "x_forwarded_for": "1.2.3.4, 203.0.113.77",
        "client_ip": "203.0.113.77",
        "trusted_proxy_count": 1,
    }
    assert ADMIN_SECRET not in caplog.text
    assert "X-API-Key" not in caplog.text


def test_docs_disabled_in_demo_mode():
    """In DEMO_MODE=true, /docs, /redoc, and /openapi.json must return 404."""
    import os
    import subprocess
    import sys

    env = os.environ.copy()
    env["DEMO_MODE"] = "true"
    code = (
        "from fastapi.testclient import TestClient; import app as m; "
        "c = TestClient(m.app); "
        "assert [c.get(p).status_code for p in ('/docs','/redoc','/openapi.json')] == [404,404,404]; "
        "print('DOCS_OFF_OK')"
    )
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert "DOCS_OFF_OK" in proc.stdout
