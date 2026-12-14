"""Layanan manajemen profil mahasiswa, Guest Mode SQLite, perubahan evaluasi, dokumen, dan komitmen."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Mapping

from flask import current_app, session

from beasiswa.eligibility import domain as eligibility_domain
from beasiswa.eligibility import service as eligibility_service
from beasiswa.knowledge.models import KnowledgeBase
from beasiswa.knowledge.service import Neo4jGateway
from beasiswa.profile.domain import (
    DEMO_STUDENT_IDS,
    apply_profile_form,
    apply_quick_onboarding,
    apply_single_attribute,
    core_progress,
    facts_of,
)
from beasiswa.profile.repository import GuestProfileStore, StudentStore, is_guest_id


class ChangesStore:
    """Penyimpan diff evaluasi terakhir per token session yang terikat ke pemilik profil."""

    def remember(self, before: list[dict], after: list[dict], owner_sid: str) -> list[dict]:
        changes = eligibility_domain.diff_evaluations(before, after)
        token = uuid.uuid4().hex
        get_guest_store().save_changes(owner_sid, token, changes)
        session["changes_id"] = token
        return changes

    def pop(self, owner_sid: str) -> list[dict] | None:
        token = session.pop("changes_id", None)
        if not token:
            return None
        return get_guest_store().pop_changes(owner_sid, token)


def is_demo_mode() -> bool:
    return bool(current_app.config.get("DEMO_MODE", False))


def get_guest_store() -> GuestProfileStore:
    return current_app.extensions["guest_store"]


def _persist_student(
    sid: str,
    student: dict,
    store: StudentStore,
    guest_store: GuestProfileStore | None = None,
) -> None:
    if is_guest_id(sid):
        gs = guest_store or get_guest_store()
        gs.save(sid, student)
        session.pop("guest_draft", None)
    else:
        store.save(sid, student)


def ensure_guest_profile(guest_store: GuestProfileStore) -> tuple[str, dict]:
    """Simpan ID di sesi dan buat baris SQLite hanya saat profil disimpan."""
    guest_id = session.get("guest_id")
    if guest_id and is_guest_id(guest_id):
        if session.get("guest_draft"):
            return guest_store.draft(guest_id)
        existing = guest_store.get(guest_id)
        if existing is not None:
            session.permanent = True
            return guest_id, existing
    guest_id, student = guest_store.draft()
    session["guest_draft"] = True
    session["guest_id"] = guest_id
    session.permanent = True
    return guest_id, student


def current_student(
    store: StudentStore,
    guest_store: GuestProfileStore | None = None,
) -> tuple[str, dict]:
    """Ambil profil pemilik sesi saat ini (Guest Mode SQLite default, Demo terpisah)."""
    gs = guest_store or get_guest_store()
    demo_enabled = is_demo_mode()
    active_sid = session.get("student_id")

    if demo_enabled and active_sid and active_sid in DEMO_STUDENT_IDS:
        demo_student = store.get(active_sid)
        if demo_student is not None:
            return active_sid, demo_student

    guest_id, guest_student = ensure_guest_profile(gs)
    session["student_id"] = guest_id
    return guest_id, guest_student


def visible_students_for_session(
    sid: str,
    student: dict,
    store: StudentStore,
) -> dict[str, dict]:
    """Hanya tampilkan profil milik sesi ini (plus profil contoh bila DEMO_MODE aktif)."""
    visible = {sid: student}
    if is_demo_mode():
        for demo_id, demo_st in store.all().items():
            if demo_id in DEMO_STUDENT_IDS:
                visible[demo_id] = demo_st
    return visible


def can_access_student(target_sid: str, current_sid: str) -> bool:
    if target_sid == current_sid:
        return True
    if is_demo_mode() and target_sid in DEMO_STUDENT_IDS:
        return True
    return False


def get_authorized_student(
    target_sid: str,
    current_sid: str,
    current_data: dict,
    store: StudentStore,
) -> dict | None:
    if not can_access_student(target_sid, current_sid):
        return None
    if target_sid == current_sid:
        return current_data
    return store.get(target_sid)


def needs_onboarding(sid: str, student: dict) -> bool:
    if sid in DEMO_STUDENT_IDS:
        return False
    if student.get("onboarding_done"):
        return False
    if student.get("profile"):
        return False
    return True


def profile_view_data(student: dict, kb: KnowledgeBase) -> dict:
    _, derivations = eligibility_domain.derive(
        eligibility_domain.normalize_profile(facts_of(student), kb),
        kb,
    )
    prof = student.get("profile", {})
    filled, total = core_progress(prof, kb)
    return {
        "profile": prof,
        "documents": student.get("documents", {}),
        "derivations": derivations,
        "core_filled": filled,
        "core_total": total,
    }


def save_profile_submission(
    sid: str,
    student: dict,
    form: Mapping,
    kb: KnowledgeBase,
    store: StudentStore,
    gateway: Neo4jGateway,
    changes_store: ChangesStore,
    today: date,
) -> bool:
    if sid in DEMO_STUDENT_IDS:
        return False
    before = eligibility_service.evaluate_student(student, kb, today)
    updated = apply_profile_form(student, form, kb)
    _persist_student(sid, updated, store)
    if not is_guest_id(sid):
        gateway.sync_student_safe(sid, updated)
    changes_store.remember(before, eligibility_service.evaluate_student(updated, kb, today), owner_sid=sid)
    return True


def save_quick_onboarding(
    sid: str,
    student: dict,
    form: Mapping,
    kb: KnowledgeBase,
    store: StudentStore,
    changes_store: ChangesStore,
    today: date,
) -> bool:
    if sid in DEMO_STUDENT_IDS:
        return False
    before = eligibility_service.evaluate_student(student, kb, today)
    updated = apply_quick_onboarding(student, form, kb)
    _persist_student(sid, updated, store)
    changes_store.remember(before, eligibility_service.evaluate_student(updated, kb, today), owner_sid=sid)
    return True


def skip_onboarding(sid: str, student: dict, store: StudentStore) -> bool:
    if sid in DEMO_STUDENT_IDS:
        return False
    updated = dict(student)
    updated["onboarding_done"] = True
    _persist_student(sid, updated, store)
    return True


def save_single_attribute(
    sid: str,
    student: dict,
    field_id: str,
    raw_value: str,
    kb: KnowledgeBase,
    store: StudentStore,
    changes_store: ChangesStore,
    today: date,
) -> bool:
    if sid in DEMO_STUDENT_IDS:
        return False
    before = eligibility_service.evaluate_student(student, kb, today)
    updated = apply_single_attribute(student, field_id, raw_value, kb)
    if updated is None:
        return False
    _persist_student(sid, updated, store)
    changes_store.remember(before, eligibility_service.evaluate_student(updated, kb, today), owner_sid=sid)
    return True


def reset_personal_profile(
    sid: str,
    student: dict,
    kb: KnowledgeBase,
    store: StudentStore,
    gateway: Neo4jGateway,
    changes_store: ChangesStore,
    today: date,
) -> bool:
    if sid in DEMO_STUDENT_IDS:
        return False
    before = eligibility_service.evaluate_student(student, kb, today)
    updated = dict(student)
    updated["profile"] = {}
    updated["documents"] = {}
    updated["commitments"] = {}
    _persist_student(sid, updated, store)
    if not is_guest_id(sid):
        gateway.sync_student_safe(sid, updated)
    changes_store.remember(before, eligibility_service.evaluate_student(updated, kb, today), owner_sid=sid)
    return True


def delete_personal_profile(
    sid: str,
    store: StudentStore,
    changes_store: ChangesStore,
    guest_store: GuestProfileStore | None = None,
) -> bool:
    if sid in DEMO_STUDENT_IDS:
        return False
    gs = guest_store or get_guest_store()
    if is_guest_id(sid):
        gs.delete(sid)
    else:
        store.delete(sid)
    changes_store.pop(owner_sid=sid)
    session.pop("guest_id", None)
    session.pop("guest_draft", None)
    session.pop("student_id", None)
    return True


def toggle_document(
    sid: str,
    student: dict,
    doc_id: str,
    has_doc: bool,
    kb: KnowledgeBase,
    store: StudentStore,
    gateway: Neo4jGateway,
    changes_store: ChangesStore,
    today: date,
) -> bool:
    if sid in DEMO_STUDENT_IDS or doc_id not in kb.documents:
        return False
    before = eligibility_service.evaluate_student(student, kb, today)
    updated = dict(student)
    docs = dict(updated.get("documents") or {})
    if has_doc:
        docs[doc_id] = True
    else:
        docs.pop(doc_id, None)
    updated["documents"] = docs
    updated["onboarding_done"] = True
    _persist_student(sid, updated, store)
    if not is_guest_id(sid):
        gateway.sync_student_safe(sid, updated)
    changes_store.remember(before, eligibility_service.evaluate_student(updated, kb, today), owner_sid=sid)
    return True


def save_commitment(
    sid: str,
    student: dict,
    field: str,
    raw_val: str,
    kb: KnowledgeBase,
    store: StudentStore,
    gateway: Neo4jGateway,
    changes_store: ChangesStore,
    today: date,
) -> bool:
    if sid in DEMO_STUDENT_IDS:
        return False
    attr = kb.attributes.get(field)
    if not attr or attr.get("tier") != "program":
        return False
    before = eligibility_service.evaluate_student(student, kb, today)
    updated = dict(student)
    prof = dict(updated.get("profile") or {})
    prof.pop(field, None)
    updated["profile"] = prof
    commitments = dict(updated.get("commitments") or {})
    if raw_val == "":
        commitments.pop(field, None)
    else:
        parsed = eligibility_domain._to_bool(raw_val)
        if parsed is None:
            return False
        commitments[field] = parsed
    updated["commitments"] = commitments
    updated["onboarding_done"] = True
    _persist_student(sid, updated, store)
    if not is_guest_id(sid):
        gateway.sync_student_safe(sid, updated)
    changes_store.remember(before, eligibility_service.evaluate_student(updated, kb, today), owner_sid=sid)
    return True
