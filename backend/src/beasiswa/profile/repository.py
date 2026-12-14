"""Penyimpanan profil mahasiswa: Guest Mode SQLite (default) dan StudentStore JSON (demo/kompatibilitas)."""
from __future__ import annotations

import json
import re
import secrets
import shutil
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from beasiswa.config import SEED_FILE

DEFAULT_RETENTION_DAYS = 30
GUEST_ID_PREFIX = "guest-"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def is_guest_id(sid: str | None) -> bool:
    return bool(sid) and isinstance(sid, str) and sid.startswith(GUEST_ID_PREFIX)


class GuestProfileStore:
    """Penyimpanan profil tamu terisolasi per sesi di SQLite dengan retensi 30 hari."""

    def __init__(self, db_path: Path, retention_days: int = DEFAULT_RETENTION_DAYS):
        self.db_path = Path(db_path)
        self.retention_days = max(1, int(retention_days))
        self._lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS guest_profiles (
                    guest_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL DEFAULT 'Profil Saya',
                    profile_json TEXT NOT NULL DEFAULT '{}',
                    documents_json TEXT NOT NULL DEFAULT '{}',
                    commitments_json TEXT NOT NULL DEFAULT '{}',
                    onboarding_done INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    last_active_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_guest_last_active
                ON guest_profiles (last_active_at)
                """
            )

            conn.execute("""
                CREATE TABLE IF NOT EXISTS guest_changes (
                    guest_id TEXT PRIMARY KEY REFERENCES guest_profiles(guest_id) ON DELETE CASCADE,
                    token TEXT NOT NULL,
                    changes_json TEXT NOT NULL
                )
            """)

    def save_changes(self, guest_id: str, token: str, changes: list[dict]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO guest_changes (guest_id, token, changes_json)
                   SELECT guest_id, ?, ? FROM guest_profiles WHERE guest_id = ?""",
                (token, json.dumps(changes), guest_id),
            )

    def pop_changes(self, guest_id: str, token: str) -> list[dict] | None:
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT changes_json FROM guest_changes WHERE guest_id = ? AND token = ?",
                (guest_id, token),
            ).fetchone()
            if row is None:
                return None
            conn.execute("DELETE FROM guest_changes WHERE guest_id = ?", (guest_id,))
            return json.loads(row["changes_json"])

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "name": row["name"],
            "profile": json.loads(row["profile_json"] or "{}"),
            "documents": json.loads(row["documents_json"] or "{}"),
            "commitments": json.loads(row["commitments_json"] or "{}"),
            "onboarding_done": bool(row["onboarding_done"]),
            "created_at": row["created_at"],
            "last_active_at": row["last_active_at"],
        }

    def draft(self, guest_id: str | None = None, *, now: datetime | None = None) -> tuple[str, dict[str, Any]]:
        ts = _to_iso(now or _utc_now())
        guest_id = guest_id or f"{GUEST_ID_PREFIX}{secrets.token_urlsafe(18)}"
        student = {
            "name": "Profil Saya",
            "profile": {},
            "documents": {},
            "commitments": {},
            "onboarding_done": False,
            "created_at": ts,
            "last_active_at": ts,
        }
        return guest_id, student

    def create(self, *, now: datetime | None = None) -> tuple[str, dict[str, Any]]:
        guest_id, student = self.draft(now=now)
        self.save(guest_id, student, now=now)
        return guest_id, student

    def get(
        self,
        guest_id: str,
        *,
        now: datetime | None = None,
        touch: bool = True,
    ) -> dict[str, Any] | None:
        if not guest_id:
            return None
        current_dt = now or _utc_now()
        cutoff = current_dt - timedelta(days=self.retention_days)
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM guest_profiles WHERE guest_id = ?",
                (guest_id,),
            ).fetchone()
            if row is None:
                return None
            last_active = _parse_iso(row["last_active_at"])
            if last_active is not None and last_active < cutoff:
                conn.execute("DELETE FROM guest_profiles WHERE guest_id = ?", (guest_id,))
                return None
            student = self._row_to_dict(row)
            if touch:
                ts = _to_iso(current_dt)
                conn.execute(
                    "UPDATE guest_profiles SET last_active_at = ? WHERE guest_id = ?",
                    (ts, guest_id),
                )
                student["last_active_at"] = ts
            return student

    def save(
        self,
        guest_id: str,
        student: dict[str, Any],
        *,
        now: datetime | None = None,
    ) -> None:
        ts = _to_iso(now or _utc_now())
        name = str(student.get("name") or "Profil Saya")
        profile_json = json.dumps(student.get("profile") or {}, ensure_ascii=False)
        documents_json = json.dumps(student.get("documents") or {}, ensure_ascii=False)
        commitments_json = json.dumps(student.get("commitments") or {}, ensure_ascii=False)
        onboarding_done = 1 if student.get("onboarding_done") else 0
        created_at = student.get("created_at") or ts
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guest_profiles (
                    guest_id, name, profile_json, documents_json,
                    commitments_json, onboarding_done, created_at, last_active_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(guest_id) DO UPDATE SET
                    name = excluded.name,
                    profile_json = excluded.profile_json,
                    documents_json = excluded.documents_json,
                    commitments_json = excluded.commitments_json,
                    onboarding_done = excluded.onboarding_done,
                    last_active_at = excluded.last_active_at
                """,
                (
                    guest_id,
                    name,
                    profile_json,
                    documents_json,
                    commitments_json,
                    onboarding_done,
                    created_at,
                    ts,
                ),
            )

    def delete(self, guest_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM guest_profiles WHERE guest_id = ?", (guest_id,))
            return cur.rowcount > 0

    def purge_expired(
        self,
        *,
        now: datetime | None = None,
        retention_days: int | None = None,
    ) -> int:
        days = self.retention_days if retention_days is None else max(0, int(retention_days))
        cutoff = _to_iso((now or _utc_now()) - timedelta(days=days))
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM guest_profiles WHERE last_active_at < ?",
                (cutoff,),
            )
            return cur.rowcount

    def count(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM guest_profiles").fetchone()
            return int(row["n"]) if row else 0


class StudentStore:
    """Penyimpanan profil mahasiswa JSON (untuk profil contoh/demo & kompatibilitas)."""

    def __init__(self, path: Path, seed: Path = SEED_FILE):
        self.path = Path(path)
        self._lock = threading.Lock()
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(seed, self.path)

    def _read(self) -> dict:
        with self.path.open(encoding="utf-8") as fh:
            return json.load(fh)

    def _write(self, data: dict):
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        tmp.replace(self.path)

    def all(self) -> dict[str, dict]:
        return self._read()["students"]

    def get(self, sid: str) -> dict | None:
        return self.all().get(sid)

    def save(self, sid: str, student: dict):
        with self._lock:
            data = self._read()
            data["students"][sid] = student
            self._write(data)

    def delete(self, sid: str):
        with self._lock:
            data = self._read()
            data["students"].pop(sid, None)
            self._write(data)

    def new_id(self, name: str) -> str:
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "mahasiswa"
        existing = self.all()
        sid, n = base, 2
        while sid in existing:
            sid, n = f"{base}-{n}", n + 1
        return sid
