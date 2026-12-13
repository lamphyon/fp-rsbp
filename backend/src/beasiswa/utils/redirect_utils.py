"""Utilitas validasi redirect lokal (anti open-redirect)."""
from __future__ import annotations

from urllib.parse import urlsplit


def safe_local_redirect(
    target: str | None,
    fallback: str,
    *,
    allow_same_host: bool = False,
    host: str | None = None,
) -> str:
    """Pastikan tujuan redirect hanya jalur internal aplikasi."""
    if not target:
        return fallback
    raw = target.strip()
    if any(ch in raw for ch in ("\r", "\n", "\\")):
        return fallback
    parsed = urlsplit(raw)
    if parsed.scheme or parsed.netloc:
        if (
            allow_same_host
            and host
            and parsed.scheme in ("http", "https")
            and parsed.netloc == host
        ):
            path = parsed.path or "/"
            if path.startswith("/") and not path.startswith("//"):
                return f"{path}?{parsed.query}" if parsed.query else path
        return fallback
    path = parsed.path
    if not path.startswith("/") or path.startswith("//"):
        return fallback
    return f"{path}?{parsed.query}" if parsed.query else path
