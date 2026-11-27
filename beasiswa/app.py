"""Aplikasi web Flask: katalog, profil, detail kelayakan, dan basis pengetahuan."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from flask import (Flask, Response, abort, flash, jsonify, redirect, render_template,
                   request, send_from_directory, session, url_for)
from werkzeug.utils import secure_filename

from . import engine
from .graph import semantic_network, to_turtle, triples
from .kb import get_kb
from .store import ROOT, StudentStore

ALLOWED_UPLOADS = {".pdf", ".png", ".jpg", ".jpeg"}


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__, template_folder=str(ROOT / "templates"), static_folder=str(ROOT / "static"))
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-rsbp-beasiswa"),
        STUDENTS_FILE=ROOT / "data" / "students.json",
        UPLOAD_DIR=ROOT / "data" / "uploads",
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
        TODAY=None,
    )
    app.config.update(config or {})
    kb = get_kb()
    store = StudentStore(app.config["STUDENTS_FILE"])
    app.extensions["store"] = store

    def today() -> date:
        t = app.config["TODAY"]
        return date.fromisoformat(t) if isinstance(t, str) else (t or date.today())

    def facts_of(student: dict) -> dict:
        return {**student.get("profile", {}), "documents": student.get("documents", {})}

    def current() -> tuple[str, dict]:
        students = store.all()
        sid = session.get("student_id")
        if sid not in students:
            sid = next(iter(students), None)
            if sid is None:
                sid = "mahasiswa-baru"
                store.save(sid, {"name": "Mahasiswa Baru", "profile": {"kampus": "ITS"}, "documents": {}})
                students = store.all()
            session["student_id"] = sid
        return sid, students[sid]

    def evaluate(student: dict) -> list[dict]:
        return engine.evaluate_all(facts_of(student), kb, today())

    def remember_changes(before, after):
        changes = engine.diff_evaluations(before, after)
        session["changes"] = changes
        return changes

    @app.context_processor
    def inject():
        sid, student = current()
        return {
            "S": engine.STATUS_LABEL,
            "kb": kb,
            "current_id": sid,
            "current_student": student,
            "students": store.all(),
            "fmt_date": engine.fmt_date,
        }

    # ------------------------------------------------------------- halaman
    @app.get("/")
    def catalog():
        sid, student = current()
        evals = evaluate(student)
        only = request.args.get("filter")
        shown = [e for e in evals if not only or e["eligibility"]["status"] == only]
        changes = session.pop("changes", None)
        return render_template("catalog.html", evals=shown, all_evals=evals, only=only,
                               changes=changes)

    @app.get("/beasiswa/<scheme_id>")
    def detail(scheme_id):
        if scheme_id not in kb.schemes:
            abort(404)
        sid, student = current()
        ev = engine.evaluate_scheme(kb.schemes[scheme_id], facts_of(student), kb, today())
        net = semantic_network(kb, scheme_id, ev)
        changes = [c for c in (session.pop("changes", None) or []) if c["scheme_id"] == scheme_id]
        return render_template("detail.html", ev=ev, net=net, changes=changes)

    @app.route("/profil", methods=["GET", "POST"])
    def profile():
        sid, student = current()
        if request.method == "POST":
            before = evaluate(student)
            new_profile = {}
            for fid, attr in kb.attributes.items():
                if attr.get("derived"):
                    continue
                v = request.form.get(fid, "").strip()
                if v != "":
                    new_profile[fid] = v
            facts = engine.normalize_profile(new_profile, kb)
            student["profile"] = {k: v for k, v in facts.items()
                                  if v is not None and not kb.attributes[k].get("derived")}
            name = request.form.get("_name", "").strip()
            if name:
                student["name"] = name
            store.save(sid, student)
            remember_changes(before, evaluate(student))
            flash("Profil disimpan. Hasil pemeriksaan dihitung ulang.")
            return redirect(url_for("catalog"))
        return render_template("profile.html", profile=student.get("profile", {}),
                               documents=student.get("documents", {}))

    @app.post("/dokumen")
    def documents():
        sid, student = current()
        before = evaluate(student)
        doc_id = request.form.get("document_id", "")
        if doc_id not in kb.documents:
            abort(400)
        docs = student.setdefault("documents", {})
        entry = docs.get(doc_id) or {}
        action = request.form.get("action", "toggle")
        upload = request.files.get("file")
        if upload and upload.filename:
            ext = Path(upload.filename).suffix.lower()
            if ext not in ALLOWED_UPLOADS:
                flash("Format berkas harus PDF, PNG, atau JPG.")
                return redirect(request.referrer or url_for("profile"))
            folder = Path(app.config["UPLOAD_DIR"]) / sid
            folder.mkdir(parents=True, exist_ok=True)
            fname = f"{doc_id}-{secure_filename(upload.filename)}"
            upload.save(folder / fname)
            entry = {"available": True, "file": fname}
        elif action == "available":
            entry["available"] = True
        elif action == "unavailable":
            entry = {"available": False}
        else:
            entry["available"] = not entry.get("available", False)
        docs[doc_id] = entry
        store.save(sid, student)
        remember_changes(before, evaluate(student))
        return redirect((request.referrer or url_for("profile")) + "#dokumen")

    @app.get("/berkas/<sid>/<path:filename>")
    def uploaded(sid, filename):
        return send_from_directory(Path(app.config["UPLOAD_DIR"]) / secure_filename(sid), filename)

    @app.route("/mahasiswa", methods=["GET", "POST"])
    def students():
        if request.method == "POST":
            action = request.form.get("action")
            if action == "switch" and request.form.get("student_id") in store.all():
                session["student_id"] = request.form["student_id"]
                session.pop("changes", None)
            elif action == "create":
                name = request.form.get("name", "").strip() or "Mahasiswa Baru"
                sid = store.new_id(name)
                store.save(sid, {"name": name, "profile": {"kampus": "ITS"}, "documents": {}})
                session["student_id"] = sid
                return redirect(url_for("profile"))
            elif action == "delete":
                store.delete(request.form.get("student_id", ""))
            return redirect(request.form.get("next") or url_for("catalog"))
        summaries = {}
        for sid, st in store.all().items():
            evs = evaluate(st)
            summaries[sid] = {k: sum(1 for e in evs if e["eligibility"]["status"] == k)
                              for k in (engine.ELIGIBLE, engine.UNDETERMINED, engine.NOT_ELIGIBLE)}
        return render_template("students.html", summaries=summaries)

    @app.get("/pengetahuan")
    def knowledge():
        return render_template("knowledge.html", stats=kb.stats(), triple_count=len(triples(kb)),
                               rule_text=engine.rule_text, validation=kb.validate())

    @app.get("/pengetahuan/ontology.ttl")
    def ontology_ttl():
        return send_from_directory(kb.directory, "ontology.ttl", mimetype="text/turtle")

    @app.get("/pengetahuan/graph.ttl")
    def graph_ttl():
        return Response(to_turtle(kb), mimetype="text/turtle")

    # ----------------------------------------------------------------- API
    @app.get("/api/students")
    def api_students():
        return jsonify(store.all())

    @app.get("/api/students/<sid>/evaluations")
    def api_student_evals(sid):
        st = store.get(sid)
        if not st:
            abort(404)
        return jsonify(evaluate(st))

    @app.post("/api/evaluate")
    def api_evaluate():
        payload = request.get_json(force=True) or {}
        facts = {**payload.get("profile", {}), "documents": payload.get("documents", {})}
        scheme_id = payload.get("scheme_id")
        if scheme_id:
            if scheme_id not in kb.schemes:
                abort(404)
            return jsonify(engine.evaluate_scheme(kb.schemes[scheme_id], facts, kb, today()))
        return jsonify(engine.evaluate_all(facts, kb, today()))

    @app.get("/api/schemes/<scheme_id>/network")
    def api_network(scheme_id):
        if scheme_id not in kb.schemes:
            abort(404)
        st = store.get(request.args.get("student", "")) if request.args.get("student") else None
        ev = engine.evaluate_scheme(kb.schemes[scheme_id], facts_of(st), kb, today()) if st else None
        return jsonify(semantic_network(kb, scheme_id, ev))

    @app.get("/api/kb")
    def api_kb():
        return jsonify({"stats": kb.stats(), "validation_errors": kb.validate(),
                        "triples": len(triples(kb))})

    return app

