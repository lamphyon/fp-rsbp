"""Uji aplikasi web Flask dan API."""
import io
import shutil

import pytest

from beasiswa.app import create_app
from beasiswa.store import SEED_FILE


@pytest.fixture
def client(tmp_path):
    students = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students)
    app = create_app({"TESTING": True, "STUDENTS_FILE": students,
                      "UPLOAD_DIR": tmp_path / "uploads", "TODAY": "2026-11-27"})
    return app.test_client()


def test_halaman_utama_dapat_dibuka(client):
    for path in ["/", "/profil", "/mahasiswa", "/pengetahuan", "/beasiswa/SCH-BCAF-2026",
                 "/beasiswa/SCH-SB-2025", "/beasiswa/SCH-BB-NON", "/?filter=ELIGIBLE"]:
        r = client.get(path)
        assert r.status_code == 200, path
    assert client.get("/beasiswa/TIDAK-ADA").status_code == 404


def test_turtle_dapat_diunduh(client):
    assert b"owl:Class" in client.get("/pengetahuan/ontology.ttl").data
    assert b"bs:SCH-BCAF-2026" in client.get("/pengetahuan/graph.ttl").data


def test_simpan_profil_menghitung_ulang_dan_menampilkan_perubahan(client):
    client.post("/mahasiswa", data={"action": "switch", "student_id": "contoh-proposal"})
    r = client.get("/beasiswa/SCH-BCAF-2026")
    assert "Belum dapat dipastikan" in r.get_data(as_text=True)
    form = {"kampus": "ITS", "jenjang": "S1", "status_aktif": "ya", "semester": "4", "ipk": "3.30",
            "ips_terakhir": "3.40", "wni": "ya", "aktif_organisasi": "ya",
            "bebas_pidana_napza": "ya", "menerima_beasiswa_lain": "tidak"}
    r = client.post("/profil", data=form, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Perubahan hasil setelah pembaruan terakhir" in html
    evals = client.get("/api/students/contoh-proposal/evaluations").get_json()
    bcaf = next(e for e in evals if e["scheme_id"] == "SCH-BCAF-2026")
    assert bcaf["eligibility"]["status"] == "ELIGIBLE"


def test_tandai_dan_unggah_dokumen(client):
    client.post("/mahasiswa", data={"action": "switch", "student_id": "contoh-proposal"})
    client.post("/dokumen", data={"document_id": "DOK-SKTM", "action": "available"})
    st = client.get("/api/students").get_json()["contoh-proposal"]
    assert st["documents"]["DOK-SKTM"]["available"] is True
    data = {"document_id": "DOK-LISTRIK", "file": (io.BytesIO(b"%PDF-1.4 contoh"), "tagihan.pdf")}
    client.post("/dokumen", data=data, content_type="multipart/form-data")
    st = client.get("/api/students").get_json()["contoh-proposal"]
    assert st["documents"]["DOK-LISTRIK"] == {"available": True, "file": "DOK-LISTRIK-tagihan.pdf"}
    assert client.get("/berkas/contoh-proposal/DOK-LISTRIK-tagihan.pdf").status_code == 200
    bad = {"document_id": "DOK-SKTM", "file": (io.BytesIO(b"x"), "skrip.exe")}
    client.post("/dokumen", data=bad, content_type="multipart/form-data")
    st = client.get("/api/students").get_json()["contoh-proposal"]
    assert "file" not in st["documents"]["DOK-SKTM"]


def test_api_evaluate(client):
    r = client.post("/api/evaluate", json={"scheme_id": "SCH-SB-2025",
                                           "profile": {"kampus": "ITS", "ipk": 3.15}})
    body = r.get_json()
    assert body["eligibility"]["status"] == "UNDETERMINED"
    assert next(c for c in body["criteria"] if c["id"] == "K-SB-06")["status"] == "PASS"
    assert client.get("/api/kb").get_json()["validation_errors"] == []


def test_buat_profil_baru(client):
    r = client.post("/mahasiswa", data={"action": "create", "name": "Mahasiswa Uji"})
    assert r.status_code == 302
    assert "mahasiswa-uji" in client.get("/api/students").get_json()
