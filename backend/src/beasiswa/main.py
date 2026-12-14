"""Application factory tipis ScholarSearch (perakitan ekstensi, keamanan, template, dan rute fitur)."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from flask import Flask, abort, request, send_from_directory
from jinja2 import ChoiceLoader, FileSystemLoader
from werkzeug.middleware.proxy_fix import ProxyFix

from beasiswa import config as cfg_mod
from beasiswa.catalog import routes as catalog_routes
from beasiswa.eligibility import domain as eligibility_domain
from beasiswa.eligibility import routes as eligibility_routes
from beasiswa.eligibility import service as eligibility_service
from beasiswa.knowledge import routes as knowledge_routes
from beasiswa.knowledge.service import Neo4jGateway, get_kb
from beasiswa.profile import routes as profile_routes
from beasiswa.profile import service as profile_service
from beasiswa.profile.domain import DEMO_STUDENT_IDS
from beasiswa.profile.repository import GuestProfileStore, StudentStore
from beasiswa.utils.date_utils import fmt_date, resolve_today
from beasiswa.utils.error_handlers import register_error_handlers
from beasiswa.utils.security import generate_csrf_token, register_security_hooks


def _build_template_loader(frontend_dir: Path) -> ChoiceLoader:
    dirs = [
        frontend_dir / "shared" / "layout",
        frontend_dir / "shared" / "components",
        frontend_dir / "features" / "catalog" / "templates",
        frontend_dir / "features" / "profile" / "templates",
        frontend_dir / "features" / "knowledge" / "templates",
    ]
    return ChoiceLoader([FileSystemLoader(str(d)) for d in dirs])


def create_app(config: dict | None = None, *, root: Path | None = None) -> Flask:
    cfg = dict(config or {})
    base_root = Path(root) if root is not None else cfg_mod.ROOT
    if not cfg.get("TESTING") and cfg.get("LOAD_DOTENV", True):
        cfg_mod.load_env(base_root / ".env")

    is_prod = bool(cfg.get("IS_PRODUCTION", cfg_mod.is_production()))
    retention_days = int(cfg.get("GUEST_RETENTION_DAYS", cfg_mod.guest_retention_days()))

    frontend_dir = base_root / "frontend"
    app = Flask(
        __name__,
        static_folder=str(frontend_dir),
        static_url_path="/static",
    )
    app.jinja_loader = _build_template_loader(frontend_dir)

    default_students_file = base_root / "data" / "students.json"
    if "GUEST_DB_PATH" in cfg:
        default_guest_db = Path(cfg["GUEST_DB_PATH"])
    elif cfg.get("TESTING") and "STUDENTS_FILE" in cfg:
        default_guest_db = Path(cfg["STUDENTS_FILE"]).with_suffix(".sqlite3")
    else:
        default_guest_db = base_root / "data" / "guest_profiles.sqlite3"

    app.config.update(
        SECRET_KEY=cfg_mod.secret_key(),
        STUDENTS_FILE=default_students_file,
        GUEST_DB_PATH=default_guest_db,
        GUEST_RETENTION_DAYS=retention_days,
        DEMO_MODE=cfg_mod.demo_mode_enabled(),
        IS_PRODUCTION=is_prod,
        CSRF_ENABLED=True,
        TRUST_PROXY=cfg_mod.trust_proxy_enabled(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=is_prod,
        PERMANENT_SESSION_LIFETIME=timedelta(days=retention_days),
        TODAY=None,
    )
    app.config.update(cfg)

    if app.config.get("IS_PRODUCTION"):
        app.debug = False
        app.config["DEBUG"] = False
        app.config["SESSION_COOKIE_SECURE"] = True
        secret = str(app.config.get("SECRET_KEY") or "")
        if not secret or secret == cfg_mod.DEFAULT_DEV_SECRET_KEY or len(secret) < 16:
            raise RuntimeError(
                "SECRET_KEY produksi wajib diisi minimal 16 karakter dan tidak boleh memakai nilai bawaan."
            )

    if app.config.get("TRUST_PROXY"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)  # type: ignore[assignment]

    if "NEO4J" not in app.config:
        # Testing tidak pernah menulis ke Neo4j kecuali konfigurasinya diberikan eksplisit.
        app.config["NEO4J"] = None if app.config.get("TESTING") else cfg_mod.neo4j_settings()

    kb = get_kb()
    store = StudentStore(app.config["STUDENTS_FILE"])
    guest_store = GuestProfileStore(
        app.config["GUEST_DB_PATH"],
        retention_days=int(app.config["GUEST_RETENTION_DAYS"]),
    )
    guest_store.purge_expired()
    today_fn = lambda: resolve_today(app.config.get("TODAY"))
    gateway = Neo4jGateway(app, kb, store, today_fn)
    changes_store = profile_service.ChangesStore()

    app.extensions["kb"] = kb
    app.extensions["store"] = store
    app.extensions["guest_store"] = guest_store
    app.extensions["neo4j_gateway"] = gateway
    app.extensions["changes_store"] = changes_store

    # Kompatibilitas URL /static/logo.png agar referensi aset lama tetap mengembalikan 200.
    assets_dir = frontend_dir / "shared" / "assets"

    def legacy_logo():
        return send_from_directory(str(assets_dir), "logo.png")

    app.add_url_rule("/static/logo.png", endpoint="legacy_logo", view_func=legacy_logo, methods=["GET"])

    @app.before_request
    def _block_template_static():
        filename = (request.view_args or {}).get("filename", "")
        if request.endpoint == "static" and filename.lower().endswith(".html"):
            abort(404)

    register_security_hooks(app)

    @app.context_processor
    def inject():
        sid, student = profile_service.current_student(store, guest_store)
        demo_mode = bool(app.config.get("DEMO_MODE", False))
        return {
            "S": eligibility_domain.STATUS_LABEL,
            "G": eligibility_domain.GATE_LABEL,
            "kb": kb,
            "current_id": sid,
            "current_student": student,
            "students": profile_service.visible_students_for_session(sid, student, store),
            "demo_mode": demo_mode,
            "demo_ids": DEMO_STUDENT_IDS,
            "is_demo_student": demo_mode and sid in DEMO_STUDENT_IDS,
            "sidebar_evals": eligibility_service.cached_evals(sid, student, kb, today_fn()),
            "csrf_token": generate_csrf_token,
            "fmt_date": fmt_date,
            "fmt_value": eligibility_domain.fmt_value,
        }

    catalog_routes.register_routes(app)
    profile_routes.register_routes(app)
    eligibility_routes.register_routes(app)
    knowledge_routes.register_routes(app)
    register_error_handlers(app)

    return app
