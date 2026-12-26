"""Update deployment URLs consistently across Render, Cloudflare CSP, and walkthrough docs.

Usage:
    python scripts/set_urls.py <api_url> <pages_url>
Example:
    python scripts/set_urls.py https://my-rag-api.onrender.com https://my-rag-ui.pages.dev
"""

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import urlparse


def _normalize_https_url(raw: str, label: str) -> str:
    cleaned = raw.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.netloc or parsed.path not in ("", "/"):
        raise ValueError(f"{label} must be an https origin with no path (got {raw!r}).")
    return f"https://{parsed.netloc}"


def apply_urls(root: Path, api_url: str, pages_url: str) -> dict[str, bool]:
    """Rewrite render.yaml, frontend/public/_headers, and docs/DEPLOY_WALKTHROUGH.md consistently."""
    api = _normalize_https_url(api_url, "api_url")
    pages = _normalize_https_url(pages_url, "pages_url")
    api_host = urlparse(api).netloc
    render_name = api_host.removesuffix(".onrender.com") if api_host.endswith(".onrender.com") else None

    changed: dict[str, bool] = {}

    # 1. render.yaml: ALLOWED_ORIGINS + service name (when using *.onrender.com)
    render_path = root / "render.yaml"
    old_render = render_path.read_text(encoding="utf-8")
    new_render = re.sub(
        r'(- key: ALLOWED_ORIGINS\s+value:\s*)"https://[^"]+"',
        rf'\1"{pages}"',
        old_render,
    )
    if render_name:
        new_render = re.sub(
            r"(?m)^(    name:\s*)\S+$",
            rf"\g<1>{render_name}",
            new_render,
            count=1,
        )
    render_path.write_text(new_render, encoding="utf-8")
    changed["render.yaml"] = new_render != old_render

    # 2. frontend/public/_headers: connect-src origin
    headers_path = root / "frontend" / "public" / "_headers"
    old_headers = headers_path.read_text(encoding="utf-8")
    new_headers = re.sub(
        r"(connect-src 'self' )https://[^\s;]+",
        rf"\1{api}",
        old_headers,
    )
    headers_path.write_text(new_headers, encoding="utf-8")
    changed["frontend/public/_headers"] = new_headers != old_headers

    # 3. docs/DEPLOY_WALKTHROUGH.md: backend/frontend URLs, service name, and example values
    wt_path = root / "docs" / "DEPLOY_WALKTHROUGH.md"
    old_wt = wt_path.read_text(encoding="utf-8")
    new_wt = re.sub(r"https://[a-zA-Z0-9.-]+\.onrender\.com", api, old_wt)
    new_wt = re.sub(r"https://[a-zA-Z0-9.-]+\.pages\.dev", pages, new_wt)
    if render_name:
        new_wt = re.sub(
            r"(- Name: `)[a-zA-Z0-9-]+(`)",
            rf"\g<1>{render_name}\2",
            new_wt,
        )
        new_wt = re.sub(
            r"(In Render Dashboard → `)[a-zA-Z0-9-]+(` → \*\*Environment\*\*)",
            rf"\g<1>{render_name}\2",
            new_wt,
        )
    wt_path.write_text(new_wt, encoding="utf-8")
    changed["docs/DEPLOY_WALKTHROUGH.md"] = new_wt != old_wt

    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description="Consistently update deployed backend & frontend URLs.")
    parser.add_argument("api_url", help="Backend HTTPS origin (e.g. https://rag-doc-qa-api.onrender.com)")
    parser.add_argument("pages_url", help="Frontend HTTPS origin (e.g. https://rag-doc-qa.pages.dev)")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()

    try:
        changed = apply_urls(args.root, args.api_url, args.pages_url)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    for path, did_change in changed.items():
        print(f"{'UPDATED' if did_change else 'UNCHANGED'}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
