"""Fixture bersama untuk suite pengujian fitur ScholarSearch."""
from __future__ import annotations

import re
import shutil

import pytest

from beasiswa.app import create_app
from beasiswa.store import SEED_FILE


def get_csrf_token(client) -> str:
    """Ambil token CSRF sesi saat ini dari meta tag halaman onboarding/profil."""
    html = client.get("/profil").get_data(as_text=True)
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert m is not None, "Meta csrf-token tidak ditemukan"
    return m.group(1)


def post_csrf(client, path: str, data: dict | None = None, **kwargs):
    """Helper POST dengan token CSRF valid untuk sesi client."""
    token = get_csrf_token(client)
    payload = dict(data or {})
    payload.setdefault("_csrf_token", token)
    return client.post(path, data=payload, **kwargs)


@pytest.fixture
def client(tmp_path):
    students = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students)
    guest_db = tmp_path / "guests.sqlite3"
    app = create_app({
        "TESTING": True,
        "STUDENTS_FILE": students,
        "GUEST_DB_PATH": guest_db,
        "TODAY": "2026-11-27",
    })
    c = app.test_client()
    # Lewati onboarding agar fixture default langsung siap mengakses katalog
    post_csrf(c, "/onboarding/lewati")
    return c


@pytest.fixture
def demo_client(tmp_path):
    students = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students)
    guest_db = tmp_path / "guests.sqlite3"
    app = create_app({
        "TESTING": True,
        "DEMO_MODE": True,
        "STUDENTS_FILE": students,
        "GUEST_DB_PATH": guest_db,
        "TODAY": "2026-11-27",
    })
    c = app.test_client()
    post_csrf(c, "/onboarding/lewati")
    return c
