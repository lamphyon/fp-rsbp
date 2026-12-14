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
GUEST_DB_FILE = DATA_DIR / "guest_profiles.sqlite3"
FRONTEND_DIR = ROOT / "frontend"

DEFAULT_DEV_SECRET_KEY = "dev-rsbp-beasiswa"


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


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


def is_production() -> bool:
    env = (os.environ.get("APP_ENV") or os.environ.get("FLASK_ENV") or "").strip().lower()
    return env in ("prod", "production")


def secret_key() -> str:
    return os.environ.get("SECRET_KEY") or DEFAULT_DEV_SECRET_KEY


def demo_mode_enabled() -> bool:
    return _env_bool("ENABLE_DEMO_MODE", default=False)


def guest_retention_days() -> int:
    raw = os.environ.get("GUEST_RETENTION_DAYS", "").strip()
    if raw.isdigit() and int(raw) >= 1:
        return int(raw)
    return 30


def trust_proxy_enabled() -> bool:
    return _env_bool("TRUST_PROXY", default=is_production())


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
    prod = is_production()
    return {
        "debug": False if prod else _env_bool("FLASK_DEBUG", default=False),
        "host": os.environ.get("HOST") or "127.0.0.1",
        "port": int(os.environ.get("PORT") or 5000),
    }
