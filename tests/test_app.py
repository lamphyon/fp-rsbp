"""Uji aplikasi web Flask dan API."""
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


def test_halaman_utama_dapat_dibuka(client):
    for path in ["/", "/profil", "/graph", "/graph?q=MATCH%20(n)%20RETURN%20n", "/pengetahuan", "/beasiswa/SCH-BCAF-2026",
                 "/beasiswa/SCH-SB-2025", "/beasiswa/SCH-BB-NON", "/?filter=ELIGIBLE"]:
        r = client.get(path)
        assert r.status_code == 200, path
    assert client.get("/beasiswa/TIDAK-ADA").status_code == 404


def test_simpan_profil_menghitung_ulang_dan_menampilkan_perubahan(client):
    client.post("/mahasiswa", data={"student_id": "contoh-proposal"})
    r = client.get("/beasiswa/SCH-BCAF-2026")
    assert "Belum dapat dipastikan" in r.get_data(as_text=True)
    form = {"kampus": "ITS", "jenjang": "S1", "status_aktif": "ya", "semester": "4", "ipk": "3.30",
            "ips_terakhir": "3.40", "wni": "ya", "aktif_organisasi": "ya", "menerima_beasiswa_lain": "tidak"}
    r = client.post("/profil", data=form, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Perubahan hasil setelah pembaruan terakhir" in html
    evals = client.get("/api/students/contoh-proposal/evaluations").get_json()
    bcaf = next(e for e in evals if e["scheme_id"] == "SCH-BCAF-2026")
    assert bcaf["eligibility"]["status"] == "ELIGIBLE"


def test_api_evaluate(client):
    r = client.post("/api/evaluate", json={"scheme_id": "SCH-SB-2025",
                                           "profile": {"kampus": "ITS", "ipk": 3.15}})
    body = r.get_json()
    assert body["eligibility"]["status"] == "UNDETERMINED"
    assert next(c for c in body["criteria"] if c["id"] == "K-SB-06")["status"] == "PASS"
    assert client.get("/api/kb").get_json()["validation_errors"] == []
    g = client.get("/api/students/contoh-proposal/graph").get_json()
    assert any(n["label"] == "Mahasiswa" for n in g["nodes"])


def test_buat_profil_baru_dari_dropdown(client):
    r = client.post("/mahasiswa", data={"student_id": "__new__"})
    assert r.status_code == 302 and r.location.endswith("/profil")
    assert "mahasiswa-baru" in client.get("/api/students").get_json()
    assert client.get("/mahasiswa").status_code == 405   # halaman daftar mahasiswa sudah dihapus
