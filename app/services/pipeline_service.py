from pathlib import Path
import httpx
from app.config import RELEVANCE_THRESHOLD, STORAGE_DIR
from app.db.connection import get_conn
from app.db.queue import (
    claim_tenders_batch,
    finalize_tender,
    update_document_status,
    upsert_document_idempotent,
    upsert_tender_idempotent,
)
from app.db.sources import list_due_feed_sources, mark_source_polled
from app.parsers.pdf_hybrid import parse_pdf_hybrid
from app.parsers.validator import extract_structured_and_validate
from app.scrapers.feeds import poll_xml_atom
from app.scrapers.web_tiered import extract_pdf_links, scrape_tiered


def run_poll_feeds() -> dict:
    ingested = []
    with get_conn() as conn:
        sources = list_due_feed_sources(conn)
        for src in sources:
            entries = poll_xml_atom(src["url"], proxy_pool=src.get("proxy_pool"))
            for item in entries:
                hash_input = f"{item['title']}|{item['updated']}|{item['summary']}|{item['url']}"
                res = upsert_tender_idempotent(
                    conn=conn,
                    source_id=src["id"],
                    external_id_or_url=item["external_id_or_url"] or item["url"],
                    content_for_hash=hash_input,
                    raw_payload=item,
                )
                if res["action"] in {"inserted", "updated"}:
                    ingested.append({
                        "source_id": src["id"],
                        "source_name": src["name"],
                        "tender_id": res["tender_id"],
                        "action": res["action"],
                        "title": item["title"],
                        "url": item["url"],
                    })
            mark_source_polled(conn, src["id"])
        conn.commit()

    return {"polled_sources": len(sources), "changes": len(ingested), "items": ingested}


def _save_pdf_locally(tender_id: int, pdf_bytes: bytes) -> str:
    target_dir = Path(STORAGE_DIR)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"tender_{tender_id}.pdf"
    path.write_bytes(pdf_bytes)
    return str(path)


def run_process_batch(batch_size: int = 5) -> dict:
    results = []
    with get_conn() as conn:
        jobs = claim_tenders_batch(conn=conn, batch_size=batch_size)
        for job in jobs:
            raw = job.get("raw_json") or {}
            url = raw.get("url") or job["external_id_or_url"]
            title_hint = raw.get("title") or ""
            force_pw = job["source_type"] == "playwright_scraper"
            structured = None

            if url.lower().endswith(".pdf"):
                try:
                    pdf_bytes = httpx.get(url, timeout=30.0, follow_redirects=True).content
                    storage_path = _save_pdf_locally(job["id"], pdf_bytes)
                    doc_res = upsert_document_idempotent(
                        conn=conn,
                        tender_id=job["id"],
                        source_id=job["source_id"],
                        external_id_or_url=url,
                        pdf_bytes=pdf_bytes,
                        storage_path=storage_path,
                        raw_payload={"source_url": url},
                    )
                    pdf_parsed = parse_pdf_hybrid(pdf_bytes)
                    full_text = "\n".join(p["text"] for p in pdf_parsed["pages"])
                    ev_page = pdf_parsed["ocr_pages"][0] if pdf_parsed["ocr_pages"] else 1
                    structured = extract_structured_and_validate(full_text, title_hint=title_hint, page_num=ev_page, source_url=url, source_type=job.get("source_type"),)
                    structured["pdf_summary"] = {
                        "page_count": pdf_parsed["page_count"],
                        "ocr_pages": pdf_parsed["ocr_pages"],
                    }
                    outcome = "requires_review" if not structured["is_valid"] else "processed"
                    err = ", ".join(structured["validation_errors"]) if structured["validation_errors"] else None

                    if doc_res["document_id"]:
                        update_document_status(
                            conn=conn,
                            document_id=doc_res["document_id"],
                            status=outcome,
                            extracted_json=structured,
                            relevance_score=structured["score_fit"],
                            error_msg=err,
                        )

                    final_status = finalize_tender(
                        conn=conn,
                        tender_id=job["id"],
                        outcome=outcome,
                        retry_count=job["retry_count"],
                        extracted_json=structured,
                        relevance_score=structured["score_fit"],
                        error_msg=err,
                    )
                except Exception as exc:
                    final_status = finalize_tender(
                        conn=conn,
                        tender_id=job["id"],
                        outcome="transient_error",
                        retry_count=job["retry_count"],
                        error_msg=str(exc),
                    )
            else:
                scraped = scrape_tiered(url=url, proxy_pool=job.get("proxy_pool"), force_playwright=force_pw)
                if scraped.get("blocked"):
                    final_status = finalize_tender(
                        conn=conn,
                        tender_id=job["id"],
                        outcome="blocked_captcha",
                        retry_count=job["retry_count"],
                        error_msg=f"Bloqueo/CAPTCHA: {', '.join(scraped.get('signals', []))}",
                    )
                elif not scraped.get("ok"):
                    final_status = finalize_tender(
                        conn=conn,
                        tender_id=job["id"],
                        outcome="transient_error",
                        retry_count=job["retry_count"],
                        error_msg=scraped.get("error", "Error de red"),
                    )
                else:
                    html = scraped.get("html", "")
                    structured = extract_structured_and_validate( html, title_hint=title_hint, page_num=1, source_url=url, source_type=job.get("source_type"),)
                    structured["engine_used"] = scraped.get("engine")
                    structured["pdf_links_found"] = extract_pdf_links(html, url)

                    outcome = "requires_review" if not structured["is_valid"] else "processed"
                    err = ", ".join(structured["validation_errors"]) if structured["validation_errors"] else None
                    final_status = finalize_tender(
                        conn=conn,
                        tender_id=job["id"],
                        outcome=outcome,
                        retry_count=job["retry_count"],
                        extracted_json=structured,
                        relevance_score=structured["score_fit"],
                        error_msg=err,
                    )

            results.append({
                "tender_id": job["id"],
                "url": url,
                "status": final_status,
                "relevance_score": structured["score_fit"] if structured else None,
                "extracted_json": structured,
            })

        conn.commit()

    alerts = [r for r in results if r["status"] in {"blocked_captcha", "requires_review"}]
    opportunities = [
        r for r in results
        if r["status"] == "processed" and (r["relevance_score"] or 0.0) >= RELEVANCE_THRESHOLD
    ]

    return {
        "claimed": len(jobs),
        "results": results,
        "alerts": alerts,
        "opportunities": opportunities,
    }