# Deployment Guide (Public Read-Only Demo)

> **Status:** Preparation only — nothing has been deployed or signed up for yet.  
> **Research date:** `2026-12-26` (verify limits again on the host pricing page right before deploying, as free tiers change frequently).  
> **Docker status on local machine:** `docker` is **not installed** on this Windows 11 machine, so [Dockerfile](../Dockerfile) has not been locally built or run yet.

---

## 1. Local Baseline Measurements (`DEMO_MODE=true`, mocked Groq)

Measured on Windows 11 + Python `3.13.13` (`venv/`) with real `all-MiniLM-L6-v2` embeddings and ChromaDB retrieval (zero real Groq calls):

| Metric | Current PyTorch (`sentence-transformers`) | ONNX Candidate (`ONNXMiniLM_L6_V2`, no `torch`) | Notes |
| --- | --- | --- | --- |
| Cold start | **`17.22 s`** (full FastAPI + Uvicorn + model) | **`0.58 s`** (model + Chroma only; FastAPI adds ~1–2 s) | HF Hub cached locally (`HF_HUB_OFFLINE=1`) |
| Idle RSS | **`539.8 MB`** (`1499.6 MB` private) | **`219.0 MB`** (`674.3 MB` private) | **-320.8 MB (-59%)** |
| Peak RSS (queries) | **`571.3 MB`** (`1525.8 MB` private) | **`235.2 MB`** (`684.8 MB` private) | 10 sequential `/chat` requests (PyTorch) / 20 eval queries (ONNX) |
| Avg latency | `28.9 ms` retrieval (`57.9 ms` mocked `/chat`) | `26.9 ms` retrieval | Excludes Groq network RTT |
| Disk size | `venv/` = `1390.9 MB`, `chroma_db/` = `4.9 MB`, `frontend/node_modules/` = `79.6 MB` | ONNX model cache = `166.4 MB` (`~87 MB` without tarball) | Drops `torch` completely |
| 20-Q eval parity | `hit@1=0.462`, `hit@6=0.923`, `chunk@6=1.000`, `hit@8=1.000`, `chunk@8=1.000` | **`hit@1=0.692`**, `hit@6=0.923`, `chunk@6=1.000`, `hit@8=1.000`, `chunk@8=1.000` | Exact parity at `k=3,4,5,6,8,20,30` (+0.230 at `k=1`) |

> **Critical takeaway:** PyTorch (`539.8 MB` idle / `571.3 MB` peak) **exceeds 512 MB free-tier RAM limits** and will OOM on Render Free, Railway Free, or Koyeb Free. Switching `ingest.py`/`retrieve.py` to `chromadb`'s built-in `ONNXMiniLM_L6_V2` (zero extra packages, `batch_size=16` during indexing so build-time spikes stay bounded — an unbatched 83-chunk index call peaked at `684.6 MB`) leaves ~220+ MB headroom inside 512 MB once FastAPI overhead (~30–40 MB) is included. **Production code has not been switched yet** — approve the ONNX switch before deploying to a 512 MB host.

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
| `ADMIN_API_KEY` | *(leave unset)* | **YES (if used)** | Unset keeps `/upload` & `DELETE` disabled (`403`) |
| `ALLOWED_ORIGINS` | `https://<your-project>.pages.dev` | No | Exact frontend origin (no trailing slash, no `*`) |
| `TRUSTED_PROXY_COUNT` | `1` *(verify post-deploy — see §5)* | No | Default in `config.py` is `0`; Render uses `1` in its `trust proxy` docs, verify empirically! |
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

Render's docs explain that inbound traffic routes through **Cloudflare edge → Render load balancers → your container**, and Render appends proxy entries to `X-Forwarded-For` (while its framework examples show `app.set('trust proxy', 1)` — see Render's DDoS/web-services docs via `https://render.com/docs/free` and Render's proxy-header docs, accessed `2026-12-26`). Because Render can append 1 or 2 hops depending on routing layer, **do not assume — verify empirically after deploying** (no public IP-echo endpoint needed):

1. Start with `TRUSTED_PROXY_COUNT=1` and temporarily set `CHAT_RATE_LIMIT_PER_MIN=2` on Render.
2. From **Network A** (e.g. your laptop Wi-Fi), send **3** `POST /chat` requests while changing a spoofed `X-Forwarded-For` header each time (`1.1.1.1`, `2.2.2.2`, `3.3.3.3`).
   - **Pass:** Request #3 returns `429` (spoofed left-most IPs ignored).
   - **Fail (`200` on #3):** `TRUSTED_PROXY_COUNT` is **too high** (you trusted a client-supplied hop). Decrease by `1`, redeploy, retest.
3. Immediately send `POST /chat` from **Network B** (e.g. phone on mobile data, NOT Wi-Fi).
   - **Pass:** Request returns `200` (distinct IP bucket from Network A).
   - **Fail (`429` immediately):** `TRUSTED_PROXY_COUNT` is **too low** (all users collapsed onto the proxy's IP). Increase by `1`, redeploy, retest.
4. Check Render's **private service logs** (`rag_api` logs `ip=...` per request) to confirm Network A and Network B show distinct real public IPs.
5. Restore `CHAT_RATE_LIMIT_PER_MIN=10` and redeploy.

---

## 6. Container Filesystem & Non-Root Notes

- [Dockerfile](../Dockerfile) runs as non-root `appuser` (UID `1000`), owns `/app`, bakes the model cache + `/app/chroma_db`, and writes the SQLite rate-limit DB to `/tmp/rate_limit.db` (ephemeral writable layer).
- **If deployed with a strict `--read-only` rootfs:**
  - Mount a writable `tmpfs` at `/tmp` (for `RATE_LIMIT_DB_PATH`). If `/tmp` is also unwritable, `ChatRateLimiter` logs `WARNING ... Rate-limit DB unavailable at ...; falling back to in-memory.` and continues serving.
  - Because ChromaDB's SQLite file opens read-write by default, either mount `/app/chroma_db` writable or copy `/app/chroma_db` into writable `/tmp/chroma_db` at container startup.
- Linux dependency lockfile: [Dockerfile](../Dockerfile) installs CPU-only `torch==2.15.0` from `https://download.pytorch.org/whl/cpu` first, then `requirements.txt` (no dev tools), and generates `/app/requirements-linux-lock.txt` **inside the Linux build** rather than reusing a Windows `pip freeze`.

---

## 7. Steps You Must Do Yourself

1. Decide whether to approve switching `ingest.py`/`retrieve.py`/`Dockerfile` to `ONNXMiniLM_L6_V2` (strongly recommended for 512 MB hosts).
2. Copy `data/RAG_Test_Document.pdf` → `demo_docs/RAG_Test_Document.pdf` and commit `demo_docs/` (keep the research paper and story PDF private!).
3. Sign up (free, no card) on **Render** and **Cloudflare**, and connect your GitHub repository.
4. Paste `GROQ_API_KEY` as a secret and set the env vars in §4 (Backend first → copy the Render URL into `VITE_API_URL` on Cloudflare Pages → update `ALLOWED_ORIGINS` on Render to the exact `*.pages.dev` URL).
5. Run the post-deploy `TRUSTED_PROXY_COUNT` check in §5 and confirm `/status` returns `uploads_enabled: false`, `demo_mode: true`, and `daily_remaining <= 30`.
