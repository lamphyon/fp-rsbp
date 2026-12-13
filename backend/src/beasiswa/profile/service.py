"""Layanan manajemen profil mahasiswa, perubahan evaluasi, dokumen, dan komitmen."""
from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from datetime import date
from typing import Mapping

from flask import session

from beasiswa.eligibility import domain as eligibility_domain
from beasiswa.eligibility import service as eligibility_service
from beasiswa.knowledge.models import KnowledgeBase
from beasiswa.knowledge.service import Neo4jGateway
from beasiswa.profile.domain import DEMO_STUDENT_IDS, apply_profile_form, core_progress, facts_of
from beasiswa.profile.repository import StudentStore


class ChangesStore:
    """Penyimpan diff evaluasi terakhir per token session (singleton di app.extensions)."""

    def __init__(self, max_entries: int = 64):
        self.max_entries = max_entries
        self._recent: OrderedDict[str, list[dict]] = OrderedDict()
        self._lock = threading.Lock()

    def remember(self, before: list[dict], after: list[dict]) -> list[dict]:
        changes = eligibility_domain.diff_evaluations(before, after)
        old_token = session.pop("changes_id", None)
        token = uuid.uuid4().hex
        with self._lock:
            if old_token:
                self._recent.pop(old_token, None)
            self._recent[token] = changes
            while len(self._recent) > self.max_entries:
                self._recent.popitem(last=False)
        session["changes_id"] = token
        return changes

    def pop(self) -> list[dict] | None:
        token = session.pop("changes_id", None)
        if not token:
            return None
        with self._lock:
            return self._recent.pop(token, None)


def ensure_personal_profile(store: StudentStore) -> str:
    students = store.all()
    sid = "profil-saya"
    if sid not in students:
        store.save(sid, {"name": "Profil Saya", "profile": {}, "documents": {}, "commitments": {}})
    return sid


def current_student(store: StudentStore) -> tuple[str, dict]:
    students = store.all()
    sid = session.get("student_id")
    if sid not in students:
        sid = ensure_personal_profile(store)
        students = store.all()
        session["student_id"] = sid
    return sid, students[sid]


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
) -> None:
    before = eligibility_service.evaluate_student(student, kb, today)
    updated = apply_profile_form(student, form, kb)
    store.save(sid, updated)
    gateway.sync_student_safe(sid, updated)
    changes_store.remember(before, eligibility_service.evaluate_student(updated, kb, today))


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
    student["profile"] = {}
    student["documents"] = {}
    student["commitments"] = {}
    store.save(sid, student)
    gateway.sync_student_safe(sid, student)
    changes_store.remember(before, eligibility_service.evaluate_student(student, kb, today))
    return True


def delete_personal_profile(
    sid: str,
    store: StudentStore,
    changes_store: ChangesStore,
) -> bool:
    if sid in DEMO_STUDENT_IDS:
        return False
    store.delete(sid)
    changes_store.pop()
    next_sid = ensure_personal_profile(store)
    session["student_id"] = next_sid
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
    if doc_id not in kb.documents:
        return False
    before = eligibility_service.evaluate_student(student, kb, today)
    docs = student.setdefault("documents", {})
    if has_doc:
        docs[doc_id] = True
    else:
        docs.pop(doc_id, None)
    store.save(sid, student)
    gateway.sync_student_safe(sid, student)
    changes_store.remember(before, eligibility_service.evaluate_student(student, kb, today))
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
    attr = kb.attributes.get(field)
    if not attr or attr.get("tier") != "program":
        return False
    before = eligibility_service.evaluate_student(student, kb, today)
    student.get("profile", {}).pop(field, None)
    commitments = student.setdefault("commitments", {})
    if raw_val == "":
        commitments.pop(field, None)
    else:
        parsed = eligibility_domain._to_bool(raw_val)
        if parsed is None:
            return False
        commitments[field] = parsed
    store.save(sid, student)
    gateway.sync_student_safe(sid, student)
    changes_store.remember(before, eligibility_service.evaluate_student(student, kb, today))
    return True
