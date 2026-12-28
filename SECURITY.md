# Security Policy

## Reporting a Vulnerability

Please report security issues **privately** using GitHub Security Advisories:

- Go to **Security → Advisories → Report a vulnerability** on this repository (`https://github.com/Sammy-20-main/rag-doc-qa/security/advisories/new`).
- Do **not** open a public GitHub issue for suspected vulnerabilities or leaked credentials.
- Please include reproduction steps, affected endpoint or file, and impact. I aim to acknowledge reports within a few days (best-effort maintenance on a portfolio project).

---

## Logging & Privacy

The FastAPI backend logs **request metadata only**: HTTP method, path, status code, response timing (`ms`), client IP (used for rate limiting), and question length (`q_len`) on `POST /chat`. It **never** logs request bodies, question text, or the `Authorization` / `X-API-Key` headers. Note that hosting providers (Render) retain emitted runtime logs per their own retention policy.

---

## Known Advisories

Last reviewed: 2026-12-27 UTC; the maintainer rechecks monthly.

All **20 Dependabot alerts** correspond to **8 distinct upstream advisories** across two Python packages (`chromadb==1.5.9` and `orjson==3.13.0`), both at their **latest PyPI releases** with **no patched version available** as of 2026-12-27 UTC. The 16 `chromadb` alerts (HTTP server / RBAC / multi-tenant APIs) are dismissed as `not_used` — **they apply if the ChromaDB HTTP server or multi-tenant mode is ever enabled**. The 4 `orjson` alerts remain **open** until an upstream fix `>3.13.0` ships.

- `npm audit` (including dev dependencies in `frontend/`): **0 vulnerabilities**.
- `pip-audit -r requirements-dev.txt`: **0 vulnerabilities**.
- `pip-audit` on `requirements-onnx-lock.txt` (91 packages) and `requirements-torch.txt` (108 packages): **13 rows** matching the same **8 distinct advisories** (5 duplicated across PYSEC/GHSA feeds). Dependabot reports 20 because the 4 `chromadb` advisories are repeated across 4 Python manifests (`requirements.txt`, `requirements-torch.txt`, `requirements-onnx.txt`, `requirements-onnx-lock.txt`).

> **Scope note:** Reachability below describes how this repository is configured and what was verified locally (`EMBEDDING_BACKEND=onnx`, embedded `PersistentClient`, `DEMO_MODE=true`). It is **not** a formal proof of invulnerability, and we revisit pins whenever newer upstream releases ship.

| Package (Pinned / Latest) | Advisory (Severity) | Upstream Fix? | Observed Reachability in This Deployment | Uncertainty / Caveat |
| --- | --- | :---: | --- | --- |
| `chromadb==1.5.9` (latest, 2026-05-05) | `GHSA-f4j7-r4q5-qw2c` / `CVE-2026-45829` (critical) | None | Targets pre-auth `POST /api/v2/tenants/{tenant}/databases/{db}/collections` with `trust_remote_code=true`. We only call `chromadb.PersistentClient(path=...)` directly; we never start Chroma's HTTP server (`chromadb/server/fastapi`), never expose collection-creation endpoints, and do not install `sentence-transformers` in the Docker image. | Did not audit Chroma's compiled Rust bindings (`chromadb_rust_bindings`) for unrelated paths; applies if anyone reuses `chromadb` in HTTP server mode. |
| `chromadb==1.5.9` | `GHSA-36p7-vc44-83pf` / `CVE-2026-45833` (critical) | None | Targets authenticated `UPDATE_COLLECTION` on `/api/v2/.../collections/{id}` with `trust_remote_code=true`. Same mitigation: no Chroma HTTP server, no user-supplied embedding-function config, no `sentence-transformers` in the container. | Same caveat as above; `sentence_transformer_embedding_function.py` accepts `**kwargs`. |
| `chromadb==1.5.9` | `GHSA-2wm9-hf6c-p5cr` / `CVE-2026-45830` (high) | None | Targets cross-tenant read/write/delete authorization in Chroma's multi-tenant server API. We run a single embedded collection with no tenant API or Chroma auth layer. | Not applicable only while kept single-collection embedded; unsafe for multi-tenant server use without an upstream fix. |
| `chromadb==1.5.9` | `GHSA-xph7-9rjv-w5fr` / `CVE-2026-45831` (high) | None | Targets `SimpleRBACAuthorizationProvider` tenant/database/collection scoping. Grep confirms `SimpleRBACAuthorizationProvider` exists only in `chromadb/auth/simple_rbac_authz/__init__.py` and `chromadb/test/conftest.py`; never configured or imported by this app. | Same caveat: revisit if RBAC or multi-user collections are ever added. |
| `orjson==3.13.0` (latest, 2026-10-07) | `GHSA-x24x-6cph-g679` / `CVE-2026-120506` (critical), `GHSA-8w9h-qcf8-jg86` / `CVE-2026-111182` (high), `GHSA-gxwc-9pfr-x84p` / `CVE-2026-111186` (high), `GHSA-xx49-6mph-j9xm` / `CVE-2026-111189` (medium) | None | Zero direct `orjson` imports or calls in our repo. Within `chromadb`, `orjson` is referenced only in `api/async_fastapi.py`, `api/base_http_client.py`, `api/fastapi.py`, and `server/fastapi/__init__.py`. An empirical spy test over `ingest_pdf()` + `retrieve_chunks()` in `EMBEDDING_BACKEND=onnx` recorded **0 calls** to `orjson.dumps` / `orjson.loads`. FastAPI uses its default `JSONResponse` (stdlib `json`), not `ORJSONResponse`. | `chromadb.api.base_http_client` eagerly imports `orjson` into `sys.modules`. Did not spy-test every transitive dependency (`groq`, `huggingface_hub`, `kubernetes`, etc.) on rare error branches. |
