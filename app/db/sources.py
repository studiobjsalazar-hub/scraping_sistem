import psycopg
from psycopg.rows import dict_row


def list_due_feed_sources(conn: psycopg.Connection) -> list[dict]:
    sql = """
    SELECT id, name, type, url, proxy_pool, interval_minutes
    FROM sources
    WHERE active = TRUE
      AND type = 'rss_atom'
      AND (
          last_polled_at IS NULL
          OR last_polled_at <= NOW() - (interval_minutes * INTERVAL '1 minute')
      )
    ORDER BY id ASC;
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql)
        return cur.fetchall()


def mark_source_polled(conn: psycopg.Connection, source_id: int) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE sources SET last_polled_at = NOW() WHERE id = %s;", (source_id,))