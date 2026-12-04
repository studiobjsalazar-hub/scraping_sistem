from datetime import datetime
import re
from bs4 import BeautifulSoup

CATALOG_KEYWORDS = {
    "válvula", "válvulas", "valvula", "valvulas",
    "tubería", "tuberías", "tuberia", "tuberias",
    "bomba", "bombas", "rodamiento", "rodamientos",
    "epp", "epps", "seguridad industrial",
    "transporte", "logística", "logistica", "carga", "almacenamiento",
    "repuesto", "repuestos", "suministro", "suministros",
}

GENERAL_TENDER_KEYWORDS = {
    "licitación", "licitacion", "licitaciones",
    "convocatoria", "convocatorias",
    "adquisición", "adquisicion", "adquisiciones",
    "contratación", "contratacion", "compras",
    "pliego", "pliegos", "términos de referencia", "terminos de referencia",
    "cotización", "cotizacion", "oferta", "ofertas",
    "subasta", "concurso", "proveedor", "proveedores",
}


def _clean_text_and_title(raw_content: str, title_hint: str = "") -> tuple[str, str | None]:
    """Limpia etiquetas HTML/scripts/estilos y extrae el título si viene en HTML."""
    extracted_title = title_hint.strip() or None
    text = raw_content or ""

    looks_like_html = bool(re.search(r"<(html|body|head|div|p|h[1-6]|title|script|style)\b", text, re.IGNORECASE))
    if looks_like_html:
        soup = BeautifulSoup(text, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()

        if not extracted_title and soup.title and soup.title.string:
            extracted_title = re.sub(r"\s+", " ", soup.title.string).strip() or None

        text = soup.get_text(separator=" ", strip=True)

    cleaned = re.sub(r"\s+", " ", text).strip()
    return cleaned, extracted_title


def _extract_amount(text: str) -> tuple[float | None, str | None]:
    """Extrae el primer monto monetario reconocible y su moneda/símbolo."""
    match = re.search(
        r"\b(COP|USD|EUR|VES|BS\.?|MXN|PEN|ARS)\s*([0-9]{1,3}(?:[.,][0-9]{3})*(?:[.,][0-9]{1,2})?|[0-9]+)\b|\$\s*([0-9]{1,3}(?:[.,][0-9]{3})*(?:[.,][0-9]{1,2})?|[0-9]+)",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None, None

    currency = (match.group(1) or "$").upper().strip()
    raw_num = (match.group(2) or match.group(3) or "").strip()

    # Normaliza separadores de miles y decimales de forma segura
    if "." in raw_num and "," in raw_num:
        if raw_num.rfind(",") > raw_num.rfind("."):
            normalized = raw_num.replace(".", "").replace(",", ".")
        else:
            normalized = raw_num.replace(",", "")
    elif raw_num.count(".") > 1:
        normalized = raw_num.replace(".", "")
    elif raw_num.count(",") > 1:
        normalized = raw_num.replace(",", "")
    elif "," in raw_num:
        parts = raw_num.split(",")
        normalized = raw_num.replace(",", "") if len(parts[-1]) == 3 else raw_num.replace(",", ".")
    else:
        normalized = raw_num

    try:
        value = float(normalized)
        return value, currency
    except ValueError:
        return None, currency


def extract_structured_and_validate(
    text: str,
    title_hint: str = "",
    page_num: int = 1,
    source_url: str | None = None,
    source_type: str | None = None,
) -> dict:
    """Estructura campos de webs o PDFs, calcula ajuste al catálogo y valida reglas deterministas."""
    clean_text, titulo_detectado = _clean_text_and_title(text, title_hint=title_hint)
    combined = f"{titulo_detectado or ''}\n{clean_text}".strip()
    lower = combined.lower()

    matched_catalog = sorted({
        kw for kw in CATALOG_KEYWORDS
        if re.search(rf"\b{re.escape(kw)}\b", lower)
    })
    matched_general = sorted({
        kw for kw in GENERAL_TENDER_KEYWORDS
        if re.search(rf"\b{re.escape(kw)}\b", lower)
    })

    # Puntaje base por catálogo + pequeño aporte si hay señales generales de contratación
    score_fit = min(
        100.0,
        round((len(matched_catalog) * 20.0) + (min(len(matched_general), 3) * 5.0), 2),
    )

    fechas_encontradas = []
    for m in re.findall(r"\b(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b", combined):
        for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                iso_dt = datetime.strptime(m, fmt).date().isoformat()
                if iso_dt not in fechas_encontradas:
                    fechas_encontradas.append(iso_dt)
                break
            except ValueError:
                continue

    cierre = fechas_encontradas[0] if fechas_encontradas else None

    errors = []
    raw_date_match = re.search(r"\b(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b", combined)
    if raw_date_match and not cierre:
        errors.append("fecha_cierre_invalida")

    monto_referencia, moneda = _extract_amount(combined)
    if monto_referencia is not None and monto_referencia <= 0:
        errors.append("monto_no_positivo")
        monto_referencia = None

    correos = sorted(set(re.findall(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", clean_text)))[:10]
    telefonos = sorted(set(re.findall(r"(?:\+?\d[\d\s\-().]{6,16}\d)", clean_text)))[:10]
    palabras_totales = len(clean_text.split()) if clean_text else 0

    return {
        "titulo": titulo_detectado,
        "entidad": None,
        "cierre": cierre,
        "fechas_detectadas": fechas_encontradas[:10],
        "monto_referencia": monto_referencia,
        "moneda": moneda,
        "items": matched_catalog,
        "senales_licitacion": matched_general,
        "requisitos_tecnicos": [],
        "contactos": {
            "correos": correos,
            "telefonos": telefonos,
        },
        "metricas_texto": {
            "caracteres_limpios": len(clean_text),
            "palabras_aprox": palabras_totales,
            "fuente_url": source_url,
            "tipo_fuente": source_type,
        },
        "resumen_texto": clean_text[:500],
        "score_fit": score_fit,
        "evidencia_pagina": page_num,
        "validation_errors": errors,
        "is_valid": len(errors) == 0,
    }