CREATE TABLE IF NOT EXISTS sources (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    type TEXT NOT NULL CHECK (type IN ('rss_atom', 'http_scraper', 'playwright_scraper')),
    url TEXT NOT NULL,
    proxy_pool TEXT,
    interval_minutes INT NOT NULL DEFAULT 30 CHECK (interval_minutes >= 1),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    last_polled_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS tenders (
    id BIGSERIAL PRIMARY KEY,
    source_id BIGINT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    external_id_or_url TEXT NOT NULL,
    content_hash TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN (
            'pending',
            'processing',
            'processed',
            'blocked_captcha',
            'requires_review',
            'failed'
        )
    ),
    retry_count INT NOT NULL DEFAULT 0,
    next_retry_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_error TEXT,
    raw_json JSONB,
    extracted_json JSONB,
    relevance_score NUMERIC(5,2),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_tenders_source_external UNIQUE (source_id, external_id_or_url)
);

CREATE TABLE IF NOT EXISTS documents (
    id BIGSERIAL PRIMARY KEY,
    tender_id BIGINT NOT NULL REFERENCES tenders(id) ON DELETE CASCADE,
    source_id BIGINT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    external_id_or_url TEXT NOT NULL,
    content_hash TEXT,
    storage_path TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN (
            'pending',
            'processing',
            'processed',
            'blocked_captcha',
            'requires_review',
            'failed'
        )
    ),
    retry_count INT NOT NULL DEFAULT 0,
    next_retry_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_error TEXT,
    raw_json JSONB,
    extracted_json JSONB,
    relevance_score NUMERIC(5,2),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_documents_tender_external UNIQUE (tender_id, external_id_or_url)
);

CREATE INDEX IF NOT EXISTS idx_tenders_queue ON tenders (status, next_retry_at, id);
CREATE INDEX IF NOT EXISTS idx_documents_queue ON documents (status, next_retry_at, id);