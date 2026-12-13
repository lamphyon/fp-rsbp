"""Facade kompatibilitas mundur untuk beasiswa.graph_queries."""
from __future__ import annotations

from beasiswa.knowledge.repository import (
    Q_ADA,
    Q_ALTERNATIF,
    Q_DATA_BERPENGARUH,
    Q_HAMPIR_COCOK,
    Q_JUGA_DIMINTA,
    GraphQueries,
)

__all__ = [
    "Q_ADA",
    "Q_HAMPIR_COCOK",
    "Q_DATA_BERPENGARUH",
    "Q_ALTERNATIF",
    "Q_JUGA_DIMINTA",
    "GraphQueries",
]
