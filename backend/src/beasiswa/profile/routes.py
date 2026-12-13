"""Rute halaman profil, aksi profil, dokumen, pemilihan mahasiswa, dan API students."""
from __future__ import annotations

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for

from beasiswa.profile import service as profile_service
from beasiswa.utils.date_utils import resolve_today
from beasiswa.utils.redirect_utils import safe_local_redirect


def register_routes(app: Flask) -> None:
    def _today():
        return resolve_today(app.config.get("TODAY"))

    def profile():
        kb = app.extensions["kb"]
        store = app.extensions["store"]
        gateway = app.extensions["neo4j_gateway"]
        changes_store = app.extensions["changes_store"]
        sid, student = profile_service.current_student(store)
        if request.method == "POST":
            profile_service.save_profile_submission(
                sid, student, request.form, kb, store, gateway, changes_store, _today(),
            )
            flash("Profil disimpan. Hasil pemeriksaan dihitung ulang.")
            return redirect(url_for("catalog"))
        ctx = profile_service.profile_view_data(student, kb)
        return render_template("profile.html", **ctx)

    def profile_reset():
        kb = app.extensions["kb"]
        store = app.extensions["store"]
        gateway = app.extensions["neo4j_gateway"]
        changes_store = app.extensions["changes_store"]
        sid, student = profile_service.current_student(store)
        ok = profile_service.reset_personal_profile(
            sid, student, kb, store, gateway, changes_store, _today(),
        )
        if not ok:
            abort(400)
        flash("Isian profil berhasil dikosongkan.")
        return redirect(url_for("profile"))

    def profile_delete():
        store = app.extensions["store"]
        changes_store = app.extensions["changes_store"]
        sid, _ = profile_service.current_student(store)
        if not profile_service.delete_personal_profile(sid, store, changes_store):
            abort(400)
        flash("Profil dihapus.")
        return redirect(url_for("catalog"))

    def documents():
        kb = app.extensions["kb"]
        store = app.extensions["store"]
        gateway = app.extensions["neo4j_gateway"]
        changes_store = app.extensions["changes_store"]
        sid, student = profile_service.current_student(store)
        doc_id = request.form.get("document_id", "")
        ok = profile_service.toggle_document(
            sid, student, doc_id, request.form.get("punya") == "1",
            kb, store, gateway, changes_store, _today(),
        )
        if not ok:
            abort(400)
        dest = safe_local_redirect(
            request.referrer, url_for("profile"), allow_same_host=True, host=request.host,
        )
        return redirect(dest.split("#")[0] + "#dokumen")

    def students():
        store = app.extensions["store"]
        gateway = app.extensions["neo4j_gateway"]
        changes_store = app.extensions["changes_store"]
        sid = request.form.get("student_id", "")
        if sid == "__new__":
            sid = store.new_id("Mahasiswa Baru")
            student = {"name": "Mahasiswa Baru", "profile": {}, "documents": {}, "commitments": {}}
            store.save(sid, student)
            gateway.sync_student_safe(sid, student)
            session["student_id"] = sid
            changes_store.pop()
            return redirect(url_for("profile"))
        if sid == "__mine__":
            mine_sid = profile_service.ensure_personal_profile(store)
            session["student_id"] = mine_sid
            changes_store.pop()
            return redirect(safe_local_redirect(request.form.get("next"), url_for("profile")))
        if sid in store.all():
            session["student_id"] = sid
            changes_store.pop()
        return redirect(safe_local_redirect(request.form.get("next"), url_for("catalog")))

    def api_students():
        return jsonify(app.extensions["store"].all())

    app.add_url_rule("/profil", endpoint="profile", view_func=profile, methods=["GET", "POST"])
    app.add_url_rule("/profil/reset", endpoint="profile_reset", view_func=profile_reset, methods=["POST"])
    app.add_url_rule("/profil/hapus", endpoint="profile_delete", view_func=profile_delete, methods=["POST"])
    app.add_url_rule("/dokumen", endpoint="documents", view_func=documents, methods=["POST"])
    app.add_url_rule("/mahasiswa", endpoint="students", view_func=students, methods=["POST"])
    app.add_url_rule("/api/students", endpoint="api_students", view_func=api_students, methods=["GET"])
