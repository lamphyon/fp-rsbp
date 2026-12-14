"""WSGI entrypoint produksi untuk Gunicorn: `gunicorn -c gunicorn.conf.py wsgi:app`."""
from __future__ import annotations

import sys
from pathlib import Path

_BACKEND_SRC = str(Path(__file__).resolve().parent / "backend" / "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)

from beasiswa.app import create_app  # noqa: E402

app = create_app()
