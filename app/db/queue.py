from datetime import datetime, timedelta, timezone
import json
import psycopg
from psycopg.rows import dict_row
from app.db.connection import sha256_hash


def upsert_tender_idempotent(
    conn: psycopg.Connection,
    source_id: int,
    external_id_or_url: str,
    content_for_hash: str | bytes,
    raw_payload: dict,
) -> dict:
    digest = sha256_hash(content_for_hash)
    sql = """
    INSERT INTO tenders (
        source_id, external_id_or_url, content_hash, status, raw_json
    )
    VALUES (%s, %s, %s, 'pending', %s::jsonb)
    ON CONFLICT (source_id, external_id_or_url) DO UPDATE
    SET
        content_hash = EXCLUDED.content_hash,
        raw_json = EXCLUDED.raw_json,
        status = 'pending',
        retry_count = 0,
        next_retry_at = NOW(),
        last_error = NULL,
        updated_at = NOW()
    WHERE tenders.content_hash IS DISTINCT FROM EXCLUDED.content_hash
    RETURNING id, (xmax = 0) AS is_new;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, (source_id, external_id_or_url, digest, json.dumps(raw_payload)))
        row = cur.fetchone()
        if not row:
            return {"action": "unchanged", "tender_id": None}
        return {"action": "inserted" if row["is_new"] else "updated", "tender_id": row["id"]}


def upsert_document_idempotent(
    conn: psycopg.Connection,
    tender_id: int,
    source_id: int,
    external_id_or_url: str,
    pdf_bytes: bytes,
    storage_path: str | None = None,
    raw_payload: dict | None = None,
) -> dict:
    digest = sha256_hash(pdf_bytes)
    sql = """
    INSERT INTO documents (
        tender_id, source_id, external_id_or_url, content_hash, storage_path, status, raw_json
    )
    VALUES (%s, %s, %s, %s, %s, 'pending', %s::jsonb)
    ON CONFLICT (tender_id, external_id_or_url) DO UPDATE
    SET
        content_hash = EXCLUDED.content_hash,
        storage_path = COALESCE(EXCLUDED.storage_path, documents.storage_path),
        raw_json = COALESCE(EXCLUDED.raw_json, documents.raw_json),
        status = 'pending',
        retry_count = 0,
        next_retry_at = NOW(),
        last_error = NULL,
        updated_at = NOW()
    WHERE documents.content_hash IS DISTINCT FROM EXCLUDED.content_hash
    RETURNING id, (xmax = 0) AS is_new;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            sql,
            (tender_id, source_id, external_id_or_url, digest, storage_path, json.dumps(raw_payload or {})),
        )
        row = cur.fetchone()
        if not row:
            return {"action": "unchanged", "document_id": None}
        return {"action": "inserted" if row["is_new"] else "updated", "document_id": row["id"]}


def claim_tenders_batch(conn: psycopg.Connection, batch_size: int = 5) -> list[dict]:
    sql = """
    WITH batch AS (
        SELECT
            t.id,
            s.type AS source_type,
            s.url AS source_url,
            s.proxy_pool
        FROM tenders t
        JOIN sources s ON s.id = t.source_id
        WHERE s.active = TRUE
          AND t.status = 'pending'
          AND t.next_retry_at <= NOW()
        ORDER BY t.id ASC
        LIMIT %s
        FOR UPDATE OF t SKIP LOCKED
    )
    UPDATE tenders t
    SET status = 'processing',
        updated_at = NOW()
    FROM batch
    WHERE t.id = batch.id
    RETURNING
        t.id,
        t.source_id,
        t.external_id_or_url,
        t.retry_count,
        t.raw_json,
        batch.source_type,
        batch.source_url,
        batch.proxy_pool;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, (batch_size,))
        return cur.fetchall()


def finalize_tender(
    conn: psycopg.Connection,
    tender_id: int,
    outcome: str,
    retry_count: int,
    max_retries: int = 4,
    extracted_json: dict | None = None,
    relevance_score: float | None = None,
    error_msg: str | None = None,
) -> str:
    if outcome == "transient_error":
        next_retry = retry_count + 1
        if next_retry <= max_retries:
            delay_sec = 30 * (2 ** (next_retry - 1))
            retry_at = datetime.now(timezone.utc) + timedelta(seconds=delay_sec)
            final_status = "pending"
        else:
            next_retry = retry_count
            retry_at = datetime.now(timezone.utc)
            final_status = "failed"
    else:
        next_retry = retry_count
        retry_at = datetime.now(timezone.utc)
        final_status = outcome

    sql = """
    UPDATE tenders
    SET status = %s,
        retry_count = %s,
        next_retry_at = %s,
        last_error = %s,
        extracted_json = COALESCE(%s::jsonb, extracted_json),
        relevance_score = COALESCE(%s, relevance_score),
        updated_at = NOW()
    WHERE id = %s;
    """
    with conn.cursor() as cur:
        cur.execute(
            sql,
            (
                final_status,
                next_retry,
                retry_at,
                error_msg,
                json.dumps(extracted_json) if extracted_json is not None else None,
                relevance_score,
                tender_id,
            ),
        )
    return final_status


def update_document_status(
    conn: psycopg.Connection,
    document_id: int,
    status: str,
    extracted_json: dict | None = None,
    relevance_score: float | None = None,
    error_msg: str | None = None,
) -> None:
    sql = """
    UPDATE documents
    SET status = %s,
        extracted_json = COALESCE(%s::jsonb, extracted_json),
        relevance_score = COALESCE(%s, relevance_score),
        last_error = %s,
        updated_at = NOW()
    WHERE id = %s;
    """
    with conn.cursor() as cur:
        cur.execute(
            sql,
            (
                status,
                json.dumps(extracted_json) if extracted_json is not None else None,
                relevance_score,
                error_msg,
                document_id,
            ),
        )