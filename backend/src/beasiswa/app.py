"""Facade kompatibilitas mundur untuk beasiswa.app."""
from __future__ import annotations

from beasiswa.catalog.domain import (
    local_alternatives_for as _local_alternatives_for,
    official_url_for as _official_url_for,
)
from beasiswa.config import ROOT
from beasiswa.main import create_app as _create_app
from beasiswa.profile.domain import CONDITIONAL_CORE_FIELDS, DEMO_STUDENT_IDS
from beasiswa.utils.redirect_utils import safe_local_redirect as _safe_local_redirect


def create_app(config: dict | None = None):
    return _create_app(config, root=ROOT)


__all__ = [
    "create_app",
    "ROOT",
    "DEMO_STUDENT_IDS",
    "CONDITIONAL_CORE_FIELDS",
    "_safe_local_redirect",
    "_official_url_for",
    "_local_alternatives_for",
]
