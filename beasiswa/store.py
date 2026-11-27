"""Penyimpanan profil mahasiswa (fakta dinamis) dalam berkas JSON."""
from __future__ import annotations

import json
import re
import shutil
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED_FILE = ROOT / "data" / "seed_students.json"


class StudentStore:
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
