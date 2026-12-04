import time
from urllib.parse import urlparse

BLOCK_SIGNALS = (
    "captcha",
    "g-recaptcha",
    "hcaptcha",
    "cf-browser-verification",
    "verify you are human",
    "access denied",
    "unusual traffic",
)


def detect_block(html_or_text: str, status_code: int | None) -> list[str]:
    lower = (html_or_text or "").lower()
    hits = [sig for sig in BLOCK_SIGNALS if sig in lower]
    if status_code in {403, 429, 503} and not hits:
        hits.append(f"http_{status_code}")
    return hits


class ProxyPoolManager:
    def __init__(self):
        self.metrics: dict[tuple[str, str], dict] = {}
        self.rr: dict[str, int] = {}

    @staticmethod
    def _split_pool(proxy_pool: str | None) -> list[str]:
        if not proxy_pool:
            return []
        return [p.strip() for p in proxy_pool.split(",") if p.strip()]

    def choose_proxy(self, url: str, proxy_pool: str | None) -> str | None:
        pool = self._split_pool(proxy_pool)
        if not pool:
            return None
        domain = urlparse(url).netloc
        now = time.monotonic()

        available = [
            p for p in pool
            if self.metrics.get((domain, p), {}).get("cooldown_until", 0.0) <= now
        ]
        candidates = available if available else pool
        idx = self.rr.get(domain, 0) % len(candidates)
        self.rr[domain] = idx + 1
        return candidates[idx]

    def report(self, url: str, proxy: str | None, elapsed_ms: float, blocked: bool, ok: bool) -> None:
        if not proxy:
            return
        domain = urlparse(url).netloc
        key = (domain, proxy)
        m = self.metrics.setdefault(
            key, {"ok": 0, "blocked": 0, "errors": 0, "avg_ms": elapsed_ms, "cooldown_until": 0.0}
        )
        m["avg_ms"] = round((m["avg_ms"] * 0.7) + (elapsed_ms * 0.3), 2)
        if blocked:
            m["blocked"] += 1
            m["cooldown_until"] = time.monotonic() + 180.0
        elif not ok:
            m["errors"] += 1
            m["cooldown_until"] = time.monotonic() + 60.0
        else:
            m["ok"] += 1


proxy_manager = ProxyPoolManager()