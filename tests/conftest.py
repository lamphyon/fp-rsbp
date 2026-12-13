"""Fixture bersama untuk suite pengujian fitur ScholarSearch."""
from __future__ import annotations

import shutil

import pytest

from beasiswa.app import create_app
from beasiswa.store import SEED_FILE


@pytest.fixture
def client(tmp_path):
    students = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students)
    app = create_app({"TESTING": True, "STUDENTS_FILE": students, "TODAY": "2026-11-27"})
    return app.test_client()
