"""Rute API evaluasi kelayakan."""
from __future__ import annotations

from flask import Flask, abort, jsonify, request

from beasiswa.eligibility import service as eligibility_service
from beasiswa.utils.date_utils import resolve_today


def register_routes(app: Flask) -> None:
    def _today():
        return resolve_today(app.config.get("TODAY"))

    def api_student_evals(sid: str):
        store = app.extensions["store"]
        kb = app.extensions["kb"]
        st = store.get(sid)
        if not st:
            abort(404)
        return jsonify(eligibility_service.evaluate_student(st, kb, _today()))

    def api_evaluate():
        kb = app.extensions["kb"]
        payload = request.get_json(force=True) or {}
        scheme_id = payload.get("scheme_id")
        if scheme_id and scheme_id not in kb.schemes:
            abort(404)
        return jsonify(eligibility_service.evaluate_payload(payload, kb, _today()))

    app.add_url_rule(
        "/api/students/<sid>/evaluations",
        endpoint="api_student_evals",
        view_func=api_student_evals,
        methods=["GET"],
    )
    app.add_url_rule(
        "/api/evaluate",
        endpoint="api_evaluate",
        view_func=api_evaluate,
        methods=["POST"],
    )
