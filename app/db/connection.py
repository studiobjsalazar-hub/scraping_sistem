import hashlib
import psycopg
from app.config import DATABASE_URL


def get_conn() -> psycopg.Connection:
    return psycopg.connect(DATABASE_URL)


def sha256_hash(data: str | bytes) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()