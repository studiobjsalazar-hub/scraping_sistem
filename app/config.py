import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres@127.0.0.1:5432/radar_licitaciones",
)
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
OCR_LANG = os.getenv("OCR_LANG", "spa+eng")
RELEVANCE_THRESHOLD = float(os.getenv("RELEVANCE_THRESHOLD", "40.0"))
STORAGE_DIR = os.getenv("STORAGE_DIR", "storage/pdfs")