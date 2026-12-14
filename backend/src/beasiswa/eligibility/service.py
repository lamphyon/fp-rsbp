"""Layanan evaluasi kelayakan per mahasiswa dan cache per-request yang terisolasi."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

from flask import g

from beasiswa.eligibility import domain
from beasiswa.knowledge.models import KnowledgeBase
from beasiswa.profile.domain import facts_of


def _facts_fingerprint(student: dict, today: date) -> str:
    payload = json.dumps(
        {"facts": facts_of(student), "today": today.isoformat()},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return hashlib.blake2b(payload.encode("utf-8"), digest_size=12).hexdigest()


def evaluate_student(student: dict, kb: KnowledgeBase, today: date) -> list[dict]:
    return domain.evaluate_all(facts_of(student), kb, today)


def evaluate_student_scheme(
    scheme_id: str,
    student: dict,
    kb: KnowledgeBase,
    today: date,
) -> dict:
    return domain.evaluate_scheme(kb.schemes[scheme_id], facts_of(student), kb, today)


def cached_evals(sid: str, student: dict, kb: KnowledgeBase, today: date) -> list[dict]:
    cache = getattr(g, "_eval_cache", None)
    if cache is None:
        cache = {}
        g._eval_cache = cache
    key = (sid, _facts_fingerprint(student, today))
    if key not in cache:
        cache[key] = evaluate_student(student, kb, today)
    return cache[key]


def evaluate_payload(payload: dict[str, Any], kb: KnowledgeBase, today: date) -> dict | list[dict]:
    facts = dict(payload.get("profile") or {})
    if "documents" in payload:
        facts["documents"] = payload["documents"]
    if "commitments" in payload:
        facts["commitments"] = payload["commitments"]
    scheme_id = payload.get("scheme_id")
    if scheme_id:
        return domain.evaluate_scheme(kb.schemes[scheme_id], facts, kb, today)
    return domain.evaluate_all(facts, kb, today)
