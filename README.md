# scraping_sistem

# Radar de Licitaciones y Contratación Pública (`scraping_sistem`)

Sistema modular de detección, extracción, validación y orquestación de licitaciones, convocatorias y pliegos en PDF usando **Python**, **FastAPI**, **PostgreSQL** (instalación local sin Docker) y **n8n**.

---

## Arquitectura y estructura del proyecto

```text
scraping_sistem/
├── .env                    # Variables de entorno locales (no se sube a Git)
├── .env.example            # Plantilla de variables de entorno
├── .gitignore              # Exclusiones de Git (.venv, .env, storage, cachés)
├── requirements.txt        # Dependencias Python del proyecto
├── README.md               # Documentación general del sistema
│
├── sql/                    # Esquema relacional y datos iniciales
│   ├── 01_schema.sql       # Tablas sources, tenders, documents e índices de cola
│   └── 02_seed_sources.sql # Fuentes iniciales configuradas
│
├── app/                    # Aplicación FastAPI y lógica de extracción/validación
│   ├── __init__.py
│   ├── main.py             # Rutas HTTP de FastAPI (/, /health, /pipeline/*)
│   ├── config.py           # Carga de .env y parámetros centrales
│   ├── schemas.py          # Modelos Pydantic de entrada/salida
│   ├── db/
│   │   ├── __init__.py
│   │   ├── connection.py   # Conexión a PostgreSQL y utilidades SHA-256
│   │   ├── queue.py        # Idempotencia, FOR UPDATE SKIP LOCKED, reintentos y estados
│   │   └── sources.py      # Consulta de fuentes activas y registro de polling
│   ├── scrapers/
│   │   ├── __init__.py
│   │   ├── feeds.py        # Poller incremental para feeds XML/Atom (y soporte JSON)
│   │   ├── web_tiered.py   # Scraping escalonado HTTP (httpx) -> Playwright
│   │   └── proxies.py      # Gestor de proxies por dominio, métricas y enfriamiento
│   ├── parsers/
│   │   ├── __init__.py
│   │   ├── pdf_hybrid.py   # Extractor híbrido de PDFs (PyMuPDF + pdfplumber + OCR)
│   │   └── validator.py    # Limpieza HTML/texto, extracción de campos y validación
│   └── services/
│       ├── __init__.py
│       └── pipeline_service.py # Orquestación de poll-feeds y process-batch
│
├── n8n/                    # Workflows de automatización
│   └── radar_workflow.json
│
├── storage/                # Archivos PDF descargados en ejecución
│   └── pdfs/
│
└── tests/                  # Pruebas unitarias y fixtures
    ├── fixtures/
    └── test_pipeline.py

Componentes implementados
Capa A — Persistencia, colas e idempotencia (PostgreSQL)

    Base de datos: radar_licitaciones en PostgreSQL local, con las tablas sources, tenders y documents e índices de cola (idx_tenders_queue, idx_documents_queue).

    Idempotencia con SHA-256: evita reprocesar convocatorias o documentos cuyo hash de contenido no haya cambiado, y restablece el estado a pending cuando el contenido cambia.

    Reclamo concurrente sin colisiones: claim_tenders_batch usa FOR UPDATE OF t SKIP LOCKED y marca las tareas reclamadas como processing.

    Estados y backoff exponencial: soporta pending, processing, processed, blocked_captcha, requires_review y failed, con reintentos programados (retry_count y next_retry_at).

Capa B — Extracción, parseo, validación y API (Python + FastAPI)

    Poller incremental de feeds (app/scrapers/feeds.py): consulta fuentes activas (rss_atom) según su interval_minutes y normaliza entradas para detectar altas o actualizaciones.

    Scraping escalonado (app/scrapers/web_tiered.py): intenta primero descarga ligera con httpx y recurre a Playwright (Chromium headless) cuando la respuesta requiere renderizado JS o se fuerza playwright_scraper.

    Gestión de proxies y bloqueos (app/scrapers/proxies.py): rota proxies por dominio, registra latencia/éxitos/bloqueos (403, 429, 503, CAPTCHAs/retos anti-bot) y aplica tiempos de enfriamiento (cooldown_until) sin detener el lote.

    Extractor híbrido de PDFs (app/parsers/pdf_hybrid.py): extrae tablas con pdfplumber, lee texto nativo con PyMuPDF (fitz) y ejecuta OCR con pytesseract + Pillow en páginas escaneadas o con poco texto nativo, registrando el número de página de evidencia.

    Validación y enriquecimiento (app/parsers/validator.py): limpia HTML/scripts/estilos, extrae título, fechas, montos, monedas, correos, teléfonos y resumen_texto, calcula score_fit frente al catálogo industrial/logístico y señales de contratación, y valida coherencia de fechas y montos.

    Endpoints FastAPI (app/main.py):

        GET / — Estado del servicio y enlaces de referencia.

        GET /health — Verificación de salud ({"status": "ok"}).

        POST /pipeline/poll-feeds — Consulta fuentes y registra convocatorias nuevas o modificadas.

        POST /pipeline/process-batch — Reclama un lote ({"batch_size": 5}), ejecuta scraping/PDF/validación y clasifica resultados en alerts y opportunities.

Instalación y ejecución local

    Crear y activar el entorno virtual e instalar dependencias:
    PowerShell

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    playwright install chromium

    Configurar variables de entorno:
    Copia .env.example a .env y ajusta DATABASE_URL con tus credenciales de PostgreSQL.

    Crear/verificar tablas y cargar fuentes en PostgreSQL:
    Ejecuta sql/01_schema.sql y sql/02_seed_sources.sql en la base radar_licitaciones desde pgAdmin o psql.

    Ejecutar pruebas y levantar FastAPI:
    PowerShell

    python -m pytest -v
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

    Documentación interactiva disponible en http://127.0.0.1:8000/docs.

Automatización con n8n

El archivo n8n/radar_workflow.json define un flujo orquestador que:

    Se dispara periódicamente con Schedule Trigger.

    Llama a POST /pipeline/poll-feeds y luego a POST /pipeline/process-batch ({"batch_size": 5}).

    Evalúa alerts (blocked_captcha o requires_review) y opportunities (processed con relevance_score >= RELEVANCE_THRESHOLD) para enrutar notificaciones, registros o revisiones, e incluye un Error Trigger para capturar fallos de ejecución.

Verificaciones y control de versiones realizadas

    Se configuró el intérprete de Python del entorno .venv para resolver importaciones como dotenv y se validaron las pruebas con pytest (2 passed).

    Se verificó la conexión de FastAPI a PostgreSQL (radar_licitaciones y tablas sources, tenders, documents) y las respuestas en /docs y /.

    Se probaron extracciones sobre sitios web reales y se refinó app/parsers/validator.py para mostrar más detalle (titulo, resumen_texto, fechas, montos, contactos, métricas y evidencia_pagina).

    Se preparó el repositorio Git/GitHub (studiobjsalazar-hub/scraping_sistem) manteniendo ignorados .env, .venv/, storage/ y cachés mediante .gitignore.
```
