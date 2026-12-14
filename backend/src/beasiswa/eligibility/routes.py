"""Rute API evaluasi kelayakan dengan pembatasan kepemilikan sesi."""
from __future__ import annotations

from flask import Flask, abort, jsonify, request

from beasiswa.eligibility import service as eligibility_service
from beasiswa.profile import service as profile_service
from beasiswa.utils.date_utils import resolve_today


def register_routes(app: Flask) -> None:
    def _today():
        return resolve_today(app.config.get("TODAY"))

    def api_student_evals(sid: str):
        store = app.extensions["store"]
        kb = app.extensions["kb"]
        cur_sid, cur_student = profile_service.current_student(store)
        if not profile_service.can_access_student(sid, cur_sid):
            abort(403)
        st = profile_service.get_authorized_student(sid, cur_sid, cur_student, store)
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
