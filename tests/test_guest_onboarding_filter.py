"""Pengujian menyeluruh Tahap 2, 3, 5, dan 6: Guest Mode SQLite, keamanan, onboarding, + Isi, Smart Filter."""
from __future__ import annotations

import shutil
from datetime import datetime, timedelta, timezone

import pytest

from beasiswa.app import create_app
from beasiswa.catalog.domain import filter_catalog_evals
from beasiswa.kb import get_kb
from beasiswa.profile.repository import GuestProfileStore, is_guest_id
from beasiswa.store import SEED_FILE
from conftest import get_csrf_token, post_csrf


def _make_app(tmp_path, **extra):
    tmp_path.mkdir(parents=True, exist_ok=True)
    students = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students)
    cfg = {
        "TESTING": True,
        "STUDENTS_FILE": students,
        "GUEST_DB_PATH": tmp_path / "guests.sqlite3",
        "TODAY": "2026-05-20",
    }
    cfg.update(extra)
    return create_app(cfg)


# ---------------- Tahap 2: Guest Mode SQLite & Isolasi Sesi ----------------

def test_dua_sesi_tamu_terisolasi_di_sqlite_dan_api(tmp_path):
    app = _make_app(tmp_path)
    ca = app.test_client()
    cb = app.test_client()

    post_csrf(ca, "/onboarding", {"kampus": "ITS", "jenjang": "S1", "semester": "5", "ipk": "3.80", "status_aktif": "ya"})
    post_csrf(cb, "/onboarding", {"kampus": "LAINNYA", "jenjang": "S1", "semester": "1", "ipk": "2.10", "status_aktif": "ya"})

    data_a = ca.get("/api/students").get_json()
    data_b = cb.get("/api/students").get_json()
    assert len(data_a) == 1 and len(data_b) == 1
    sid_a = next(iter(data_a))
    sid_b = next(iter(data_b))
    assert sid_a != sid_b
    assert is_guest_id(sid_a) and is_guest_id(sid_b)
    assert data_a[sid_a]["profile"]["ipk"] == 3.80
    assert data_b[sid_b]["profile"]["ipk"] == 2.10

    # A tidak bisa baca evaluasi B atau pindah ke sesi B atau demo
    assert ca.get(f"/api/students/{sid_b}/evaluations").status_code == 403
    assert ca.get("/api/students/profil-lengkap/evaluations").status_code == 403
    assert post_csrf(ca, "/mahasiswa", {"student_id": sid_b}).status_code == 403
    assert post_csrf(ca, "/mahasiswa", {"student_id": "profil-lengkap"}).status_code == 403

    # A bisa baca evaluasinya sendiri
    assert ca.get(f"/api/students/{sid_a}/evaluations").status_code == 200

    # /pengetahuan dan /api/kb tidak membocorkan jumlah/data mahasiswa tamu
    kb_api = ca.get("/api/kb").get_json()
    assert kb_api["graph"]["mahasiswa"] == 0


def test_retensi_30_hari_dan_purge_profil_tamu_kedaluwarsa(tmp_path):
    store = GuestProfileStore(tmp_path / "ret.sqlite3", retention_days=30)
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    old_ts = now - timedelta(days=31)
    fresh_ts = now - timedelta(days=5)

    old_id, _ = store.create(now=old_ts)
    fresh_id, _ = store.create(now=fresh_ts)
    assert store.count() == 2

    # Akses profil yang sudah >30 hari tidak aktif langsung mengembalikan None & menghapus barisnya
    assert store.get(old_id, now=now) is None
    assert store.get(fresh_id, now=now) is not None
    assert store.count() == 1

    # Purge massal menghapus semua baris melewati batas retensi
    old2, _ = store.create(now=now - timedelta(days=45))
    deleted = store.purge_expired(now=now)
    assert deleted == 1
    assert store.get(old2, now=now) is None
    assert store.count() == 1


def test_mode_demo_terpisah_dari_default_guest_mode(tmp_path):
    app_default = _make_app(tmp_path / "d1")
    c = app_default.test_client()
    post_csrf(c, "/onboarding/lewati")
    html = c.get("/").get_data(as_text=True)
    assert "Simulasi Profil Contoh" not in html
    assert "Coba Profil Contoh" not in html

    app_demo = _make_app(tmp_path / "d2", DEMO_MODE=True)
    cd = app_demo.test_client()
    post_csrf(cd, "/onboarding/lewati")
    html_demo = cd.get("/").get_data(as_text=True)
    assert "Simulasi Profil Contoh" in html_demo
    assert post_csrf(cd, "/mahasiswa", {"student_id": "profil-lengkap"}).status_code == 302


# ---------------- Tahap 3: CSRF, Cookie Aman, Konfigurasi Produksi ----------------

def test_csrf_menolak_post_tanpa_token_dan_menerima_token_valid(tmp_path):
    app = _make_app(tmp_path)
    c = app.test_client()
    # Tanpa token -> 403 di seluruh endpoint mutasi
    assert c.post("/onboarding/lewati").status_code == 403
    assert c.post("/onboarding", data={"kampus": "ITS"}).status_code == 403
    assert c.post("/profil", data={"kampus": "ITS"}).status_code == 403
    assert c.post("/profil/atribut", data={"field": "ipk", "value": "3.50"}).status_code == 403
    assert c.post("/profil/reset").status_code == 403
    assert c.post("/profil/hapus").status_code == 403
    assert c.post("/dokumen", data={"document_id": "DOK-SKTM", "punya": "1"}).status_code == 403
    assert c.post("/komitmen", data={"field": "bersedia_program_pengembangan", "value": "ya"}).status_code == 403

    # Dengan header X-CSRF-Token -> diterima
    token = get_csrf_token(c)
    r = c.post("/onboarding/lewati", headers={"X-CSRF-Token": token})
    assert r.status_code == 302


def test_konfigurasi_produksi_menolak_secret_lemah_dan_paksa_secure_cookie(tmp_path):
    students = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students)

    with pytest.raises(RuntimeError):
        create_app({
            "TESTING": True,
            "IS_PRODUCTION": True,
            "SECRET_KEY": "dev-rsbp-beasiswa",
            "STUDENTS_FILE": students,
            "GUEST_DB_PATH": tmp_path / "p1.sqlite3",
        })

    app = create_app({
        "TESTING": True,
        "IS_PRODUCTION": True,
        "DEBUG": True,
        "SECRET_KEY": "kunci-produksi-sangat-panjang-dan-acak-2026",
        "STUDENTS_FILE": students,
        "GUEST_DB_PATH": tmp_path / "p2.sqlite3",
    })
    assert app.debug is False
    assert app.config["DEBUG"] is False
    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"

    r = app.test_client().get("/onboarding")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert "Strict-Transport-Security" in r.headers
    assert "no-store" in r.headers.get("Cache-Control", "")


# ---------------- Tahap 5: Quick Onboarding & Progressive Profiling (+ Isi) ----------------

def test_quick_onboarding_6_field_dan_bisa_dilewati(tmp_path):
    app = _make_app(tmp_path)
    c = app.test_client()

    # Pengunjung baru di "/" langsung diarahkan ke "/onboarding"
    r0 = c.get("/")
    assert r0.status_code == 302 and r0.location.endswith("/onboarding")

    html = c.get("/onboarding").get_data(as_text=True)
    for fname in ("kampus", "prodi", "jenjang", "semester", "ipk", "status_aktif"):
        assert f'name="{fname}"' in html
    assert "Jelajahi tanpa mengisi profil" in html

    # Isi tanpa IPK (opsional) -> langsung masuk katalog dan tidak gagal karena IPK kosong
    r1 = post_csrf(c, "/onboarding", {
        "kampus": "ITS", "prodi": "IF", "jenjang": "S1", "semester": "5", "ipk": "", "status_aktif": "ya",
    })
    assert r1.status_code == 302 and r1.location.endswith("/")
    sid = next(iter(c.get("/api/students").get_json()))
    prof = c.get("/api/students").get_json()[sid]["profile"]
    assert prof["kampus"] == "ITS" and prof["semester"] == 5 and "ipk" not in prof

    evals = c.get(f"/api/students/{sid}/evaluations").get_json()
    bcaf = next(e for e in evals if e["scheme_id"] == "SCH-BCAF-2026")
    # IPK kosong -> UNDETERMINED, bukan NOT_ELIGIBLE
    assert bcaf["eligibility"]["status"] == "UNDETERMINED"


def test_progressive_profiling_plus_isi_memperbarui_hasil_dan_pertahankan_filter(tmp_path):
    app = _make_app(tmp_path)
    c = app.test_client()
    post_csrf(c, "/onboarding", {
        "kampus": "ITS", "jenjang": "S1", "semester": "4", "ipk": "3.50", "status_aktif": "ya",
    })

    # Katalog menampilkan tombol "+ Isi" untuk atribut kosong
    cat_html = c.get("/?status=dibuka&sort=nama").get_data(as_text=True)
    assert 'class="ss-quick-fill-btn"' in cat_html
    assert "+ Isi" in cat_html

    # Simpan satu atribut (ips_terakhir) sambil membawa filter aktif di next
    r = post_csrf(c, "/profil/atribut", {
        "kind": "attribute",
        "field": "ips_terakhir",
        "value": "3.45",
        "next": "/?status=dibuka&sort=nama",
    })
    assert r.status_code == 302
    assert r.location.endswith("/?status=dibuka&sort=nama")

    sid = next(iter(c.get("/api/students").get_json()))
    prof = c.get("/api/students").get_json()[sid]["profile"]
    assert prof["ips_terakhir"] == 3.45
    assert prof["ipk"] == 3.50  # isian lama tetap terjaga


# ---------------- Tahap 6: Smart Filter & Pengurutan (termasuk fixture kategori) ----------------

def test_smart_filter_kombinasi_urutan_dan_array_kosong(tmp_path, monkeypatch):
    app = _make_app(tmp_path, TODAY="2026-05-20")
    kb = app.extensions["kb"]

    # Simpan nilai asli lalu pasang fixture benefit_types & application_tracks sementara
    originals = {
        sid: (list(s.benefit_types), list(s.application_tracks))
        for sid, s in kb.schemes.items()
    }
    try:
        for s in kb.schemes.values():
            s.benefit_types = []
            s.application_tracks = []
        kb.schemes["SCH-BCAF-2026"].benefit_types = ["biaya_pendidikan", "uang_saku"]
        kb.schemes["SCH-BCAF-2026"].application_tracks = ["prestasi", "ekonomi"]
        kb.schemes["SCH-SB-2025"].benefit_types = ["ukt", "uang_saku", "pembinaan"]
        kb.schemes["SCH-SB-2025"].application_tracks = ["prestasi"]

        c = app.test_client()
        post_csrf(c, "/onboarding/lewati")

        # Kombinasi: uang_saku + prestasi + sedang dibuka -> hanya SCH-BCAF-2026
        html = c.get("/?benefit=uang_saku&track=prestasi&status=dibuka").get_data(as_text=True)
        assert "/beasiswa/SCH-BCAF-2026" in html
        assert "/beasiswa/SCH-SB-2025" not in html

        # Multi-benefit AND (ukt + uang_saku) -> hanya SCH-SB-2025
        html2 = c.get("/?benefit=ukt&benefit=uang_saku").get_data(as_text=True)
        assert "/beasiswa/SCH-SB-2025" in html2
        assert "/beasiswa/SCH-BCAF-2026" not in html2

        # Filter status belum_terverifikasi & urutan deadline tidak menganggap unverified sebagai deadline resmi
        evals = c.get(f"/api/students/{next(iter(c.get('/api/students').get_json()))}/evaluations").get_json()
        sorted_deadline = filter_catalog_evals(evals, kb=kb, sort_by="deadline")
        first_ver = sorted_deadline[0]["verification"]["status"]
        last_ver = sorted_deadline[-1]["verification"]["status"]
        assert first_ver == "terverifikasi"
        assert last_ver != "terverifikasi"

        sorted_nama = filter_catalog_evals(evals, kb=kb, sort_by="nama")
        names = [e["scheme_name"].lower() for e in sorted_nama]
        assert names == sorted(names)

        # Array kosong ditangani aman saat tidak ada filter benefit/track
        assert len(filter_catalog_evals(evals, kb=kb)) == 29
        # Array kosong dikecualikan saat filter asrama aktif (0 hasil, tanpa error)
        assert filter_catalog_evals(evals, kb=kb, benefits=["asrama"]) == []
    finally:
        for sid, (bt, at) in originals.items():
            kb.schemes[sid].benefit_types = bt
            kb.schemes[sid].application_tracks = at


def test_real_catalog_filters_and_verified_dates(tmp_path):
    app = _make_app(tmp_path)
    c = app.test_client()
    post_csrf(c, "/onboarding/lewati")
    html = c.get("/?benefit=pembinaan&track=umum&status=dibuka").get_data(as_text=True)
    assert "/beasiswa/SCH-BCAF-2026" in html
    assert "/beasiswa/SCH-BB-FIN" not in html
    assert "/beasiswa/SCH-GRAB-2026" not in html
    tentative = {"period": {"registration_status": "Dibuka"},
                 "verification": {"status": "perlu_verifikasi"}}
    assert not filter_catalog_evals([tentative], reg_status="dibuka")
    assert filter_catalog_evals([tentative], reg_status="belum_terverifikasi") == [tentative]


def test_preview_does_not_skip_onboarding(tmp_path):
    c = _make_app(tmp_path).test_client()
    assert c.get("/?jelajahi=1").status_code == 200
    assert c.get("/").location == "/onboarding"
    assert c.post("/onboarding/lewati", data={"_csrf_token": "é"}).status_code == 403


def test_get_tanpa_cookie_tidak_membuat_baris(tmp_path):
    app = _make_app(tmp_path)
    for path in ("/", "/onboarding", "/pengetahuan", "/api/students", "/tidak-ada-404"):
        app.test_client().get(path)
    store = app.extensions["guest_store"]
    assert store.count() == 0
    c = app.test_client()
    sid = next(iter(c.get("/api/students").get_json()))
    assert store.count() == 0
    post_csrf(c, "/onboarding/lewati")
    assert store.count() == 1
    assert store.get(sid)["onboarding_done"]


def test_onboarding_lintas_worker_tanpa_kotak_perubahan(tmp_path):
    a = _make_app(tmp_path).test_client()
    b = _make_app(tmp_path).test_client()
    post_csrf(a, "/onboarding", {"semester": "5", "ipk": "3.8", "kampus": "ITS"})
    cookie = a.get_cookie("session").value
    b.set_cookie("session", cookie)
    html_b = b.get("/").data
    assert b'id="perubahan"' not in html_b
    assert b"Perubahan hasil setelah pembaruan terakhir" not in html_b
    assert b'id="perubahan"' not in a.get("/").data
    sid = next(iter(b.get("/api/students").get_json()))
    assert b.get("/api/students").get_json()[sid]["profile"]["kampus"] == "ITS"


def test_kembali_ke_milik_sendiri_dari_demo(tmp_path):
    c = _make_app(tmp_path, DEMO_MODE=True).test_client()
    post_csrf(c, "/onboarding/lewati")
    with c.session_transaction() as sess:
        sid = sess["guest_id"]
    post_csrf(c, "/mahasiswa", {"student_id": "profil-lengkap"})
    assert b'value="__mine__"' in c.get("/pengetahuan").data
    post_csrf(c, "/mahasiswa", {"student_id": "__mine__"})
    with c.session_transaction() as sess:
        assert sess["student_id"] == sid


def test_logo_onboarding_dan_reset_setelah_lewati(tmp_path):
    c = _make_app(tmp_path).test_client()
    html = c.get("/onboarding").data
    assert b'href="/onboarding" class="ss-brand-logo"' in html
    assert b'jelajahi=1' not in html
    post_csrf(c, "/onboarding/lewati")
    assert c.get("/?track=prestasi").status_code == 200
    assert c.get("/").status_code == 200
