"""Rute halaman profil, onboarding cepat, pengisian bertahap, dokumen, dan API students terisolasi."""
from __future__ import annotations

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for

from beasiswa.profile import service as profile_service
from beasiswa.profile.domain import DEMO_STUDENT_IDS
from beasiswa.utils.date_utils import resolve_today
from beasiswa.utils.redirect_utils import safe_local_redirect


def register_routes(app: Flask) -> None:
    def _today():
        return resolve_today(app.config.get("TODAY"))

    def onboarding():
        kb = app.extensions["kb"]
        store = app.extensions["store"]
        changes_store = app.extensions["changes_store"]
        sid, student = profile_service.current_student(store)
        if request.method == "POST":
            if sid in DEMO_STUDENT_IDS:
                abort(400)
            profile_service.save_quick_onboarding(
                sid, student, request.form, kb, store, changes_store, _today(),
            )
            flash("Profil awal disimpan. Hasil pencocokan beasiswa siap dilihat.")
            return redirect(url_for("catalog"))
        return render_template("onboarding.html", profile=student.get("profile", {}))

    def onboarding_skip():
        store = app.extensions["store"]
        sid, student = profile_service.current_student(store)
        profile_service.skip_onboarding(sid, student, store)
        return redirect(url_for("catalog"))

    def profile():
        kb = app.extensions["kb"]
        store = app.extensions["store"]
        gateway = app.extensions["neo4j_gateway"]
        changes_store = app.extensions["changes_store"]
        sid, student = profile_service.current_student(store)
        if request.method == "POST":
            ok = profile_service.save_profile_submission(
                sid, student, request.form, kb, store, gateway, changes_store, _today(),
            )
            if not ok:
                abort(400)
            flash("Profil disimpan. Hasil pemeriksaan dihitung ulang.")
            return redirect(url_for("catalog"))
        ctx = profile_service.profile_view_data(student, kb)
        return render_template("profile.html", **ctx)

    def profile_attribute():
        """Simpan satu atribut, komitmen, atau dokumen dari modal '+ Isi' di kartu katalog."""
        kb = app.extensions["kb"]
        store = app.extensions["store"]
        gateway = app.extensions["neo4j_gateway"]
        changes_store = app.extensions["changes_store"]
        sid, student = profile_service.current_student(store)
        if sid in DEMO_STUDENT_IDS:
            abort(400)

        kind = (request.form.get("kind") or "attribute").strip()
        field = (request.form.get("field") or "").strip()
        value = request.form.get("value", "")

        if kind == "document":
            ok = profile_service.toggle_document(
                sid, student, field, value in ("1", "ya", "true"),
                kb, store, gateway, changes_store, _today(),
            )
        elif kind == "commitment":
            ok = profile_service.save_commitment(
                sid, student, field, value.strip(),
                kb, store, gateway, changes_store, _today(),
            )
        else:
            ok = profile_service.save_single_attribute(
                sid, student, field, value,
                kb, store, changes_store, _today(),
            )
        if not ok:
            abort(400)

        dest = safe_local_redirect(request.form.get("next"), url_for("catalog"))
        if request.headers.get("X-Requested-With") == "fetch":
            return jsonify({"ok": True, "redirect": dest})
        flash("Data diperbarui. Hasil pencocokan dihitung ulang.")
        return redirect(dest)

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
        flash("Data profilmu berhasil dihapus.")
        return redirect(url_for("onboarding"))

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
        changes_store = app.extensions["changes_store"]
        cur_sid, _ = profile_service.current_student(store)
        sid = request.form.get("student_id", "").strip()

        if sid == "__mine__":
            guest_id, _ = profile_service.ensure_guest_profile(profile_service.get_guest_store())
            session["student_id"] = guest_id
            changes_store.pop(owner_sid=cur_sid)
            return redirect(safe_local_redirect(request.form.get("next"), url_for("profile")))

        if profile_service.is_demo_mode() and sid in DEMO_STUDENT_IDS and store.get(sid) is not None:
            session["student_id"] = sid
            changes_store.pop(owner_sid=cur_sid)
            return redirect(safe_local_redirect(request.form.get("next"), url_for("catalog")))

        if sid == cur_sid:
            return redirect(safe_local_redirect(request.form.get("next"), url_for("catalog")))

        abort(403)

    def api_students():
        store = app.extensions["store"]
        sid, student = profile_service.current_student(store)
        return jsonify({sid: student})

    app.add_url_rule("/onboarding", endpoint="onboarding", view_func=onboarding, methods=["GET", "POST"])
    app.add_url_rule("/onboarding/lewati", endpoint="onboarding_skip", view_func=onboarding_skip, methods=["POST"])
    app.add_url_rule("/profil", endpoint="profile", view_func=profile, methods=["GET", "POST"])
    app.add_url_rule("/profil/atribut", endpoint="profile_attribute", view_func=profile_attribute, methods=["POST"])
    app.add_url_rule("/profil/reset", endpoint="profile_reset", view_func=profile_reset, methods=["POST"])
    app.add_url_rule("/profil/hapus", endpoint="profile_delete", view_func=profile_delete, methods=["POST"])
    app.add_url_rule("/dokumen", endpoint="documents", view_func=documents, methods=["POST"])
    app.add_url_rule("/mahasiswa", endpoint="students", view_func=students, methods=["POST"])
    app.add_url_rule("/api/students", endpoint="api_students", view_func=api_students, methods=["GET"])
