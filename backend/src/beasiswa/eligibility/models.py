"""Konstanta status, gerbang, dan label untuk mesin inferensi kelayakan."""
from __future__ import annotations

from beasiswa.utils.date_utils import MONTHS

PASS, FAIL, UNKNOWN, NA = "PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE"
ELIGIBLE, NOT_ELIGIBLE, UNDETERMINED = "ELIGIBLE", "NOT_ELIGIBLE", "UNDETERMINED"
AVAILABLE, MISSING = "AVAILABLE", "MISSING"
COMPLETE, INCOMPLETE = "COMPLETE", "INCOMPLETE"
READY, NEEDS_PREPARATION, NOT_READY = "READY", "NEEDS_PREPARATION", "NOT_READY"
DOCS_INCOMPLETE = NEEDS_PREPARATION  # alias kompatibilitas mundur

STATUS_LABEL = {
    PASS: "Terpenuhi",
    FAIL: "Tidak terpenuhi",
    UNKNOWN: "Belum diketahui",
    NA: "Tidak berlaku",
    ELIGIBLE: "Memenuhi kriteria",
    NOT_ELIGIBLE: "Tidak memenuhi kriteria",
    UNDETERMINED: "Belum dapat dipastikan",
    AVAILABLE: "Sudah ada",
    MISSING: "Perlu disiapkan",
    COMPLETE: "Lengkap",
    INCOMPLETE: "Belum lengkap",
    READY: "Siap mendaftar",
    NEEDS_PREPARATION: "Layak, perlu persiapan",
    NOT_READY: "Belum dapat mendaftar",
}

GATE_LABEL = {
    "fixed": "Profil tetap",
    "preparable": "Persiapan / zona abu-abu",
    "commitment": "Komitmen program",
}

OP_SYMBOL = {"gte": "≥", "lte": "≤", "eq": "=", "in": "∈", "in_known_list": "∈"}

__all__ = [
    "PASS", "FAIL", "UNKNOWN", "NA",
    "ELIGIBLE", "NOT_ELIGIBLE", "UNDETERMINED",
    "AVAILABLE", "MISSING",
    "COMPLETE", "INCOMPLETE",
    "READY", "NEEDS_PREPARATION", "NOT_READY", "DOCS_INCOMPLETE",
    "STATUS_LABEL", "GATE_LABEL", "MONTHS", "OP_SYMBOL",
]
