"""Layanan penyusun data halaman katalog dan detail beasiswa."""
from __future__ import annotations

from datetime import date
from typing import Iterable

from beasiswa.catalog.domain import (
    BENEFIT_LABELS,
    ELIGIBILITY_FILTER_OPTIONS,
    REGISTRATION_STATUS_OPTIONS,
    SORT_OPTIONS,
    TRACK_LABELS,
    effective_commitments,
    filter_catalog_evals,
    local_alternatives_for,
    normalize_catalog_filters,
    official_url_for,
)
from beasiswa.catalog.presenter import quick_fill_catalog_meta, registration_card
from beasiswa.eligibility import domain as eligibility_domain
from beasiswa.eligibility import service as eligibility_service
from beasiswa.knowledge.models import APPLICATION_TRACKS, BENEFIT_TYPES, KnowledgeBase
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
    *,
    reg_status: str | None = None,
    benefits: Iterable[str] = (),
    tracks: Iterable[str] = (),
    sort_by: str | None = None,
    query: str | None = None,
) -> dict:
    evals = eligibility_service.cached_evals(sid, student, kb, today)
    flt = normalize_catalog_filters(
        only_status=only,
        only_open=only_open,
        reg_status=reg_status,
        benefits=benefits,
        tracks=tracks,
        sort_by=sort_by,
        query=query,
    )
    shown = filter_catalog_evals(
        evals,
        flt["only"],
        flt["only_open"],
        kb=kb,
        reg_status=flt["reg_status"],
        benefits=flt["benefits"],
        tracks=flt["tracks"],
        sort_by=flt["sort"],
        query=flt["q"],
    )
    changes = changes_store.pop(owner_sid=sid)
    graph = gateway.query_for_student(sid, student, lambda gq: gq.catalog(sid))
    _, derivations = eligibility_domain.derive(
        eligibility_domain.normalize_profile(facts_of(student), kb),
        kb,
    )
    active_filter_count = (
        (1 if flt["only"] else 0)
        + (1 if flt["reg_status"] else 0)
        + len(flt["benefits"])
        + len(flt["tracks"])
        + (1 if flt["sort"] != "relevan" else 0)
        + (1 if flt["q"] else 0)
    )
    return {
        "evals": shown,
        "cards": {ev["scheme_id"]: registration_card(ev, kb) for ev in shown},
        "all_evals": evals,
        "only": flt["only"],
        "only_open": flt["only_open"],
        "reg_status": flt["reg_status"],
        "selected_benefits": flt["benefits"],
        "selected_tracks": flt["tracks"],
        "sort_by": flt["sort"],
        "search_query": flt["q"],
        "active_filter_count": active_filter_count,
        "benefit_options": [(k, BENEFIT_LABELS[k]) for k in BENEFIT_TYPES],
        "track_options": [(k, TRACK_LABELS[k]) for k in APPLICATION_TRACKS],
        "eligibility_options": ELIGIBILITY_FILTER_OPTIONS,
        "reg_status_options": REGISTRATION_STATUS_OPTIONS,
        "sort_options": SORT_OPTIONS,
        "quick_fill_meta": quick_fill_catalog_meta(kb),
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
    changes = [c for c in (changes_store.pop(owner_sid=sid) or []) if c["scheme_id"] == scheme_id]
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
