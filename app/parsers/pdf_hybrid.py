from io import BytesIO
import fitz  # PyMuPDF
import pdfplumber
from PIL import Image
import pytesseract
from app.config import OCR_LANG


def parse_pdf_hybrid(pdf_bytes: bytes, ocr_lang: str = OCR_LANG) -> dict:
    tables_by_page: dict[int, list[list[str]]] = {}
    with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
        for idx, page in enumerate(pdf.pages):
            rows_all = []
            for tbl in page.extract_tables() or []:
                cleaned = [
                    [(c or "").strip() for c in r]
                    for r in tbl
                    if any((c or "").strip() for c in r)
                ]
                if cleaned:
                    rows_all.extend(cleaned)
            if rows_all:
                tables_by_page[idx + 1] = rows_all

    pages_out = []
    ocr_pages = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for idx, page in enumerate(doc):
            p_num = idx + 1
            native_text = page.get_text("text").strip()
            used_ocr = False
            if len(native_text) < 30:
                used_ocr = True
                ocr_pages.append(p_num)
                pix = page.get_pixmap(dpi=220)
                img = Image.open(BytesIO(pix.tobytes("png")))
                text = pytesseract.image_to_string(img, lang=ocr_lang).strip()
            else:
                text = native_text

            pages_out.append({
                "page": p_num,
                "used_ocr": used_ocr,
                "text": text,
                "table_rows": tables_by_page.get(p_num, []),
            })

    return {
        "page_count": len(pages_out),
        "ocr_pages": ocr_pages,
        "pages": pages_out,
    }