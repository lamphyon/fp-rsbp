"""Facade kompatibilitas mundur untuk beasiswa.kb."""
from __future__ import annotations

from beasiswa.config import KNOWLEDGE_DIR
from beasiswa.knowledge.models import (
    ATTRIBUTE_GROUPS,
    ATTRIBUTE_NATURES,
    ATTRIBUTE_TIERS,
    CATALOG_COLLECTIONS,
    COMPUTE_OPS,
    CRITERION_GATES,
    CRITERION_TYPES,
    OPERATORS,
    KnowledgeBase,
    Scheme,
    _load,
)
from beasiswa.knowledge.service import get_kb

__all__ = [
    "KNOWLEDGE_DIR",
    "CRITERION_TYPES",
    "CRITERION_GATES",
    "ATTRIBUTE_TIERS",
    "ATTRIBUTE_NATURES",
    "ATTRIBUTE_GROUPS",
    "CATALOG_COLLECTIONS",
    "COMPUTE_OPS",
    "OPERATORS",
    "_load",
    "Scheme",
    "KnowledgeBase",
    "get_kb",
]
