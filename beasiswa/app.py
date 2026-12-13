"""Aplikasi web Flask: katalog, profil, detail kelayakan, dan basis pengetahuan."""
from __future__ import annotations

import logging
import os
import threading
import uuid
from collections import OrderedDict
from datetime import date
from urllib.parse import urlsplit

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)

from . import engine
from . import neo4j_sync
from .graph_queries import GraphQueries
from .kb import get_kb
from .store import ROOT, StudentStore

DEMO_STUDENT_IDS = frozenset({
    "contoh-proposal",
    "profil-lengkap",
    "ipk-315",
    "semester-3-prestasi",
})
CONDITIONAL_CORE_FIELDS = frozenset({
    "jenis_beasiswa_lain",
    "beasiswa_lain_mulai",
    "beasiswa_lain_selesai",
})


def _safe_local_redirect(target: str | None, fallback: str, *, allow_same_host: bool = False) -> str:
    """Pastikan tujuan redirect hanya jalur internal aplikasi (anti open-redirect)."""
    if not target:
        return fallback
    raw = target.strip()
    if any(ch in raw for ch in ("\r", "\n", "\\")):
        return fallback
    parsed = urlsplit(raw)
    if parsed.scheme or parsed.netloc:
        if allow_same_host and parsed.scheme in ("http", "https") and parsed.netloc == request.host:
            path = parsed.path or "/"
            if path.startswith("/") and not path.startswith("//"):
                return f"{path}?{parsed.query}" if parsed.query else path
        return fallback
    path = parsed.path
    if not path.startswith("/") or path.startswith("//"):
        return fallback
    return f"{path}?{parsed.query}" if parsed.query else path


def _official_url_for(ev: dict, kb) -> str | None:
    """Pilih URL portal resmi deterministik dari daftar sumber skema."""
    preferred = ("pengumuman resmi", "panduan resmi")
    fallback_url = None
    for sid in ev.get("source_ids", []):
        src = kb.sources.get(sid) or {}
        url = (src.get("url") or "").strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        if (src.get("kind") or "").strip().lower() in preferred:
            return url
        if fallback_url is None:
            fallback_url = url
    return fallback_url


def _local_alternatives_for(ev: dict, evals: list[dict], limit: int = 3) -> list[dict]:
    """Hitung hingga 3 skema alternatif lokal ketika skema aktif TIDAK_COCOK dan Neo4j nonaktif."""
    if ev["eligibility"]["status"] != engine.NOT_ELIGIBLE:
        return []
    failed_items = ev.get("failed", [])
    candidates = [
        e for e in evals
        if e["scheme_id"] != ev["scheme_id"]
        and e["eligibility"]["status"] in (engine.ELIGIBLE, engine.UNDETERMINED)
    ]
    with_diff = []
    fallback_only = []
    for cand in candidates:
        cand_fields = {
            c.get("field") for c in cand.get("criteria", [])
            if c.get("mandatory", True) and c.get("status") != engine.NA and c.get("field")
        }
        tanpa = []
        for fc in failed_items:
            ffield = fc.get("field")
            if ffield and ffield not in cand_fields:
                tanpa.append(fc["label"])
        item = {
            "id": cand["scheme_id"],
            "nama": cand["scheme_name"],
            "status": cand["eligibility"]["status"],
            "tanpa": tanpa[:2],
        }
        if tanpa:
            with_diff.append(item)
        elif cand["eligibility"]["status"] == engine.ELIGIBLE:
            fallback_only.append(item)
    return (with_diff + fallback_only)[:limit]


def create_app(config: dict | None = None) -> Flask:
    cfg = config or {}
    if not cfg.get("TESTING"):
        neo4j_sync.load_env(ROOT / ".env")
    app = Flask(__name__, template_folder=str(ROOT / "templates"), static_folder=str(ROOT / "static"))
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY") or "dev-rsbp-beasiswa",
        STUDENTS_FILE=ROOT / "data" / "students.json",
        TODAY=None,
    )
    app.config.update(cfg)
    if "NEO4J" not in app.config:
        # Testing tidak pernah menulis ke Neo4j kecuali konfigurasinya diberikan eksplisit.
        app.config["NEO4J"] = None if app.config.get("TESTING") else neo4j_sync.settings()
    kb = get_kb()
    store = StudentStore(app.config["STUDENTS_FILE"])
    app.extensions["store"] = store

    def today() -> date:
        t = app.config["TODAY"]
        return date.fromisoformat(t) if isinstance(t, str) else (t or date.today())

    def facts_of(student: dict) -> dict:
        return {
            **student.get("profile", {}),
            "documents": student.get("documents", {}),
            "commitments": student.get("commitments", {}),
        }

    def ensure_personal_profile() -> str:
        students = store.all()
        sid = "profil-saya"
        if sid not in students:
            store.save(sid, {"name": "Profil Saya", "profile": {}, "documents": {}, "commitments": {}})
        return sid

    def current() -> tuple[str, dict]:
        students = store.all()
        sid = session.get("student_id")
        if sid not in students:
            sid = ensure_personal_profile()
            students = store.all()
            session["student_id"] = sid
        return sid, students[sid]

    def evaluate(student: dict) -> list[dict]:
        return engine.evaluate_all(facts_of(student), kb, today())

    def cached_evals(sid: str, student: dict) -> list[dict]:
        cache = getattr(g, "_eval_cache", None)
        if cache is None:
            cache = {}
            g._eval_cache = cache
        if sid not in cache:
            cache[sid] = evaluate(student)
        return cache[sid]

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

    max_recent_changes = 64
    recent_changes: OrderedDict[str, list[dict]] = OrderedDict()
    changes_lock = threading.Lock()

    def remember_changes(before, after):
        changes = engine.diff_evaluations(before, after)
        old_token = session.pop("changes_id", None)
        token = uuid.uuid4().hex
        with changes_lock:
            if old_token:
                recent_changes.pop(old_token, None)
            recent_changes[token] = changes
            while len(recent_changes) > max_recent_changes:
                recent_changes.popitem(last=False)
        session["changes_id"] = token
        return changes

    def pop_changes():
        token = session.pop("changes_id", None)
        if not token:
            return None
        with changes_lock:
            return recent_changes.pop(token, None)

    @app.context_processor
    def inject():
        sid, student = current()
        return {
            "S": engine.STATUS_LABEL,
            "G": engine.GATE_LABEL,
            "kb": kb,
            "current_id": sid,
            "current_student": student,
            "students": store.all(),
            "demo_ids": DEMO_STUDENT_IDS,
            "is_demo_student": sid in DEMO_STUDENT_IDS,
            "sidebar_evals": cached_evals(sid, student),
            "fmt_date": engine.fmt_date,
            "fmt_value": engine.fmt_value,
        }

    # ------------------------------------------------------------- halaman
    @app.get("/")
    def catalog():
        sid, student = current()
        evals = cached_evals(sid, student)
        only = request.args.get("filter")
        only_open = request.args.get("open") == "1"
        shown = [
            e for e in evals
            if (not only or e["eligibility"]["status"] == only)
            and (not only_open or e["period"]["registration_status"] == "Dibuka")
        ]
        changes = pop_changes()
        graph = from_graph(sid, student, lambda gq: gq.catalog(sid))
        _, derivations = engine.derive(engine.normalize_profile(facts_of(student), kb), kb)
        return render_template("catalog.html", evals=shown, all_evals=evals, only=only,
                               only_open=only_open, changes=changes, graph=graph,
                               derivations=derivations)

    @app.get("/beasiswa/<scheme_id>")
    def detail(scheme_id):
        if scheme_id not in kb.schemes:
            abort(404)
        sid, student = current()
        ev = engine.evaluate_scheme(kb.schemes[scheme_id], facts_of(student), kb, today())
        changes = [c for c in (pop_changes() or []) if c["scheme_id"] == scheme_id]
        eligible = ev["eligibility"]["status"] == engine.ELIGIBLE
        graph = from_graph(sid, student, lambda g: g.detail(sid, scheme_id, eligible))
        official_url = _official_url_for(ev, kb)
        local_alternatives = (
            _local_alternatives_for(ev, cached_evals(sid, student))
            if graph is None else []
        )
        raw_profile = student.get("profile", {})
        raw_commitments = student.get("commitments", {})
        effective_commitments = {}
        for fid, attr in kb.attributes.items():
            if attr.get("tier") != "program":
                continue
            raw_val = raw_commitments.get(fid) if fid in raw_commitments else raw_profile.get(fid)
            val = raw_val if isinstance(raw_val, bool) else engine._to_bool(raw_val)
            if val is not None:
                effective_commitments[fid] = val
        return render_template("detail.html", ev=ev, changes=changes, graph=graph,
                               commitments=effective_commitments,
                               official_url=official_url,
                               local_alternatives=local_alternatives)

    @app.route("/profil", methods=["GET", "POST"])
    def profile():
        sid, student = current()
        if request.method == "POST":
            before = evaluate(student)
            old_profile = student.get("profile", {})
            commitments = student.get("commitments")
            if not isinstance(commitments, dict):
                commitments = {}

            new_profile = {}
            for fid, attr in kb.attributes.items():
                tier = attr.get("tier")
                if tier == "program" and fid not in commitments:
                    legacy_value = engine._to_bool(old_profile.get(fid))
                    if legacy_value is not None:
                        commitments[fid] = legacy_value
                if attr.get("derived") or tier not in ("core", "additional"):
                    continue
                v = request.form.get(fid, "").strip()
                if v != "":
                    new_profile[fid] = v
            student["commitments"] = commitments
            facts = engine.normalize_profile(new_profile, kb)
            student["profile"] = {
                k: v for k, v in facts.items()
                if v is not None
                and not kb.attributes[k].get("derived")
                and kb.attributes[k].get("tier") in ("core", "additional")
            }
            student["documents"] = {d: True for d in kb.documents if request.form.get("doc_" + d)}
            name = request.form.get("_name", "").strip()
            if name:
                student["name"] = name
            store.save(sid, student)
            sync_neo4j(sid, student)
            remember_changes(before, evaluate(student))
            flash("Profil disimpan. Hasil pemeriksaan dihitung ulang.")
            return redirect(url_for("catalog"))
        _, derivations = engine.derive(engine.normalize_profile(facts_of(student), kb), kb)
        core_fields = [
            fid for fid, attr in kb.attributes.items()
            if attr.get("tier") == "core"
            and not attr.get("derived")
            and fid not in CONDITIONAL_CORE_FIELDS
        ]
        prof = student.get("profile", {})
        core_filled = sum(1 for fid in core_fields if prof.get(fid) is not None and prof.get(fid) != "")
        return render_template("profile.html", profile=prof,
                               documents=student.get("documents", {}),
                               derivations=derivations,
                               core_filled=core_filled, core_total=len(core_fields))

    @app.post("/profil/reset")
    def profile_reset():
        """Kosongkan seluruh isian profil, dokumen, dan komitmen profil aktif (profil contoh ditolak)."""
        sid, student = current()
        if sid in DEMO_STUDENT_IDS:
            abort(400)
        before = evaluate(student)
        student["profile"] = {}
        student["documents"] = {}
        student["commitments"] = {}
        store.save(sid, student)
        sync_neo4j(sid, student)
        remember_changes(before, evaluate(student))
        flash("Isian profil berhasil dikosongkan.")
        return redirect(url_for("profile"))

    @app.post("/profil/hapus")
    def profile_delete():
        """Hapus profil aktif buatan pengguna (profil contoh tidak dapat dihapus)."""
        sid, _ = current()
        if sid in DEMO_STUDENT_IDS:
            abort(400)
        store.delete(sid)
        pop_changes()
        next_sid = ensure_personal_profile()
        session["student_id"] = next_sid
        flash("Profil dihapus.")
        return redirect(url_for("catalog"))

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
        dest = _safe_local_redirect(request.referrer, url_for("profile"), allow_same_host=True)
        return redirect(dest.split("#")[0] + "#dokumen")

    @app.post("/komitmen")
    def commitment():
        """Simpan atau reset komitmen khusus program dari halaman detail beasiswa."""
        sid, student = current()
        field = request.form.get("field", "").strip()
        attr = kb.attributes.get(field)
        if not attr or attr.get("tier") != "program":
            abort(400)
        raw_val = request.form.get("value", "").strip()
        before = evaluate(student)
        student.get("profile", {}).pop(field, None)
        commitments = student.setdefault("commitments", {})
        if raw_val == "":
            commitments.pop(field, None)
        else:
            parsed = engine._to_bool(raw_val)
            if parsed is None:
                abort(400)
            commitments[field] = parsed
        store.save(sid, student)
        sync_neo4j(sid, student)
        remember_changes(before, evaluate(student))
        scheme_id = request.form.get("scheme_id", "").strip()
        if scheme_id in kb.schemes:
            return redirect(url_for("detail", scheme_id=scheme_id) + "#komitmen")
        return redirect(url_for("catalog"))

    @app.post("/mahasiswa")
    def students():
        """Ganti profil aktif dari dropdown navbar, atau buat profil baru."""
        sid = request.form.get("student_id", "")
        if sid == "__new__":
            sid = store.new_id("Mahasiswa Baru")
            student = {"name": "Mahasiswa Baru", "profile": {}, "documents": {}, "commitments": {}}
            store.save(sid, student)
            sync_neo4j(sid, student)
            session["student_id"] = sid
            pop_changes()
            return redirect(url_for("profile"))
        if sid == "__mine__":
            mine_sid = ensure_personal_profile()
            session["student_id"] = mine_sid
            pop_changes()
            return redirect(_safe_local_redirect(request.form.get("next"), url_for("profile")))
        if sid in store.all():
            session["student_id"] = sid
            pop_changes()
        return redirect(_safe_local_redirect(request.form.get("next"), url_for("catalog")))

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
        facts = dict(payload.get("profile") or {})
        if "documents" in payload:
            facts["documents"] = payload["documents"]
        if "commitments" in payload:
            facts["commitments"] = payload["commitments"]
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

    @app.get("/health")
    def health():
        errs = kb.validate()
        ok = len(errs) == 0
        return jsonify({
            "status": "ok" if ok else "degraded",
            "programs": len(kb.programs),
            "schemes": len(kb.schemes),
            "kb_valid": ok,
        }), (200 if ok else 503)

    @app.errorhandler(404)
    def not_found(_exc):
        return render_template(
            "error.html",
            code=404,
            title="Halaman tidak ditemukan",
            message="Tautan atau skema beasiswa yang kamu cari tidak tersedia.",
        ), 404

    @app.errorhandler(500)
    def server_error(_exc):
        tpl = app.jinja_env.get_template("error.html")
        return tpl.render(
            url_for=url_for,
            code=500,
            title="Terjadi gangguan",
            message="Maaf, sistem mengalami kendala saat memproses permintaan. Silakan coba lagi.",
        ), 500

    return app
