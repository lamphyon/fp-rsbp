"""Layanan basis pengetahuan (singleton KB, sinkronisasi Neo4j, dan gateway aplikasi)."""
from __future__ import annotations

import logging
from datetime import date
from typing import Callable

from flask import Flask, flash

from beasiswa.knowledge.models import KnowledgeBase
from beasiswa.knowledge.repository import (
    GraphQueries,
    _write_static,
    _write_student,
    build_graph,
    connect,
    graph_stats,
    Q_PRUNE_STUDENTS,
    student_graph,
)
from beasiswa.profile.repository import is_guest_id

_KB: KnowledgeBase | None = None
log = logging.getLogger(__name__)


def get_kb() -> KnowledgeBase:
    global _KB
    if _KB is None:
        _KB = KnowledgeBase()
    return _KB


def sync_all(
    driver,
    kb: KnowledgeBase,
    students: dict[str, dict],
    today: date | None = None,
    database: str | None = None,
) -> dict:
    """Tulis ulang seluruh graph: basis pengetahuan dan semua mahasiswa."""
    graph = build_graph(kb, students, today)
    with driver.session(database=database) as session:
        _write_static(session, graph["static"])
        for sg in graph["students"]:
            _write_student(session, sg)
        session.run(Q_PRUNE_STUDENTS, ids=list(students))
    return graph_stats(graph)


def sync_student(
    driver,
    kb: KnowledgeBase,
    sid: str,
    student: dict,
    today: date | None = None,
    database: str | None = None,
) -> None:
    """Perbarui satu mahasiswa saja (dipanggil setiap profil disimpan)."""
    with driver.session(database=database) as session:
        _write_student(session, student_graph(kb, sid, student, today))


class Neo4jGateway:
    """Singleton gateway Neo4j per aplikasi Flask (disimpan di app.extensions)."""

    def __init__(self, app: Flask, kb: KnowledgeBase, store, today_fn: Callable[[], date]):
        self.app = app
        self.kb = kb
        self.store = store
        self.today_fn = today_fn
        self.synced: set[str] = set()

    def database(self) -> str | None:
        return (self.app.config.get("NEO4J") or {}).get("database")

    def driver(self):
        """Driver Neo4j (dibuat sekali). Saat pertama terhubung, seluruh graph ditulis ulang."""
        if not self.app.config.get("NEO4J"):
            return None
        drv = self.app.extensions.get("neo4j_driver")
        if drv is None:
            drv = self.app.config.get("NEO4J_DRIVER") or connect(self.app.config["NEO4J"])
            students = self.store.all() if self.app.config.get("DEMO_MODE") else {}
            sync_all(drv, self.kb, students, self.today_fn(), self.database())
            self.synced.update(students)
            self.app.extensions["neo4j_driver"] = drv
        return drv

    def forget_driver(self, exc: Exception) -> None:
        log.warning("Neo4j tidak dapat dihubungi: %s", exc)
        self.app.extensions.pop("neo4j_driver", None)
        self.synced.clear()

    def sync_student_safe(self, sid: str, student: dict) -> None:
        """Kirim hasil inferensi terbaru ke Neo4j bila dikonfigurasi (data tamu tidak dikirim)."""
        if is_guest_id(sid):
            return
        try:
            drv = self.driver()
            if drv is None:
                return
            sync_student(drv, self.kb, sid, student, self.today_fn(), self.database())
            self.synced.add(sid)
        except Exception as exc:  # noqa: BLE001
            self.forget_driver(exc)
            flash(f"Profil disimpan, tetapi sinkronisasi ke Neo4j gagal: {exc}")

    def query_for_student(self, sid: str, student: dict, ask: Callable[[GraphQueries], dict]):
        """Jalankan query graph untuk halaman. None = Neo4j tidak dikonfigurasi atau profil tamu."""
        if is_guest_id(sid):
            return None
        try:
            drv = self.driver()
            if drv is None:
                return None
            if sid not in self.synced:
                sync_student(drv, self.kb, sid, student, self.today_fn(), self.database())
                self.synced.add(sid)
            return ask(GraphQueries(drv, self.database()))
        except Exception as exc:  # noqa: BLE001
            self.forget_driver(exc)
            return {"error": str(exc)}
