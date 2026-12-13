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
    name = str(form.get("_name", "")).strip()
    if name:
        updated["name"] = name
    return updated
