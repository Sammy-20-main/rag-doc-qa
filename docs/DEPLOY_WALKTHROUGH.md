# Deployment Walkthrough (Render Free + Cloudflare Pages Free)

> **Status:** Nothing is deployed and no accounts have been created yet.  
> **Predicted URLs** (based on the names in [render.yaml](../render.yaml) — verify exact assigned URLs after creation):
> - Backend (Render): `https://rag-doc-qa-api-9cbp.onrender.com`
> - Frontend (Cloudflare Pages): `https://rag-doc-qa.pages.dev`
>
> **Deploy order:** **1) Render backend → 2) Cloudflare Pages frontend → 3) Update `ALLOWED_ORIGINS` on Render & redeploy → 4) Proxy-hop check → 5) Live smoke test.**
>
> **Never paste secret values (`GROQ_API_KEY`, `ADMIN_API_KEY`) in chat or commit them to git.**

---

## Step 1 — Verify Repo & CI First
1. **[AGENT DOES THIS]** Confirm `Sammy-20-main/rag-doc-qa` is **private**, `backup-before-rewrite` is local only, CI (`gitleaks`, `pytest`, `docker-512m` including real production `CMD`) is green, and `requirements-onnx-lock.txt` is committed with `--require-hashes`.
2. **[YOU DO THIS]** *(Optional, do not rush)* Decide whether to keep, archive, or delete the old public repo `Sammy-20-main/RAG-system-` (7 commits, last updated `2026-12-23`).

---

## Step 2 — Deploy Backend on Render Free (`render.yaml` Blueprint)
1. **[YOU DO THIS]** Sign up / log in at `https://dashboard.render.com` (free tier, no credit card required) and connect your GitHub account (`Sammy-20-main`). Grant access only to **`rag-doc-qa`**.
2. **[YOU DO THIS]** Click **New + → Blueprint**, select **`Sammy-20-main/rag-doc-qa`**, branch **`main`**. Render reads [render.yaml](../render.yaml) (spec: https://render.com/docs/blueprint-spec).
3. **[YOU DO THIS]** Verify the auto-filled non-secret fields:
   - Name: `rag-doc-qa-api`
   - Runtime: `Docker` | Plan: `Free` | Branch: `main`
   - Health Check Path: `/status`
   - `DEMO_MODE`: `true`
   - `EMBEDDING_BACKEND`: `onnx`
   - `DECOMPOSE_COMPARISONS`: `false`
   - `GLOBAL_DAILY_CHAT_LIMIT`: `30`
   - `CHAT_RATE_LIMIT_PER_DAY`: `40`
   - `CHAT_RATE_LIMIT_PER_MIN`: `10`
   - `TRUSTED_PROXY_COUNT`: `3` *(verified empirically `2026-12-27`: `client, cloudflare_edge, render_internal_lb`)*
   - `RATE_LIMIT_DB_PATH`: `/tmp/rate_limit.db`
   - `ALLOWED_ORIGINS`: `https://rag-doc-qa.pages.dev` *(temporary until Step 3 gives the exact Pages URL)*
   - Auto-deploy trigger: `checksPass` (waits for GitHub Actions CI to pass before deploying)
4. **[YOU DO THIS]** **Secrets (`sync: false`):**
   - `GROQ_API_KEY` (**SECRET** — paste directly in the Render dashboard from `console.groq.com/keys`).
   - `ADMIN_API_KEY` (**OPTIONAL SECRET** — leave blank for public demo; set only temporarily during Step 5 proxy check).
5. **[YOU DO THIS]** Click **Apply / Create Blueprint**. Wait for the first Docker build to finish and copy the assigned service URL (Render assigned `https://rag-doc-qa-api-9cbp.onrender.com` while keeping Blueprint service name `rag-doc-qa-api`).
6. **[IF A NAME IS ALREADY TAKEN]** If `rag-doc-qa-api` on Render or `rag-doc-qa` on Cloudflare Pages is already taken, pick any unique names and run:
   ```powershell
   .\venv\Scripts\python.exe scripts/set_urls.py https://<your-api>.onrender.com https://<your-pages>.pages.dev
   ```
   That updates `render.yaml`, `frontend/public/_headers` (`connect-src`), and this walkthrough consistently. Commit and push to `main` so CI and Blueprint stay in sync.

---

## Step 3 — Deploy Frontend on Cloudflare Pages Free
*(Note: our React app has no client-side router, so **no `_redirects` SPA fallback** is needed. Security headers + CSP live in [frontend/public/_headers](../frontend/public/_headers) and are copied into `dist/` automatically by Vite.)*

1. **[YOU DO THIS]** Sign up / log in at `https://dash.cloudflare.com` (free tier, no credit card required).
2. **[YOU DO THIS]** Go to **Workers & Pages → Create → Pages → Connect to Git**, select **`Sammy-20-main/rag-doc-qa`**, branch **`main`**.
3. **[YOU DO THIS]** Enter these exact build settings (ref: `https://developers.cloudflare.com/pages/configuration/build-configuration/`):
   - Framework preset: `None` (or `Vite`)
   - Root directory: **`frontend`**
   - Build command: **`npm run build`**
   - Build output directory: **`dist`**
4. **[YOU DO THIS]** Under **Environment variables (Production)**, add:
   - `NODE_VERSION` = **`22`** (matches local Node `v22.16.0`)
   - `VITE_API_URL` = **`https://<your-exact-render-url>`** (no trailing slash; **not a secret**)
5. **[YOU DO THIS]** Click **Save and Deploy**. Copy the assigned `https://<project>.pages.dev` URL.
6. **[AGENT DOES THIS — if your assigned URL differs from `https://rag-doc-qa-api-9cbp.onrender.com`]** Run `scripts/set_urls.py` to update `render.yaml`, `frontend/public/_headers` (`connect-src`), and this walkthrough, then commit and push.

---

## Step 4 — Lock `ALLOWED_ORIGINS` on Render & Redeploy
1. **[YOU DO THIS]** In Render Dashboard → `rag-doc-qa-api` → **Environment**, set:
   - `ALLOWED_ORIGINS` = **`https://<your-exact-pages-url>`** (exact origin, no trailing slash, no `*`)
2. **[YOU DO THIS]** Trigger **Manual Deploy → Deploy latest commit** so the backend reloads CORS.

---

## Step 5 — Verify `TRUSTED_PROXY_COUNT` (from `docs/DEPLOYMENT.md` §5)
1. **[YOU DO THIS]** In Render Dashboard, temporarily set `ADMIN_API_KEY` (**SECRET** — any long random string, never paste in chat) and redeploy.
2. **[YOU DO THIS]** Check public IPs on both devices by visiting `https://api.ipify.org`:
   - Laptop on Wi-Fi → `WIFI_IP`
   - Phone on mobile data (**Wi-Fi OFF**) → `MOBILE_IP`
3. **[YOU DO THIS]** From your laptop on Wi-Fi, run:
   ```bash
   curl -H "X-API-Key: <ADMIN_API_KEY>" -H "X-Forwarded-For: 1.1.1.1" https://<your-render-url>/admin/debug/ip
   ```
   - Confirm `client_ip` equals **`WIFI_IP`** (and NOT `1.1.1.1`).
4. **[YOU DO THIS]** Repeat from your phone on mobile data (Termux / HTTP app, or laptop tethered to phone hotspot): confirm `client_ip` equals **`MOBILE_IP`**.
   - If `client_ip` is `1.1.1.1`, `TRUSTED_PROXY_COUNT` is **too high** → decrement by `1`.
   - If both devices show the same proxy IP, `TRUSTED_PROXY_COUNT` is **too low** → increment by `1`.
5. **[YOU DO THIS]** **Remove `ADMIN_API_KEY`** from Render and redeploy so `/admin/debug/ip` returns `403` again.

---

## Step 6 — Run Live Smoke Test (`max 1` Groq call)
1. **[YOU DO THIS]** Run from the repo root (use `--skip-chat` first for `0` Groq calls, then drop `--skip-chat` for 1 real `/chat`):
   ```powershell
   .\venv\Scripts\python.exe scripts/smoke_live.py --backend https://<your-render-url> --frontend https://<your-pages-url> --skip-chat
   .\venv\Scripts\python.exe scripts/smoke_live.py --backend https://<your-render-url> --frontend https://<your-pages-url>
   ```
2. **[YOU DO THIS]** Confirm all rows print `PASS`, then open your Pages URL in a browser and confirm:
   - `"Read-only demo"` banner shows `<= 30 questions left today`
   - No upload zone, delete buttons, or admin key box appear
   - No console errors or CSP violations in DevTools

---

## If the First Deploy Fails

- **Port binding error (`No open ports detected`):** Confirm Render is using [Dockerfile](../Dockerfile) (not a native Python build) and nothing overrides `CMD`. Our `CMD` binds `0.0.0.0` on `${PORT:-8000}` (Render injects `PORT=10000`, tested in CI).
- **Health-check timeout / slow cold start:** Render polls `healthCheckPath: /status`. Model loading runs in a **background warm-up thread** so `/status` responds immediately without waiting for ONNX. If `/status` still times out, check Render logs for import errors or missing `chroma_db/`. Note the first `/chat` after a cold wake may still wait briefly if it arrives before `"Embedder warm-up completed"` appears in logs.
- **Build memory / OOM during image build:** Confirm Render builds from `Dockerfile` using `requirements-onnx-lock.txt` (`--require-hashes`, zero `torch`/`sentence-transformers`) — **never** `requirements.txt` (which pulls PyTorch). Check build logs to confirm `torch` is not being downloaded.
- **`ALLOWED_ORIGINS` mismatch / CORS error in browser:** Browser console shows `blocked by CORS policy`. Check Render → Environment → `ALLOWED_ORIGINS`: it must be the **exact** `https://<project>.pages.dev` origin with **no trailing slash** and **no `*`**. Remember to **redeploy** Render after editing env vars.
- **CSP blocked requests (`Refused to connect/load`):** Check DevTools Console for the violated directive:
  - `connect-src` blocking your backend URL → run `python scripts/set_urls.py <api_url> <pages_url>`, commit, push, and let Cloudflare Pages rebuild `dist/_headers`.
  - `font-src` / `style-src` blocking Google Fonts → confirm `https://fonts.googleapis.com` and `https://fonts.gstatic.com` remain intact in [frontend/public/_headers](../frontend/public/_headers) (verified by `frontend/e2e/csp.spec.js`).
