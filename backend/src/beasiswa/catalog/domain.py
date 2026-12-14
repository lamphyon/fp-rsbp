"""Logika domain katalog, smart filter, pengurutan, & detail beasiswa (murni Python, bebas Flask/IO)."""
from __future__ import annotations

from typing import TYPE_CHECKING, Iterable

from beasiswa.eligibility import domain as eligibility_domain
from beasiswa.knowledge.models import APPLICATION_TRACKS, BENEFIT_TYPES

if TYPE_CHECKING:
    from beasiswa.knowledge.models import KnowledgeBase

BENEFIT_LABELS: dict[str, str] = {
    "biaya_pendidikan": "Biaya pendidikan",
    "ukt": "UKT",
    "uang_saku": "Uang saku",
    "biaya_hidup": "Biaya hidup",
    "pembinaan": "Pembinaan",
    "asrama": "Asrama",
    "magang": "Magang",
}

TRACK_LABELS: dict[str, str] = {
    "prestasi": "Prestasi",
    "ekonomi": "Ekonomi",
    "daerah": "Daerah",
    "umum": "Umum",
    "afirmasi": "Afirmasi",
}

ELIGIBILITY_FILTER_OPTIONS = (
    ("ELIGIBLE", "Memenuhi syarat"),
    ("NEEDS_PREPARATION", "Perlu persiapan"),
    ("UNDETERMINED", "Data belum lengkap"),
    ("NOT_ELIGIBLE", "Tidak memenuhi"),
)

REGISTRATION_STATUS_OPTIONS = (
    ("dibuka", "Sedang dibuka"),
    ("akan_dibuka", "Akan dibuka"),
    ("ditutup", "Ditutup"),
    ("belum_terverifikasi", "Belum terverifikasi"),
)

SORT_OPTIONS = (
    ("relevan", "Paling relevan"),
    ("deadline", "Deadline terdekat"),
    ("nama", "Nama A–Z"),
)

_VALID_BENEFITS = frozenset(BENEFIT_TYPES)
_VALID_TRACKS = frozenset(APPLICATION_TRACKS)
_VALID_ELIGIBILITY = frozenset(k for k, _ in ELIGIBILITY_FILTER_OPTIONS)
_VALID_REG_STATUS = frozenset(k for k, _ in REGISTRATION_STATUS_OPTIONS)
_VALID_SORTS = frozenset(k for k, _ in SORT_OPTIONS)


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


def normalize_catalog_filters(
    *,
    only_status: str | None = None,
    only_open: bool = False,
    reg_status: str | None = None,
    benefits: Iterable[str] = (),
    tracks: Iterable[str] = (),
    sort_by: str | None = None,
    query: str | None = None,
) -> dict:
    clean_elig = only_status if only_status in _VALID_ELIGIBILITY else None
    clean_reg = reg_status if reg_status in _VALID_REG_STATUS else None
    if only_open and not clean_reg:
        clean_reg = "dibuka"
    clean_benefits = [b for b in dict.fromkeys(benefits) if b in _VALID_BENEFITS]
    clean_tracks = [t for t in dict.fromkeys(tracks) if t in _VALID_TRACKS]
    clean_sort = sort_by if sort_by in _VALID_SORTS else "relevan"
    clean_q = (query or "").strip()
    return {
        "only": clean_elig,
        "reg_status": clean_reg,
        "only_open": clean_reg == "dibuka",
        "benefits": clean_benefits,
        "tracks": clean_tracks,
        "sort": clean_sort,
        "q": clean_q,
    }


def _matches_registration_status(ev: dict, reg_status: str) -> bool:
    verified = ev.get("verification", {}).get("status") == "terverifikasi"
    period_status = ev.get("period", {}).get("registration_status")
    if reg_status == "belum_terverifikasi":
        return not verified
    if reg_status == "dibuka":
        return verified and period_status == "Dibuka"
    if reg_status == "akan_dibuka":
        return verified and period_status == "Belum dibuka"
    if reg_status == "ditutup":
        return verified and period_status == "Ditutup"
    return True


def _matches_eligibility(ev: dict, only_status: str) -> bool:
    if only_status == "NEEDS_PREPARATION":
        return (
            ev["eligibility"]["status"] == eligibility_domain.ELIGIBLE
            and ev.get("readiness", {}).get("status") == "NEEDS_PREPARATION"
        )
    return ev["eligibility"]["status"] == only_status


def _deadline_sort_key(ev: dict) -> tuple[int, str, str]:
    verified = ev.get("verification", {}).get("status") == "terverifikasi"
    period = ev.get("period", {})
    status = period.get("registration_status")
    end_date = str(period.get("registration_end") or "9999-12-31")
    start_date = str(period.get("registration_start") or "9999-12-31")
    name = ev.get("scheme_name", "").lower()
    if verified and status == "Dibuka":
        return (0, end_date, name)
    if verified and status == "Belum dibuka":
        return (1, start_date, name)
    if verified and status == "Ditutup":
        return (2, end_date, name)
    # Jadwal belum terverifikasi tidak pernah dianggap deadline resmi.
    return (3, "9999-12-31", name)


def filter_catalog_evals(
    evals: list[dict],
    only_status: str | None = None,
    only_open: bool = False,
    *,
    kb: KnowledgeBase | None = None,
    reg_status: str | None = None,
    benefits: Iterable[str] = (),
    tracks: Iterable[str] = (),
    sort_by: str = "relevan",
    query: str = "",
) -> list[dict]:
    flt = normalize_catalog_filters(
        only_status=only_status,
        only_open=only_open,
        reg_status=reg_status,
        benefits=benefits,
        tracks=tracks,
        sort_by=sort_by,
        query=query,
    )
    req_benefits = set(flt["benefits"])
    req_tracks = set(flt["tracks"])
    q_lower = flt["q"].lower()

    result: list[dict] = []
    for ev in evals:
        if flt["only"] and not _matches_eligibility(ev, flt["only"]):
            continue
        if flt["reg_status"] and not _matches_registration_status(ev, flt["reg_status"]):
            continue
        if req_benefits or req_tracks:
            scheme = kb.schemes.get(ev["scheme_id"]) if kb is not None else None
            ev_benefits = set(scheme.benefit_types if scheme else ev.get("benefit_types") or [])
            ev_tracks = set(scheme.application_tracks if scheme else ev.get("application_tracks") or [])
            if req_benefits and not req_benefits.issubset(ev_benefits):
                continue
            if req_tracks and not req_tracks.issubset(ev_tracks):
                continue
        if q_lower:
            hay = f"{ev.get('scheme_name', '')} {ev.get('program_name', '')} {ev.get('provider', '')}".lower()
            if q_lower not in hay:
                continue
        result.append(ev)

    if flt["sort"] == "deadline":
        result.sort(key=_deadline_sort_key)
    elif flt["sort"] == "nama":
        result.sort(key=lambda e: e.get("scheme_name", "").lower())
    return result
