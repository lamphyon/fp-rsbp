"""Logika domain profil mahasiswa (murni Python, bebas Flask/IO)."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping

from beasiswa.eligibility import domain as eligibility_domain

if TYPE_CHECKING:
    from beasiswa.knowledge.models import KnowledgeBase

DEMO_STUDENT_IDS = frozenset({
    "contoh-proposal",
    "profil-lengkap",
    "ipk-315",
    "semester-3-prestasi",
})

ONBOARDING_FIELDS = (
    "kampus",
    "prodi",
    "jenjang",
    "semester",
    "ipk",
    "status_aktif",
)

CONDITIONAL_CORE_FIELDS = frozenset({
    "jenis_beasiswa_lain",
    "beasiswa_lain_mulai",
    "beasiswa_lain_selesai",
})


def facts_of(student: dict) -> dict:
    return {
        **student.get("profile", {}),
        "documents": student.get("documents", {}),
        "commitments": student.get("commitments", {}),
    }


def core_progress(profile: dict, kb: KnowledgeBase) -> tuple[int, int]:
    core_fields = [
        fid for fid, attr in kb.attributes.items()
        if attr.get("tier") == "core"
        and not attr.get("derived")
        and fid not in CONDITIONAL_CORE_FIELDS
    ]
    filled = sum(1 for fid in core_fields if profile.get(fid) is not None and profile.get(fid) != "")
    return filled, len(core_fields)


def apply_profile_form(student: dict, form: Mapping[str, Any], kb: KnowledgeBase) -> dict:
    """Bangun pembaruan profil, dokumen, dan komitmen dari data form (tanpa efek samping IO)."""
    old_profile = student.get("profile", {})
    commitments = student.get("commitments")
    if not isinstance(commitments, dict):
        commitments = {}
    else:
        commitments = dict(commitments)

    new_profile: dict[str, Any] = {}
    for fid, attr in kb.attributes.items():
        tier = attr.get("tier")
        if tier == "program" and fid not in commitments:
            legacy_value = eligibility_domain._to_bool(old_profile.get(fid))
            if legacy_value is not None:
                commitments[fid] = legacy_value
        if attr.get("derived") or tier not in ("core", "additional"):
            continue
        v = str(form.get(fid, "")).strip()
        if v != "":
            new_profile[fid] = v

    facts = eligibility_domain.normalize_profile(new_profile, kb)
    cleaned_profile = {
        k: v for k, v in facts.items()
        if v is not None
        and not kb.attributes[k].get("derived")
        and kb.attributes[k].get("tier") in ("core", "additional")
    }
    documents = {d: True for d in kb.documents if form.get("doc_" + d)}

    updated = dict(student)
    updated["commitments"] = commitments
    updated["profile"] = cleaned_profile
    updated["documents"] = documents
    updated["onboarding_done"] = True
    name = str(form.get("_name", "")).strip()
    if name:
        updated["name"] = name
    return updated


def apply_quick_onboarding(student: dict, form: Mapping[str, Any], kb: KnowledgeBase) -> dict:
    """Terapkan 6 atribut awal Quick Onboarding tanpa menimpa atribut tambahan/dokumen yang ada."""
    merged_profile = dict(student.get("profile", {}))
    for fid in ONBOARDING_FIELDS:
        if fid not in kb.attributes:
            continue
        raw = str(form.get(fid, "")).strip()
        if raw == "":
            merged_profile.pop(fid, None)
        else:
            merged_profile[fid] = raw

    facts = eligibility_domain.normalize_profile(merged_profile, kb)
    cleaned_profile = {
        k: v for k, v in facts.items()
        if v is not None
        and not kb.attributes[k].get("derived")
        and kb.attributes[k].get("tier") in ("core", "additional")
    }
    updated = dict(student)
    updated["profile"] = cleaned_profile
    updated["documents"] = dict(student.get("documents") or {})
    updated["commitments"] = dict(student.get("commitments") or {})
    updated["onboarding_done"] = True
    return updated


def apply_single_attribute(
    student: dict,
    field_id: str,
    raw_value: Any,
    kb: KnowledgeBase,
) -> dict | None:
    """Perbarui satu atribut profil (core/additional) secara bertahap tanpa menghapus isian lain."""
    attr = kb.attributes.get(field_id)
    if not attr or attr.get("derived") or attr.get("tier") not in ("core", "additional"):
        return None

    merged_profile = dict(student.get("profile", {}))
    text = "" if raw_value is None else str(raw_value).strip()
    if text == "":
        merged_profile.pop(field_id, None)
    else:
        normalized = eligibility_domain.normalize_profile({field_id: text}, kb)
        if field_id not in normalized or normalized[field_id] is None:
            return None
        merged_profile[field_id] = normalized[field_id]

    updated = dict(student)
    updated["profile"] = merged_profile
    updated["documents"] = dict(student.get("documents") or {})
    updated["commitments"] = dict(student.get("commitments") or {})
    updated["onboarding_done"] = True
    return updated
