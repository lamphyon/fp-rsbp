"""Rute halaman katalog, detail beasiswa, dan pembaruan komitmen program."""
from __future__ import annotations

from flask import Flask, abort, redirect, render_template, request, url_for

from beasiswa.catalog import service as catalog_service
from beasiswa.profile import service as profile_service
from beasiswa.utils.date_utils import resolve_today


def register_routes(app: Flask) -> None:
    def _today():
        return resolve_today(app.config.get("TODAY"))

    def catalog():
        kb = app.extensions["kb"]
        store = app.extensions["store"]
        gateway = app.extensions["neo4j_gateway"]
        changes_store = app.extensions["changes_store"]
        sid, student = profile_service.current_student(store)

        if profile_service.needs_onboarding(sid, student) and not request.args:
            return redirect(url_for("onboarding"))

        only = request.args.get("filter")
        only_open = request.args.get("open") == "1"
        reg_status = request.args.get("status")
        benefits = request.args.getlist("benefit")
        tracks = request.args.getlist("track")
        sort_by = request.args.get("sort")
        query = request.args.get("q")

        ctx = catalog_service.catalog_view_data(
            sid,
            student,
            only,
            only_open,
            kb,
            gateway,
            changes_store,
            _today(),
            reg_status=reg_status,
            benefits=benefits,
            tracks=tracks,
            sort_by=sort_by,
            query=query,
        )
        return render_template("catalog.html", **ctx)

    def detail(scheme_id: str):
        kb = app.extensions["kb"]
        if scheme_id not in kb.schemes:
            abort(404)
        store = app.extensions["store"]
        gateway = app.extensions["neo4j_gateway"]
        changes_store = app.extensions["changes_store"]
        sid, student = profile_service.current_student(store)
        ctx = catalog_service.detail_view_data(
            sid, student, scheme_id, kb, gateway, changes_store, _today(),
        )
        return render_template("detail.html", **ctx)

    def commitment():
        kb = app.extensions["kb"]
        store = app.extensions["store"]
        gateway = app.extensions["neo4j_gateway"]
        changes_store = app.extensions["changes_store"]
        sid, student = profile_service.current_student(store)
        field = request.form.get("field", "").strip()
        raw_val = request.form.get("value", "").strip()
        ok = profile_service.save_commitment(
            sid, student, field, raw_val, kb, store, gateway, changes_store, _today(),
        )
        if not ok:
            abort(400)
        scheme_id = request.form.get("scheme_id", "").strip()
        if scheme_id in kb.schemes:
            return redirect(url_for("detail", scheme_id=scheme_id) + "#komitmen")
        return redirect(url_for("catalog"))

    app.add_url_rule("/", endpoint="catalog", view_func=catalog, methods=["GET"])
    app.add_url_rule("/beasiswa/<scheme_id>", endpoint="detail", view_func=detail, methods=["GET"])
    app.add_url_rule("/komitmen", endpoint="commitment", view_func=commitment, methods=["POST"])
