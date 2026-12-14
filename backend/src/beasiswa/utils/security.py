"""Utilitas keamanan aplikasi: proteksi CSRF, header keamanan, dan validasi konfigurasi produksi."""
from __future__ import annotations

import hmac
import secrets

from flask import Flask, abort, request, session

CSRF_SESSION_KEY = "_csrf_token"
CSRF_FORM_FIELD = "_csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"
CSRF_EXEMPT_ENDPOINTS = frozenset({"api_evaluate"})
PRIVATE_ENDPOINTS = frozenset({
    "catalog",
    "detail",
    "profile",
    "profile_reset",
    "profile_delete",
    "profile_attribute",
    "onboarding",
    "onboarding_skip",
    "documents",
    "commitment",
    "students",
    "api_students",
    "api_student_evals",
})


def generate_csrf_token() -> str:
    """Ambil atau buat token CSRF acak untuk sesi saat ini."""
    token = session.get(CSRF_SESSION_KEY)
    if not token or not isinstance(token, str):
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def validate_csrf_token(provided: str | None) -> bool:
    expected = session.get(CSRF_SESSION_KEY)
    if not expected or not provided or not isinstance(provided, str) or not provided.isascii():
        return False
    return hmac.compare_digest(expected, provided)


def register_security_hooks(app: Flask) -> None:
    """Daftarkan proteksi CSRF dan header keamanan HTTP pada aplikasi Flask."""

    @app.before_request
    def _enforce_csrf():
        if not app.config.get("CSRF_ENABLED", True):
            return
        if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
            return
        if request.endpoint in CSRF_EXEMPT_ENDPOINTS:
            return
        provided = (
            request.form.get(CSRF_FORM_FIELD)
            or request.headers.get(CSRF_HEADER_NAME)
        )
        if not validate_csrf_token(provided):
            abort(403)

    @app.after_request
    def _apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if app.config.get("IS_PRODUCTION") or request.is_secure:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        if request.endpoint in PRIVATE_ENDPOINTS:
            response.headers["Cache-Control"] = "no-store, private"
            response.headers["Pragma"] = "no-cache"
        return response
