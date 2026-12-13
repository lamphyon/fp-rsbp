"""Jalankan aplikasi: python run.py  (http://127.0.0.1:5000)"""
import os

from beasiswa.app import create_app

app = create_app()

if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG", "").strip().lower() in ("1", "true", "yes")
    host = os.environ.get("HOST") or "127.0.0.1"
    port = int(os.environ.get("PORT") or 5000)
    app.run(debug=debug, host=host, port=port)
