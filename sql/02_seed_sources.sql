INSERT INTO sources (name, type, url, proxy_pool, interval_minutes, active)
VALUES
    ('Feed Boletin Oficial', 'rss_atom', 'http://127.0.0.1:8765/feed.xml', NULL, 15, TRUE),
    ('Portal HTTP Suministros', 'http_scraper', 'http://127.0.0.1:8765/suministros.html', NULL, 30, TRUE),
    ('Portal JS Pliegos', 'playwright_scraper', 'http://127.0.0.1:8765/spa.html', NULL, 30, TRUE),
    ('Portal Protegido', 'playwright_scraper', 'http://127.0.0.1:8765/captcha.html', 'http://127.0.0.1:8888', 60, TRUE)
ON CONFLICT (name) DO NOTHING;