"""Rute basis pengetahuan, API KB, dan health check."""
from __future__ import annotations

from flask import Flask, jsonify, render_template

from beasiswa.eligibility import domain as eligibility_domain
from beasiswa.knowledge.repository import build_graph, graph_stats
from beasiswa.utils.date_utils import resolve_today


def register_routes(app: Flask) -> None:
    def _today():
        return resolve_today(app.config.get("TODAY"))

    def knowledge():
        kb = app.extensions["kb"]
        store = app.extensions["store"]
        graph = graph_stats(build_graph(kb, store.all(), _today()))
        return render_template(
            "knowledge.html",
            stats=kb.stats(),
            graph=graph,
            neo4j_on=bool(app.config["NEO4J"]),
            rule_text=eligibility_domain.rule_text,
            validation=kb.validate(),
        )

    def api_kb():
        kb = app.extensions["kb"]
        store = app.extensions["store"]
        return jsonify({
            "stats": kb.stats(),
            "validation_errors": kb.validate(),
            "graph": graph_stats(build_graph(kb, store.all(), _today())),
        })

    def health():
        kb = app.extensions["kb"]
        errs = kb.validate()
        ok = len(errs) == 0
        return jsonify({
            "status": "ok" if ok else "degraded",
            "programs": len(kb.programs),
            "schemes": len(kb.schemes),
            "kb_valid": ok,
        }), (200 if ok else 503)

    app.add_url_rule("/pengetahuan", endpoint="knowledge", view_func=knowledge, methods=["GET"])
    app.add_url_rule("/api/kb", endpoint="api_kb", view_func=api_kb, methods=["GET"])
    app.add_url_rule("/health", endpoint="health", view_func=health, methods=["GET"])
