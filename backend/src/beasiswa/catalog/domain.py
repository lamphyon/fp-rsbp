"""Logika domain katalog & detail beasiswa (murni Python, bebas Flask/IO)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from beasiswa.eligibility import domain as eligibility_domain

if TYPE_CHECKING:
    from beasiswa.knowledge.models import KnowledgeBase


def official_url_for(ev: dict, kb: KnowledgeBase) -> str | None:
    """Pilih URL portal resmi deterministik dari daftar sumber skema."""
    preferred = ("pengumuman resmi", "panduan resmi")
    fallback_url = None
    for sid in ev.get("source_ids", []):
        src = kb.sources.get(sid) or {}
        url = (src.get("url") or "").strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        if (src.get("kind") or "").strip().lower() in preferred:
            return url
        if fallback_url is None:
            fallback_url = url
    return fallback_url


def local_alternatives_for(ev: dict, evals: list[dict], limit: int = 3) -> list[dict]:
    """Hitung hingga 3 skema alternatif lokal ketika skema aktif TIDAK_COCOK dan Neo4j nonaktif."""
    if ev["eligibility"]["status"] != eligibility_domain.NOT_ELIGIBLE:
        return []
    failed_items = ev.get("failed", [])
    candidates = [
        e for e in evals
        if e["scheme_id"] != ev["scheme_id"]
        and e["eligibility"]["status"] in (
            eligibility_domain.ELIGIBLE,
            eligibility_domain.UNDETERMINED,
        )
    ]
    with_diff = []
    fallback_only = []
    for cand in candidates:
        cand_fields = {
            c.get("field") for c in cand.get("criteria", [])
            if c.get("mandatory", True)
            and c.get("status") != eligibility_domain.NA
            and c.get("field")
        }
        tanpa = []
        for fc in failed_items:
            ffield = fc.get("field")
            if ffield and ffield not in cand_fields:
                tanpa.append(fc["label"])
        item = {
            "id": cand["scheme_id"],
            "nama": cand["scheme_name"],
            "status": cand["eligibility"]["status"],
            "tanpa": tanpa[:2],
        }
        if tanpa:
            with_diff.append(item)
        elif cand["eligibility"]["status"] == eligibility_domain.ELIGIBLE:
            fallback_only.append(item)
    return (with_diff + fallback_only)[:limit]


def effective_commitments(student: dict, kb: KnowledgeBase) -> dict[str, bool]:
    raw_profile = student.get("profile", {})
    raw_commitments = student.get("commitments", {})
    result: dict[str, bool] = {}
    for fid, attr in kb.attributes.items():
        if attr.get("tier") != "program":
            continue
        raw_val = raw_commitments.get(fid) if fid in raw_commitments else raw_profile.get(fid)
        val = raw_val if isinstance(raw_val, bool) else eligibility_domain._to_bool(raw_val)
        if val is not None:
            result[fid] = val
    return result


def filter_catalog_evals(
    evals: list[dict],
    only_status: str | None = None,
    only_open: bool = False,
) -> list[dict]:
    return [
        e for e in evals
        if (not only_status or e["eligibility"]["status"] == only_status)
        and (not only_open or e["period"]["registration_status"] == "Dibuka")
    ]
