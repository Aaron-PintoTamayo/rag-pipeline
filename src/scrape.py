"""Fetch a URL and extract readable text.

Tries static HTML first (fast); falls back to a Playwright headless browser when
the static extraction yields too little text (JS-rendered pages).
"""
import httpx
import trafilatura

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; rag-pipeline/1.0)"}
_MIN_CHARS = 200  # below this, assume the page needs a browser to render


def _fetch_static(url: str) -> str:
    resp = httpx.get(url, timeout=20, follow_redirects=True, headers=_HEADERS)
    resp.raise_for_status()
    return resp.text


def _fetch_rendered(url: str) -> str:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(url, wait_until="networkidle", timeout=30000)
        html = page.content()
        browser.close()
    return html


def _meta(html: str, url: str) -> tuple[str, str | None]:
    """Return (title, published_date). published_date is an ISO string or None."""
    meta = trafilatura.extract_metadata(html)
    title = (meta.title if meta and meta.title else url) or url
    published = meta.date if meta else None
    return title, published


def scrape(url: str) -> tuple[str, str, str | None]:
    """Return (text, title, published_date). Raises on total failure."""
    html = _fetch_static(url)
    text = trafilatura.extract(html) or ""
    if len(text) < _MIN_CHARS:
        html = _fetch_rendered(url)
        text = trafilatura.extract(html) or ""
    title, published = _meta(html, url)
    return text, title, published
