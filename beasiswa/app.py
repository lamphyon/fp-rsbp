"""Aplikasi web Flask: katalog, profil, detail kelayakan, dan basis pengetahuan."""
from __future__ import annotations

import os
from datetime import date

from flask import (Flask, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)

from . import engine
from .graph import student_graph, triples
from .kb import get_kb
from .store import ROOT, StudentStore


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__, template_folder=str(ROOT / "templates"), static_folder=str(ROOT / "static"))
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-rsbp-beasiswa"),
        STUDENTS_FILE=ROOT / "data" / "students.json",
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
        return student.get("profile", {})

    def current() -> tuple[str, dict]:
        students = store.all()
        sid = session.get("student_id")
        if sid not in students:
            sid = next(iter(students), None)
            if sid is None:
                sid = "mahasiswa-baru"
                store.save(sid, {"name": "Mahasiswa Baru", "profile": {"kampus": "ITS"}})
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
        changes = [c for c in (session.pop("changes", None) or []) if c["scheme_id"] == scheme_id]
        return render_template("detail.html", ev=ev, changes=changes)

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
        return render_template("profile.html", profile=student.get("profile", {}))

    @app.post("/mahasiswa")
    def students():
        """Ganti profil aktif dari dropdown navbar, atau buat profil baru."""
        sid = request.form.get("student_id", "")
        if sid == "__new__":
            sid = store.new_id("Mahasiswa Baru")
            store.save(sid, {"name": "Mahasiswa Baru", "profile": {"kampus": "ITS"}})
            session["student_id"] = sid
            return redirect(url_for("profile"))
        if sid in store.all():
            session["student_id"] = sid
            session.pop("changes", None)
        return redirect(request.form.get("next") or url_for("catalog"))

    @app.get("/graph")
    def graph():
        sid, student = current()
        return render_template("graph.html", graph=student_graph(kb, student, evaluate(student)),
                               initial_query=request.args.get("q", ""))

    @app.get("/pengetahuan")
    def knowledge():
        return render_template("knowledge.html", stats=kb.stats(), triple_count=len(triples(kb)),
                               rule_text=engine.rule_text, validation=kb.validate())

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
        facts = payload.get("profile", {})
        scheme_id = payload.get("scheme_id")
        if scheme_id:
            if scheme_id not in kb.schemes:
                abort(404)
            return jsonify(engine.evaluate_scheme(kb.schemes[scheme_id], facts, kb, today()))
        return jsonify(engine.evaluate_all(facts, kb, today()))

    @app.get("/api/students/<sid>/graph")
    def api_student_graph(sid):
        st = store.get(sid)
        if not st:
            abort(404)
        return jsonify(student_graph(kb, st, evaluate(st)))

    @app.get("/api/kb")
    def api_kb():
        return jsonify({"stats": kb.stats(), "validation_errors": kb.validate(),
                        "triples": len(triples(kb))})

    return app

