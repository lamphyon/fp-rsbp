"""Aplikasi web Flask: katalog, profil, detail kelayakan, dan basis pengetahuan."""
from __future__ import annotations

import logging
import os
from datetime import date

from flask import (Flask, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)

from . import engine
from . import neo4j_sync
from .graph_queries import GraphQueries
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
    if "NEO4J" not in app.config:
        # Testing tidak pernah menulis ke Neo4j kecuali konfigurasinya diberikan eksplisit.
        if not app.config.get("TESTING"):
            neo4j_sync.load_env(ROOT / ".env")
        app.config["NEO4J"] = None if app.config.get("TESTING") else neo4j_sync.settings()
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
                store.save(sid, {"name": "Mahasiswa Baru", "profile": {"kampus": "ITS"}})
                students = store.all()
            session["student_id"] = sid
        return sid, students[sid]

    def evaluate(student: dict) -> list[dict]:
        return engine.evaluate_all(facts_of(student), kb, today())

    log = logging.getLogger(__name__)
    synced: set[str] = set()          # mahasiswa yang hasilnya sudah ada di Neo4j

    def neo4j_db():
        return (app.config["NEO4J"] or {}).get("database")

    def neo4j_driver():
        """Driver Neo4j (dibuat sekali). Saat pertama terhubung, seluruh graph ditulis ulang
        agar basis pengetahuan dan profil di Neo4j sama dengan JSON."""
        if not app.config["NEO4J"]:
            return None
        driver = app.extensions.get("neo4j_driver")
        if driver is None:
            driver = app.config.get("NEO4J_DRIVER") or neo4j_sync.connect(app.config["NEO4J"])
            students = store.all()
            neo4j_sync.sync_all(driver, kb, students, today(), neo4j_db())
            synced.update(students)
            app.extensions["neo4j_driver"] = driver
        return driver

    def forget_driver(exc: Exception):
        log.warning("Neo4j tidak dapat dihubungi: %s", exc)
        app.extensions.pop("neo4j_driver", None)
        synced.clear()

    def sync_neo4j(sid: str, student: dict):
        """Kirim hasil inferensi terbaru ke Neo4j bila dikonfigurasi. Gagal tidak menghentikan aplikasi."""
        try:
            driver = neo4j_driver()
            if driver is None:
                return
            neo4j_sync.sync_student(driver, kb, sid, student, today(), neo4j_db())
            synced.add(sid)
        except Exception as exc:  # noqa: BLE001 - koneksi/otentikasi/paket hilang
            forget_driver(exc)
            flash(f"Profil disimpan, tetapi sinkronisasi ke Neo4j gagal: {exc}")

    def from_graph(sid: str, student: dict, ask):
        """Jalankan query graph untuk halaman. None = Neo4j tidak dikonfigurasi."""
        try:
            driver = neo4j_driver()
            if driver is None:
                return None
            if sid not in synced:
                neo4j_sync.sync_student(driver, kb, sid, student, today(), neo4j_db())
                synced.add(sid)
            return ask(GraphQueries(driver, neo4j_db()))
        except Exception as exc:  # noqa: BLE001
            forget_driver(exc)
            return {"error": str(exc)}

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
        graph = from_graph(sid, student, lambda g: g.catalog(sid))
        return render_template("catalog.html", evals=shown, all_evals=evals, only=only,
                               changes=changes, graph=graph)

    @app.get("/beasiswa/<scheme_id>")
    def detail(scheme_id):
        if scheme_id not in kb.schemes:
            abort(404)
        sid, student = current()
        ev = engine.evaluate_scheme(kb.schemes[scheme_id], facts_of(student), kb, today())
        changes = [c for c in (session.pop("changes", None) or []) if c["scheme_id"] == scheme_id]
        eligible = ev["eligibility"]["status"] == engine.ELIGIBLE
        graph = from_graph(sid, student, lambda g: g.detail(sid, scheme_id, eligible))
        return render_template("detail.html", ev=ev, changes=changes, graph=graph)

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
            student["documents"] = {d: True for d in kb.documents if request.form.get("doc_" + d)}
            name = request.form.get("_name", "").strip()
            if name:
                student["name"] = name
            store.save(sid, student)
            sync_neo4j(sid, student)
            remember_changes(before, evaluate(student))
            flash("Profil disimpan. Hasil pemeriksaan dihitung ulang.")
            return redirect(url_for("catalog"))
        return render_template("profile.html", profile=student.get("profile", {}),
                               documents=student.get("documents", {}))

    @app.post("/dokumen")
    def documents():
        """Centang/hapus centang satu dokumen dari halaman detail (tanpa unggah berkas)."""
        sid, student = current()
        doc_id = request.form.get("document_id", "")
        if doc_id not in kb.documents:
            abort(400)
        before = evaluate(student)
        docs = student.setdefault("documents", {})
        if request.form.get("punya") == "1":
            docs[doc_id] = True
        else:
            docs.pop(doc_id, None)
        store.save(sid, student)
        sync_neo4j(sid, student)
        remember_changes(before, evaluate(student))
        return redirect((request.referrer or url_for("profile")).split("#")[0] + "#dokumen")

    @app.post("/mahasiswa")
    def students():
        """Ganti profil aktif dari dropdown navbar, atau buat profil baru."""
        sid = request.form.get("student_id", "")
        if sid == "__new__":
            sid = store.new_id("Mahasiswa Baru")
            student = {"name": "Mahasiswa Baru", "profile": {"kampus": "ITS"}}
            store.save(sid, student)
            sync_neo4j(sid, student)
            session["student_id"] = sid
            return redirect(url_for("profile"))
        if sid in store.all():
            session["student_id"] = sid
            session.pop("changes", None)
        return redirect(request.form.get("next") or url_for("catalog"))

    @app.get("/pengetahuan")
    def knowledge():
        graph = neo4j_sync.graph_stats(neo4j_sync.build_graph(kb, store.all(), today()))
        return render_template("knowledge.html", stats=kb.stats(), graph=graph,
                               neo4j_on=bool(app.config["NEO4J"]),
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

    @app.get("/api/kb")
    def api_kb():
        return jsonify({"stats": kb.stats(), "validation_errors": kb.validate(),
                        "graph": neo4j_sync.graph_stats(neo4j_sync.build_graph(kb, store.all(), today()))})

    return app

