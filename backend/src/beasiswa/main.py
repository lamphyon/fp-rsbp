"""Application factory tipis ScholarSearch (perakitan ekstensi, template, dan rute fitur)."""
from __future__ import annotations

from pathlib import Path

from flask import Flask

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
from beasiswa.profile.repository import StudentStore
from beasiswa.utils.date_utils import fmt_date, resolve_today
from beasiswa.utils.error_handlers import register_error_handlers


def create_app(config: dict | None = None, *, root: Path | None = None) -> Flask:
    cfg = config or {}
    base_root = Path(root) if root is not None else cfg_mod.ROOT
    if not cfg.get("TESTING"):
        cfg_mod.load_env(base_root / ".env")

    app = Flask(
        __name__,
        template_folder=str(base_root / "templates"),
        static_folder=str(base_root / "static"),
        static_url_path="/static",
    )

    app.config.update(
        SECRET_KEY=cfg_mod.secret_key(),
        STUDENTS_FILE=base_root / "data" / "students.json",
        TODAY=None,
    )
    app.config.update(cfg)
    if "NEO4J" not in app.config:
        # Testing tidak pernah menulis ke Neo4j kecuali konfigurasinya diberikan eksplisit.
        app.config["NEO4J"] = None if app.config.get("TESTING") else cfg_mod.neo4j_settings()

    kb = get_kb()
    store = StudentStore(app.config["STUDENTS_FILE"])
    today_fn = lambda: resolve_today(app.config.get("TODAY"))
    gateway = Neo4jGateway(app, kb, store, today_fn)
    changes_store = profile_service.ChangesStore()

    app.extensions["kb"] = kb
    app.extensions["store"] = store
    app.extensions["neo4j_gateway"] = gateway
    app.extensions["changes_store"] = changes_store

    @app.context_processor
    def inject():
        sid, student = profile_service.current_student(store)
        return {
            "S": eligibility_domain.STATUS_LABEL,
            "G": eligibility_domain.GATE_LABEL,
            "kb": kb,
            "current_id": sid,
            "current_student": student,
            "students": store.all(),
            "demo_ids": DEMO_STUDENT_IDS,
            "is_demo_student": sid in DEMO_STUDENT_IDS,
            "sidebar_evals": eligibility_service.cached_evals(sid, student, kb, today_fn()),
            "fmt_date": fmt_date,
            "fmt_value": eligibility_domain.fmt_value,
        }

    catalog_routes.register_routes(app)
    profile_routes.register_routes(app)
    eligibility_routes.register_routes(app)
    knowledge_routes.register_routes(app)
    register_error_handlers(app)

    return app
