"""Post-deploy live verification script for Render backend + Cloudflare Pages frontend.

Runs: /status, /documents, CORS preflight, frontend security headers, spoofed
X-Forwarded-For sanity check, and AT MOST ONE real POST /chat call (skipped
with --skip-chat). Never prints secrets or API keys.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request

TIMEOUT = 60  # Render free tier cold wake can take 30-60s.


def req(method: str, url: str, headers: dict | None = None, body: bytes | None = None):
    merged = {"User-Agent": "rag-doc-qa-smoke/1.0", **(headers or {})}
    r = urllib.request.Request(url, data=body, headers=merged, method=method)
    try:
        with urllib.request.urlopen(r, timeout=TIMEOUT) as resp:
            return resp.status, dict(resp.headers.items()), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers.items()), err.read().decode("utf-8", "replace")


def hdr(headers: dict, name: str) -> str:
    low = name.lower()
    for k, v in headers.items():
        if k.lower() == low:
            return v
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test deployed RAG backend & frontend.")
    parser.add_argument("--backend", required=True, help="Render backend URL (e.g. https://rag-doc-qa-api.onrender.com)")
    parser.add_argument("--frontend", required=True, help="Cloudflare Pages URL (e.g. https://rag-doc-qa.pages.dev)")
    parser.add_argument("--skip-chat", action="store_true", help="Skip the 1 real POST /chat call (0 Groq calls).")
    args = parser.parse_args()

    backend = args.backend.rstrip("/")
    frontend = args.frontend.rstrip("/")
    rows: list[tuple[str, bool, str]] = []

    def record(name: str, ok: bool, detail: str):
        rows.append((name, ok, detail))

    # 1. GET /status
    code, _, body = req("GET", f"{backend}/status")
    try:
        st = json.loads(body)
        ok = (
            code == 200
            and st.get("demo_mode") is True
            and st.get("uploads_enabled") is False
            and isinstance(st.get("daily_remaining"), int)
            and 0 <= st["daily_remaining"] <= 30
        )
        record("GET /status", ok, f"http={code} demo={st.get('demo_mode')} uploads={st.get('uploads_enabled')} rem={st.get('daily_remaining')}")
    except Exception:
        record("GET /status", False, f"http={code} non-JSON response")

    # 2. GET /documents
    code, _, body = req("GET", f"{backend}/documents")
    try:
        docs = json.loads(body).get("documents", [])
        ok = code == 200 and isinstance(docs, list) and len(docs) >= 1
        record("GET /documents", ok, f"http={code} count={len(docs)}")
    except Exception:
        record("GET /documents", False, f"http={code} non-JSON response")

    # 3. CORS preflight OPTIONS /chat from the Pages origin
    code, headers, _ = req(
        "OPTIONS",
        f"{backend}/chat",
        headers={
            "Origin": frontend,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    acao = hdr(headers, "Access-Control-Allow-Origin")
    record("CORS preflight", code in (200, 204) and acao == frontend and acao != "*", f"http={code} acao={acao!r}")

    # 4. Frontend security headers
    code, fheaders, _ = req("GET", f"{frontend}/")
    csp = hdr(fheaders, "Content-Security-Policy")
    xcto = hdr(fheaders, "X-Content-Type-Options")
    refp = hdr(fheaders, "Referrer-Policy")
    record("FE CSP header", code == 200 and "frame-ancestors 'none'" in csp and backend in csp, f"present={bool(csp)} has_backend={backend in csp}")
    record("FE X-Content-Type-Options", xcto.lower() == "nosniff", f"value={xcto!r}")
    record("FE Referrer-Policy", bool(refp), f"value={refp!r}")

    # 5. Spoofed X-Forwarded-For sanity check (never sends secrets or leaks IPs).
    code, _, body = req("GET", f"{backend}/status", headers={"X-Forwarded-For": "1.1.1.1, 2.2.2.2"})
    record("Spoofed XFF /status", code == 200, f"http={code} (verify exact hop via /admin/debug/ip)")

    # 6. ONE real POST /chat request (max 1 Groq call)
    if args.skip_chat:
        record("POST /chat (1 call)", True, "SKIPPED (--skip-chat)")
    else:
        payload = json.dumps({"question": "What is the overdue fine per book per day?"}).encode("utf-8")
        code, _, body = req("POST", f"{backend}/chat", headers={"Content-Type": "application/json"}, body=payload)
        try:
            data = json.loads(body)
            ans = str(data.get("answer", ""))
            srcs = data.get("sources", [])
            ok = code == 200 and bool(ans) and len(srcs) >= 1
            record("POST /chat (1 call)", ok, f"http={code} ans_len={len(ans)} sources={len(srcs)}")
        except Exception:
            record("POST /chat (1 call)", False, f"http={code} non-JSON response")

    print("\n| Check | Result | Detail |")
    print("| --- | :---: | --- |")
    failed = 0
    for name, ok, detail in rows:
        print(f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |")
        if not ok:
            failed += 1
    print(f"\nSummary: {len(rows) - failed}/{len(rows)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
