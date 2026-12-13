"""Utilitas format tanggal dan resolusi tanggal aktif."""
from __future__ import annotations

from datetime import date

MONTHS = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]


def fmt_month(ym: str) -> str:
    if ym == "9999-12":
        return "sekarang"
    y, m = ym.split("-")
    return f"{MONTHS[int(m) - 1]} {y}"


def fmt_date(iso: str | None) -> str:
    if not iso:
        return "—"
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def resolve_today(configured: str | date | None = None) -> date:
    if isinstance(configured, str):
        return date.fromisoformat(configured)
    return configured or date.today()
