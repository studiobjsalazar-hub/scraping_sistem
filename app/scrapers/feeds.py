import time
import feedparser
import httpx
from app.scrapers.proxies import proxy_manager


def _normalize_json_records(data: list[dict]) -> list[dict]:
    items = []
    for row in data:
        if not isinstance(row, dict):
            continue
        url_obj = row.get("urlproceso")
        link = url_obj.get("url", "") if isinstance(url_obj, dict) else str(row.get("url") or "")
        ext_id = str(row.get("id_del_proceso") or row.get("referencia_del_proceso") or link or "").strip()
        title = str(row.get("nombre_del_procedimiento") or row.get("title") or ext_id).strip()
        summary = str(row.get("descripci_n_del_procedimiento") or row.get("entidad") or "").strip()
        updated = str(row.get("fecha_de_publicacion_del_proceso") or row.get("updated") or "").strip()
        if ext_id or link:
            items.append({
                "external_id_or_url": ext_id or link,
                "url": link,
                "title": title,
                "updated": updated,
                "summary": summary,
                "meta": {
                    "entidad": row.get("entidad"),
                    "departamento": row.get("departamento_entidad"),
                    "ciudad": row.get("ciudad_entidad"),
                    "precio_base": row.get("precio_base"),
                    "modalidad": row.get("modalidad_de_contratacion"),
                },
            })
    return items


def poll_xml_atom(feed_url: str, proxy_pool: str | None = None) -> list[dict]:
    proxy = proxy_manager.choose_proxy(feed_url, proxy_pool)
    t0 = time.monotonic()
    try:
        with httpx.Client(proxy=proxy, timeout=25.0, follow_redirects=True) as client:
            resp = client.get(feed_url)
            resp.raise_for_status()
        proxy_manager.report(feed_url, proxy, (time.monotonic() - t0) * 1000, blocked=False, ok=True)

        content_type = resp.headers.get("content-type", "").lower()
        if "application/json" in content_type or feed_url.lower().endswith(".json") or ".json?" in feed_url.lower():
            payload = resp.json()
            if isinstance(payload, list):
                return _normalize_json_records(payload)

        parsed = feedparser.parse(resp.text)
    except Exception:
        proxy_manager.report(feed_url, proxy, (time.monotonic() - t0) * 1000, blocked=False, ok=False)
        parsed = feedparser.parse(feed_url)

    items = []
    for entry in parsed.entries:
        ext_id = (entry.get("id") or entry.get("guid") or entry.get("link") or entry.get("title", "")).strip()
        link = (entry.get("link") or "").strip()
        updated = (entry.get("published") or entry.get("updated") or "").strip()
        title = (entry.get("title") or "").strip()
        summary = (entry.get("summary") or "").strip()
        items.append({
            "external_id_or_url": ext_id or link,
            "url": link,
            "title": title,
            "updated": updated,
            "summary": summary,
        })
    return items