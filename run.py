"""Jalankan aplikasi: python run.py  (http://127.0.0.1:5000)"""
import sys
from pathlib import Path

_BACKEND_SRC = str(Path(__file__).resolve().parent / "backend" / "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)

from beasiswa.app import create_app  # noqa: E402
from beasiswa.config import server_settings  # noqa: E402

app = create_app()

if __name__ == "__main__":
    srv = server_settings()
    app.run(debug=srv["debug"], host=srv["host"], port=srv["port"])
