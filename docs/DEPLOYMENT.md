# Deployment Guide (Public Read-Only Demo)

> **Status:** Preparation only — nothing has been deployed or signed up for yet.  
> **Research date:** `2026-12-26` (verify limits again on the host pricing page right before deploying, as free tiers change frequently).  
> **Docker status on local machine:** `docker` is **not installed** on this Windows 11 machine, so [Dockerfile](../Dockerfile) has not been locally built or run yet.

---

## 1. Local Baseline Measurements (`DEMO_MODE=true`, mocked Groq)

Measured on Windows 11 + Python `3.13.13` (`venv/`) with real `all-MiniLM-L6-v2` embeddings and ChromaDB retrieval (zero real Groq calls):

| Metric | Current PyTorch (`EMBEDDING_BACKEND=torch`) | ONNX (`EMBEDDING_BACKEND=onnx`, no `torch`) | Notes |
| --- | --- | --- | --- |
| Cold start | **`17.22 s`** (full FastAPI + Uvicorn + model) | **`0.58 s`** (model + Chroma only; FastAPI adds ~1–2 s) | Cached locally (`HF_HUB_OFFLINE=1` / baked ONNX files) |
| Idle RSS | **`539.8 MB`** (`1499.6 MB` private) | **`219.0 MB`** (`674.3 MB` private) | **-320.8 MB (-59%)** |
| Peak RSS (queries) | **`571.3 MB`** (`1525.8 MB` private) | **`235.2 MB`** (`684.8 MB` private) | 10 mocked `/chat` (PyTorch) / 20 eval queries (ONNX) |
| Avg latency | `28.9 ms` retrieval (`57.9 ms` mocked `/chat`) | `26.9 ms` retrieval | Excludes Groq network RTT |
| Disk size | `venv/` = `1390.9 MB`, `chroma_db/` = `4.9 MB`, `frontend/node_modules/` = `79.6 MB` | ONNX model cache = `166.4 MB` (`~87 MB` after removing `.tar.gz`) | Drops `torch` + `sentence-transformers` from Docker image |
| 20-Q parity (`eval.py` **ALL-pages** metric, fresh indexes) | `hit@1=0.462 (6/13)`, `chunk@1=0.385 (5/13)`, `hit@6=0.923 (12/13)`, `chunk@6=1.000 (13/13)`, `hit@8=1.000`, `chunk@8=1.000` | `hit@1=0.462 (6/13)`, `chunk@1=0.385 (5/13)`, `hit@6=0.923 (12/13)`, `chunk@6=1.000 (13/13)`, `hit@8=1.000`, `chunk@8=1.000` | **0/20** rank/hit diffs; **0.0000** rounded cosine delta across all top-6 pairs; raw float32 vector diff `max=1.51e-07`, `mean=3.55e-08` |

> **Correction:** An earlier quick script checked `ANY` expected page instead of `eval.py`'s `ALL` expected pages, which made multi-page Q5/Q6/Q15 appear as `hit@1=0.692` instead of `0.462`. Re-running on two freshly built indexes with `eval.py`'s exact `ALL`-pages definition confirms **both backends score `0.462 (6/13)` at `k=1`**.
>
> **Docker status:** `Dockerfile` now installs **only** `requirements-onnx.txt` (`EMBEDDING_BACKEND=onnx`, batch size `16`, non-root `appuser`, ONNX files baked in and `.tar.gz` removed). Local `docker` is not installed, so [ci.yml](../.github/workflows/ci.yml) validates `--memory=512m --memory-swap=512m --network=none`, offline non-root model load, `/status`, 5 concurrent mocked `/chat` requests, and `OOMKilled=false` on Ubuntu.

---

## 2. Free Hosting Comparison (as of `2026-12-26`)

### (a) FastAPI Backend

| Host | RAM | CPU | Disk Persistence | Sleep / Idle | Build Limits | Docker? | Credit Card? | Sources |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Render Free** | `512 MB` | `~0.1 vCPU` (shared) | Ephemeral only (paid disks only) | Sleeps after `15 min` idle (`30–60 s` wake) | `500` build min/mo; `750` instance hrs/mo | **Yes** | **No** | [render.com/docs/free](https://render.com/docs/free), Render Pricing & Build Pipeline docs (accessed `2026-12-26`) |
| **Railway Free** | `0.5 GB` (`500 MB`) | `1 vCPU` | `1 GB` ephemeral; `0.5 GB` persistent volume (max 1) | Sleeps after `5–10 min` outbound idle | Free builds; `4 GB` max image; `$5/mo` usage credit (pauses when spent) | **Yes** | **No** | `docs.railway.com` Free plan / disk / build docs (accessed `2026-12-26`) |
| **Hugging Face Spaces (Docker, CPU Basic)** | `16 GB` | `2 vCPU` | `50 GB` ephemeral | Sleeps after `48 h` idle | Standard Space builds | **Yes** | **Requires HF PRO (`$9/mo`)** for new Docker/Gradio Spaces (Static & up to 2 ZeroGPU Gradio remain free) | `huggingface.co` Pricing & Spaces Overview docs (accessed `2026-12-26`) |
| **Koyeb Free** | `512 MB` | `0.1 vCPU` | `2 GB` SSD (ephemeral) | Sleeps after `1 h` idle (`~1–5 s` wake) | Standard build limits | **Yes** | **Yes** (fraud pre-auth hold, ~$29) | Koyeb / `snapdeploy.dev` 2026 summaries (accessed `2026-12-26`) |
| **Fly.io Free** | `256–512 MB` (up to 3 small Machines via `$5/mo` credit) | shared-cpu-1x | Paid volumes billed separately | Configurable autostop/autostart | Standard Docker builds | **Yes** | **Yes** (after 7-day `$1` trial) | `fly.io` docs (accessed `2026-12-26`) |

### (b) Static React Frontend

| Host | Bandwidth / Traffic | Build Limits | File Limits | Commercial Use | Exceed-Limit Behavior | Credit Card? | Sources |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Cloudflare Pages Free** | **Unlimited** static | `500` builds/mo, `1` concurrent, `20 min` timeout | `20,000` files, `25 MiB`/file | **Allowed** | Blocks new builds; site stays live | **No** | [developers.cloudflare.com/pages/platform/limits](https://developers.cloudflare.com/pages/platform/limits/) (accessed `2026-12-26`) |
| **Vercel Hobby** | `100 GB/mo` transfer, `1M` CDN req/mo | `100` deploys/day, `45 min` timeout | `100 MB`/file | **Personal only** | Project paused (~30 days) | **No** | `vercel.com/docs/plans/hobby` (accessed `2026-12-26`) |
| **Netlify Free** | `300 credits/mo` pool (`~15 GB` @ 20 credits/GB) | `~20` prod deploys (@ 15 credits/deploy) | Standard | **Allowed** | **All team sites paused** until reset | **No** | `docs.netlify.com` credit-based plans (accessed `2026-12-26`) |

### Recommendation
**Render Free (backend, after switching to `ONNXMiniLM_L6_V2`) + Cloudflare Pages Free (frontend).**
- **Why:** `$0`, **no credit card required** on either service, Docker support on Render Free, **unlimited static bandwidth** on Cloudflare Pages without Vercel Hobby's personal-only restriction, and `ONNXMiniLM_L6_V2` comfortably fits in Render's `512 MB` RAM with exact 20-question retrieval parity.
- *(If you prefer to keep PyTorch unchanged without ONNX, use a paid Hugging Face PRO `$9/mo` Docker Space for `16 GB` RAM.)*

---

## 3. Demo Documents (Redistribution Audit)

Place **only redistributable PDFs** in [demo_docs/](../demo_docs/README.md) before building the Docker image (never bake `data/`):

- **Safe candidate:** `data/RAG_Test_Document.pdf` — synthetic fictional *"Northstar University / Fictional Test Corpus"* created with ReportLab on `2026-12-22`. Copy it to `demo_docs/RAG_Test_Document.pdf`.
- **Keep private (do NOT redistribute or copy to `demo_docs/`):**
  - `data/Tuning_as_the_Tenant_-_RLS_index_advisor.pdf` (third-party research paper)
  - `data/short story for rag system.pdf` (copyrighted story booklet)

Build the index locally or inside Docker using [scripts/build_demo_index.py](../scripts/build_demo_index.py):
```bash
python scripts/build_demo_index.py --docs-dir demo_docs --chroma-path chroma_db --reset
```

---

## 4. Environment Variables

### Backend (Render Dashboard → Environment)

| Variable | Value | Secret? | Notes |
| --- | --- | --- | --- |
| `GROQ_API_KEY` | `<your Groq key>` | **YES (Secret)** | Paste in dashboard only; never commit |
| `LLM_MODEL` | `openai/gpt-oss-120b` | No | Optional; defaults to this in `config.py` (fallback: `qwen/qwen3.6-27b`) |
| `DEMO_MODE` | `true` | No | Disables upload & delete even if `ADMIN_API_KEY` were set |
| `EMBEDDING_BACKEND` | `onnx` | No | Default in `Dockerfile`; local dev defaults to `torch`. Switching backends requires rebuilding `chroma_db/` (metadata guard raises `RuntimeError`). |
| `ADMIN_API_KEY` | *(leave unset)* | **YES (if used)** | Unset keeps `/upload`, `DELETE`, and `/admin/debug/ip` disabled (`403`). Set temporarily only to run §5 diagnostic check, then remove. |
| `ALLOWED_ORIGINS` | `https://<your-project>.pages.dev` | No | Exact frontend origin (no trailing slash, no `*`) |
| `TRUSTED_PROXY_COUNT` | `3` *(verified empirically on Render `2026-12-27` — see §5)* | No | Default in `config.py` is `0`; live `/admin/debug/ip` showed `client, cloudflare_edge, render_internal_lb` (`hops[-3]`) |
| `GLOBAL_DAILY_CHAT_LIMIT` | `30` | No | Global daily cap across all visitors |
| `CHAT_RATE_LIMIT_PER_DAY` | `40` | No | Per-IP daily cap (`/status` reports `min(global_rem, ip_rem)`) |
| `CHAT_RATE_LIMIT_PER_MIN` | `10` | No | Per-IP burst cap |
| `RATE_LIMIT_DB_PATH` | `/tmp/rate_limit.db` | No | Ephemeral writable path; falls back to in-memory with a `WARNING` log if unwritable |
| `CHROMA_PATH` | `/app/chroma_db` | No | Pre-ingested read-only demo index baked into image |
| `DATA_DIR` | `/app/data` | No | Unused while `DEMO_MODE=true`; owned by non-root `appuser` |
| `HF_HUB_OFFLINE` | `1` | No | Set inside `Dockerfile` after baking model cache |

### Frontend (Cloudflare Pages → Settings → Environment variables)

| Variable | Value | Secret? | Notes |
| --- | --- | --- | --- |
| `VITE_API_URL` | `https://<your-service>.onrender.com` | No | Public URL (no trailing slash); **never put API keys in `frontend/`** |

Build settings on Cloudflare Pages: Root directory `frontend`, Build command `npm run build`, Output directory `dist`.

---

## 5. `TRUSTED_PROXY_COUNT` on Render & Post-Deploy Verification

Render's docs explain that inbound traffic routes through **Cloudflare edge → Render load balancers → your container**, and Render appends proxy entries to `X-Forwarded-For` (while its framework examples show `app.set('trust proxy', 1)` — see Render's DDoS/web-services docs via `https://render.com/docs/free` and Render's proxy-header docs, accessed `2026-12-26`). Because Render can append 1 or 2 hops depending on routing layer, **do not assume — verify empirically after deploying**:

### Option A — Admin Diagnostic Endpoint (`GET /admin/debug/ip`)
1. Temporarily set a strong random `ADMIN_API_KEY` in the Render dashboard and redeploy (keep `DEMO_MODE=true` — `/upload` and `DELETE` remain blocked, while `/admin/debug/ip` works when keyed and returns `403` whenever `ADMIN_API_KEY` is unset).
2. Find your public IP on **both** devices (e.g. visit `https://api.ipify.org` in a browser on each device):
   - **Laptop on Wi-Fi** → note `WIFI_IP`
   - **Phone on mobile data (Wi-Fi OFF)** → note `MOBILE_IP`
3. Call `/admin/debug/ip` from **laptop on Wi-Fi**:
   ```bash
   curl -H "X-API-Key: <ADMIN_API_KEY>" -H "X-Forwarded-For: 1.1.1.1" https://<your-service>.onrender.com/admin/debug/ip
   ```
   Inspect `x_forwarded_for`, `client_ip`, and `trusted_proxy_count`. Confirm `1.1.1.1` is ignored and `client_ip` equals **`WIFI_IP`**.
4. Call `/admin/debug/ip` from **phone on mobile data** (same URL + header, e.g. via Termux / HTTP client app, or curl tethered to mobile hotspot): confirm `client_ip` equals **`MOBILE_IP`**.
   - If `client_ip` is `1.1.1.1`, `TRUSTED_PROXY_COUNT` is **too high** — decrement by `1`.
   - If `client_ip` is an internal/Cloudflare/Render proxy IP (same on both Wi-Fi and mobile), `TRUSTED_PROXY_COUNT` is **too low** — increment by `1`.
5. **Remove `ADMIN_API_KEY`** from the Render dashboard and redeploy so `/admin/debug/ip` returns `403` again.

### Option B — Behavioral Rate-Limit Check (no admin key needed)
1. Temporarily set `CHAT_RATE_LIMIT_PER_MIN=2` on Render.
2. From **Wi-Fi**, send **3** `POST /chat` requests while changing a spoofed `X-Forwarded-For` header each time (`1.1.1.1`, `2.2.2.2`, `3.3.3.3`): request #3 must return `429`.
3. Immediately send `POST /chat` from **phone on mobile data**: it must return `200` (separate IP bucket).
4. Restore `CHAT_RATE_LIMIT_PER_MIN=10`.

---

## 6. Container Filesystem & Non-Root Notes

- [Dockerfile](../Dockerfile) runs as non-root `appuser` (UID `1000`), owns `/app`, bakes the model cache + `/app/chroma_db`, and writes the SQLite rate-limit DB to `/tmp/rate_limit.db` (ephemeral writable layer).
- **If deployed with a strict `--read-only` rootfs:**
  - Mount a writable `tmpfs` at `/tmp` (for `RATE_LIMIT_DB_PATH`). If `/tmp` is also unwritable, `ChatRateLimiter` logs `WARNING ... Rate-limit DB unavailable at ...; falling back to in-memory.` and continues serving.
  - Because ChromaDB's SQLite file opens read-write by default, either mount `/app/chroma_db` writable or copy `/app/chroma_db` into writable `/tmp/chroma_db` at container startup.
- Linux dependency lockfile: [Dockerfile](../Dockerfile) installs **only** `requirements-onnx.txt` (zero `torch`, zero `sentence-transformers`, zero dev tools), bakes the extracted ONNX model files under `/home/appuser/.cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx/` (owned by UID `1000`, `.tar.gz` removed), and generates `/app/requirements-linux-lock.txt` **inside the Linux build** rather than reusing a Windows `pip freeze`.

---

## 7. Steps You Must Do Yourself

1. Copy `data/RAG_Test_Document.pdf` → `demo_docs/RAG_Test_Document.pdf` and commit `demo_docs/` (keep the research paper and story PDF private!).
2. Create a **private** GitHub repository and push `main` so [ci.yml](../.github/workflows/ci.yml) runs `pytest` and the 512 MB `--network=none` Docker test on Ubuntu.
3. Sign up (free, no card) on **Render** and **Cloudflare**, and connect your GitHub repository.
4. Paste `GROQ_API_KEY` as a secret and set the env vars in §4 (Backend first → copy the Render URL into `VITE_API_URL` on Cloudflare Pages → update `ALLOWED_ORIGINS` on Render to the exact `*.pages.dev` URL).
5. Run the post-deploy `TRUSTED_PROXY_COUNT` check in §5 (remove `ADMIN_API_KEY` afterward!) and confirm `/status` returns `uploads_enabled: false`, `demo_mode: true`, and `daily_remaining <= 30`.
