"""Layanan penyusun data halaman katalog dan detail beasiswa."""
from __future__ import annotations

from datetime import date

from beasiswa.catalog.domain import (
    effective_commitments,
    filter_catalog_evals,
    local_alternatives_for,
    official_url_for,
)
from beasiswa.catalog.presenter import registration_card
from beasiswa.eligibility import domain as eligibility_domain
from beasiswa.eligibility import service as eligibility_service
from beasiswa.knowledge.models import KnowledgeBase
from beasiswa.knowledge.service import Neo4jGateway
from beasiswa.profile.domain import facts_of
from beasiswa.profile.service import ChangesStore


def catalog_view_data(
    sid: str,
    student: dict,
    only: str | None,
    only_open: bool,
    kb: KnowledgeBase,
    gateway: Neo4jGateway,
    changes_store: ChangesStore,
    today: date,
) -> dict:
    evals = eligibility_service.cached_evals(sid, student, kb, today)
    shown = filter_catalog_evals(evals, only, only_open)
    changes = changes_store.pop()
    graph = gateway.query_for_student(sid, student, lambda gq: gq.catalog(sid))
    _, derivations = eligibility_domain.derive(
        eligibility_domain.normalize_profile(facts_of(student), kb),
        kb,
    )
    return {
        "evals": shown,
        "cards": {ev["scheme_id"]: registration_card(ev, kb) for ev in shown},
        "all_evals": evals,
        "only": only,
        "only_open": only_open,
        "changes": changes,
        "graph": graph,
        "derivations": derivations,
    }


def detail_view_data(
    sid: str,
    student: dict,
    scheme_id: str,
    kb: KnowledgeBase,
    gateway: Neo4jGateway,
    changes_store: ChangesStore,
    today: date,
) -> dict:
    ev = eligibility_service.evaluate_student_scheme(scheme_id, student, kb, today)
    changes = [c for c in (changes_store.pop() or []) if c["scheme_id"] == scheme_id]
    eligible = ev["eligibility"]["status"] == eligibility_domain.ELIGIBLE
    graph = gateway.query_for_student(sid, student, lambda gq: gq.detail(sid, scheme_id, eligible))
    official_url = official_url_for(ev, kb)
    local_alternatives = (
        local_alternatives_for(ev, eligibility_service.cached_evals(sid, student, kb, today))
        if graph is None
        else []
    )
    return {
        "ev": ev,
        "changes": changes,
        "graph": graph,
        "commitments": effective_commitments(student, kb),
        "official_url": official_url,
        "local_alternatives": local_alternatives,
    }
