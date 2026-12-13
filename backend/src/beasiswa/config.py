"""Konfigurasi terpusat dan resolusi direktori root repositori."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "knowledge").is_dir() and (
            (parent / "backend" / "pyproject.toml").is_file()
            or (parent / "frontend").is_dir()
        ):
            return parent
    return here.parents[3]


ROOT = _find_repo_root()
KNOWLEDGE_DIR = ROOT / "knowledge"
DATA_DIR = ROOT / "data"
SEED_FILE = DATA_DIR / "seed_students.json"
STUDENTS_FILE = DATA_DIR / "students.json"
FRONTEND_DIR = ROOT / "frontend"


def load_env(path: Path | None = None) -> None:
    """Baca KEY=VALUE dari .env ke os.environ (tanpa menimpa variabel yang sudah ada)."""
    env_path = Path(path) if path is not None else ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def secret_key() -> str:
    return os.environ.get("SECRET_KEY") or "dev-rsbp-beasiswa"


def neo4j_settings() -> dict[str, Any] | None:
    uri = os.environ.get("NEO4J_URI")
    if not uri:
        return None
    return {
        "uri": uri,
        "user": os.environ.get("NEO4J_USERNAME") or os.environ.get("NEO4J_USER") or "neo4j",
        "password": os.environ.get("NEO4J_PASSWORD", ""),
        "database": os.environ.get("NEO4J_DATABASE") or None,
    }


def server_settings() -> dict[str, Any]:
    return {
        "debug": os.environ.get("FLASK_DEBUG", "").strip().lower() in ("1", "true", "yes"),
        "host": os.environ.get("HOST") or "127.0.0.1",
        "port": int(os.environ.get("PORT") or 5000),
    }
