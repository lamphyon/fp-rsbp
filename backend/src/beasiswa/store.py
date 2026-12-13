"""Facade kompatibilitas mundur untuk beasiswa.store."""
from __future__ import annotations

from beasiswa.config import ROOT, SEED_FILE
from beasiswa.profile.repository import StudentStore

__all__ = ["ROOT", "SEED_FILE", "StudentStore"]
