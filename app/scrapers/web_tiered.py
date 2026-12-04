import time
from urllib.parse import urljoin
from bs4 import BeautifulSoup
import httpx
from playwright.sync_api import sync_playwright
from app.scrapers.proxies import detect_block, proxy_manager


def scrape_tiered(url: str, proxy_pool: str | None = None, force_playwright: bool = False) -> dict:
    proxy = proxy_manager.choose_proxy(url, proxy_pool)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "es-CO,es;q=0.9,en;q=0.8",
    }

    if not force_playwright:
        t0 = time.monotonic()
        try:
            with httpx.Client(proxy=proxy, headers=headers, timeout=20.0, follow_redirects=True) as client:
                resp = client.get(url)
            elapsed = (time.monotonic() - t0) * 1000
            hits = detect_block(resp.text, resp.status_code)
            if hits:
                proxy_manager.report(url, proxy, elapsed, blocked=True, ok=False)
                return {"ok": False, "blocked": True, "signals": hits, "html": resp.text, "engine": "httpx"}

            proxy_manager.report(url, proxy, elapsed, blocked=False, ok=True)
            if len(resp.text.strip()) > 500 and "<noscript>" not in resp.text.lower():
                return {"ok": True, "blocked": False, "signals": [], "html": resp.text, "engine": "httpx"}
        except Exception as exc:
            elapsed = (time.monotonic() - t0) * 1000
            proxy_manager.report(url, proxy, elapsed, blocked=False, ok=False)
            return {"ok": False, "blocked": False, "signals": [], "error": str(exc), "engine": "httpx"}

    t0 = time.monotonic()
    launch_opts = {"headless": True}
    if proxy:
        launch_opts["proxy"] = {"server": proxy}

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**launch_opts)
            page = browser.new_page(user_agent=headers["User-Agent"])
            resp = page.goto(url, wait_until="domcontentloaded", timeout=30000)
            status = resp.status if resp else None
            html = page.content()
            browser.close()
    except Exception as exc:
        elapsed = (time.monotonic() - t0) * 1000
        proxy_manager.report(url, proxy, elapsed, blocked=False, ok=False)
        return {"ok": False, "blocked": False, "signals": [], "error": str(exc), "engine": "playwright"}

    elapsed = (time.monotonic() - t0) * 1000
    hits = detect_block(html, status)
    if hits:
        proxy_manager.report(url, proxy, elapsed, blocked=True, ok=False)
        return {"ok": False, "blocked": True, "signals": hits, "html": html, "engine": "playwright"}

    proxy_manager.report(url, proxy, elapsed, blocked=False, ok=True)
    return {"ok": True, "blocked": False, "signals": [], "html": html, "engine": "playwright"}


def extract_pdf_links(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html or "", "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        full = urljoin(base_url, a["href"].strip())
        if full.lower().endswith(".pdf") or ".pdf?" in full.lower():
            if full not in links:
                links.append(full)
    return links