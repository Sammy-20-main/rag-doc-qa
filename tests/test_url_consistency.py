"""Consistency tests verifying Render, CSP _headers, and DEPLOY_WALKTHROUGH URLs match."""

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import set_urls


def _extract_urls(root: Path) -> dict[str, str]:
    render_txt = (root / "render.yaml").read_text(encoding="utf-8")
    headers_txt = (root / "frontend" / "public" / "_headers").read_text(encoding="utf-8")
    wt_txt = (root / "docs" / "DEPLOY_WALKTHROUGH.md").read_text(encoding="utf-8")

    m_name = re.search(r"(?m)^    name:\s*(\S+)$", render_txt)
    m_origin = re.search(r'- key: ALLOWED_ORIGINS\s+value:\s*"(https://[^"]+)"', render_txt)
    m_csp = re.search(r"connect-src 'self' (https://[^\s;]+)", headers_txt)
    m_wt_api = re.search(r"Backend \(Render\): `(https://[^`]+)`", wt_txt)
    m_wt_pages = re.search(r"Frontend \(Cloudflare Pages\): `(https://[^`]+)`", wt_txt)

    assert m_name and m_origin and m_csp and m_wt_api and m_wt_pages
    return {
        "render_name": m_name.group(1),
        "render_allowed_origin": m_origin.group(1),
        "csp_connect_src": m_csp.group(1),
        "wt_api": m_wt_api.group(1),
        "wt_pages": m_wt_pages.group(1),
    }


def test_repo_deployment_urls_agree():
    urls = _extract_urls(ROOT)
    assert urls["csp_connect_src"] == urls["wt_api"]
    assert urls["render_allowed_origin"] == urls["wt_pages"]
    # Render may append a unique 4-char suffix to the assigned subdomain while
    # keeping the Blueprint service name unchanged (so Blueprint sync doesn't recreate it).
    assert re.fullmatch(rf"https://{re.escape(urls['render_name'])}(-[a-z0-9]+)?\.onrender\.com", urls["wt_api"])


def test_set_urls_updates_all_files_consistently(tmp_path):
    (tmp_path / "frontend" / "public").mkdir(parents=True)
    (tmp_path / "docs").mkdir(parents=True)
    shutil.copy2(ROOT / "render.yaml", tmp_path / "render.yaml")
    shutil.copy2(ROOT / "frontend" / "public" / "_headers", tmp_path / "frontend" / "public" / "_headers")
    shutil.copy2(ROOT / "docs" / "DEPLOY_WALKTHROUGH.md", tmp_path / "docs" / "DEPLOY_WALKTHROUGH.md")

    new_api = "https://my-custom-rag.onrender.com/"
    new_pages = "https://my-custom-rag-ui.pages.dev/"
    set_urls.apply_urls(tmp_path, new_api, new_pages)

    urls = _extract_urls(tmp_path)
    assert urls == {
        "render_name": "my-custom-rag",
        "render_allowed_origin": "https://my-custom-rag-ui.pages.dev",
        "csp_connect_src": "https://my-custom-rag.onrender.com",
        "wt_api": "https://my-custom-rag.onrender.com",
        "wt_pages": "https://my-custom-rag-ui.pages.dev",
    }

    # Re-running with the same URLs is idempotent.
    second = set_urls.apply_urls(tmp_path, new_api, new_pages)
    assert not any(second.values())
