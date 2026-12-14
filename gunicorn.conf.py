"""Konfigurasi Gunicorn produksi untuk ScholarSearch (tanpa logging PII)."""
from __future__ import annotations

import os

bind = f"{os.environ.get('HOST', '0.0.0.0')}:{os.environ.get('PORT', '8000')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
worker_class = "gthread"
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "30"))
graceful_timeout = 30
keepalive = 5

# Logging minimal: metode, protokol, status, durasi — tanpa query string atau isi form/cookie.
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info")
access_log_format = '"%(m)s %(H)s" %(s)s %(b)s %(D)sus'
