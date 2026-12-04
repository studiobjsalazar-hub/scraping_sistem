import fitz
from app.db.connection import sha256_hash
from app.parsers.pdf_hybrid import parse_pdf_hybrid
from app.parsers.validator import extract_structured_and_validate
from app.scrapers.proxies import detect_block


def test_hash_and_block_detection():
    assert sha256_hash("abc") == sha256_hash(b"abc")
    assert detect_block("Verify you are human - hCaptcha", 200)
    assert not detect_block("<html><body>Licitación de bombas</body></html>", 200)


def test_pdf_and_validation():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Suministro de válvulas y bombas. Cierre: 2026-12-20. Monto: USD 45000")
    pdf_bytes = doc.tobytes()
    doc.close()

    parsed = parse_pdf_hybrid(pdf_bytes)
    assert parsed["page_count"] == 1
    structured = extract_structured_and_validate(parsed["pages"][0]["text"], page_num=1)
    assert structured["is_valid"] is True
    assert structured["cierre"] == "2026-12-20"
    assert structured["monto_referencia"] == 45000.0
    assert "válvulas" in structured["items"]