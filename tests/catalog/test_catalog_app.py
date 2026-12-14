"""Pengujian rute web & UI fitur katalog."""
import re
import shutil

from beasiswa.app import create_app
from beasiswa.store import SEED_FILE
from conftest import post_csrf


def test_halaman_utama_dapat_dibuka(client):
    for path in ["/", "/onboarding", "/profil", "/pengetahuan", "/beasiswa/SCH-BCAF-2026",
                 "/beasiswa/SCH-SB-2025", "/beasiswa/SCH-BB-NON",
                 "/beasiswa/SCH-BI-2026", "/beasiswa/SCH-PTS-2026", "/?filter=ELIGIBLE"]:
        r = client.get(path)
        assert r.status_code == 200, path
    assert client.get("/beasiswa/TIDAK-ADA").status_code == 404


def test_api_evaluate(client):
    r = client.post("/api/evaluate", json={"scheme_id": "SCH-SB-2025",
                                           "profile": {"kampus": "ITS", "ipk": 3.15}})
    body = r.get_json()
    assert body["eligibility"]["status"] == "UNDETERMINED"
    assert next(c for c in body["criteria"] if c["id"] == "K-SB-06")["status"] == "PASS"
    assert client.get("/api/kb").get_json()["validation_errors"] == []


def test_api_evaluate_dengan_commitments_dan_documents(client):
    payload = {
        "scheme_id": "SCH-BB-FIN",
        "profile": {
            "kampus": "ITS", "jenjang": "S1", "status_aktif": True, "semester": 3,
            "ipk": 3.20, "wni": True, "tanggal_lahir": "2006-05-01",
            "aktif_organisasi": True, "belum_menikah": True, "bekerja_full_time": False,
            "menerima_beasiswa_lain": False,
        },
        "documents": {"DOK-REKOM-FINANSIAL": True, "DOK-ORGANISASI": True},
        "commitments": {"bersedia_program_pengembangan": True},
    }
    body = client.post("/api/evaluate", json=payload).get_json()
    assert body["eligibility"]["status"] == "ELIGIBLE"
    assert body["readiness"]["status"] == "READY"


def test_sorotan_katalog_memperhitungkan_syarat_yang_masih_kosong(demo_client):
    post_csrf(demo_client, "/mahasiswa", {"student_id": "contoh-proposal"})
    html = demo_client.get("/").get_data(as_text=True)
    spotlight = html.split('<div class="oy-spotlight">', 1)[1].split("</section>", 1)[0]
    assert "/beasiswa/SCH-BB-FIN" not in spotlight
    assert "Lengkapi " in spotlight
    assert "Semua data kelayakan wajib sudah terisi" not in spotlight

    post_csrf(demo_client, "/mahasiswa", {"student_id": "profil-lengkap"})
    html = demo_client.get("/").get_data(as_text=True)
    spotlight = html.split('<div class="oy-spotlight">', 1)[1].split("</section>", 1)[0]
    assert "/beasiswa/SCH-BB-FIN" in spotlight
    assert "/beasiswa/SCH-BB-NON" not in spotlight


def test_katalog_checklist_saat_komitmen_ditolak(client):
    post_csrf(client, "/profil", {
        "kampus": "ITS", "prodi": "IF", "jenjang": "S1", "status_aktif": "ya",
        "semester": "3", "ipk": "3.20", "wni": "ya", "tanggal_lahir": "2006-05-01",
        "aktif_organisasi": "ya", "belum_menikah": "ya", "bekerja_full_time": "tidak",
        "menerima_beasiswa_lain": "tidak",
        "doc_DOK-REKOM-FINANSIAL": "1", "doc_DOK-ORGANISASI": "1",
    })
    post_csrf(client, "/komitmen", {
        "scheme_id": "SCH-BB-FIN",
        "field": "bersedia_program_pengembangan",
        "value": "tidak",
    })
    html = client.get("/").get_data(as_text=True)
    match = re.search(
        r'<article class="oy-scheme-card"[^>]*>(?:(?!</article>).)*?/beasiswa/SCH-BB-FIN(?:(?!</article>).)*?</article>',
        html,
        re.DOTALL,
    )
    assert match is not None
    card = match.group(0)
    states = re.findall(r'class="ss-reg-row is-(\w+)"', card)
    assert states[0] == "fail"
    assert "program pengembangan" in card.split("</li>")[0].lower()
    assert "ss-reg-more" in card
    assert "oy-meter" not in card


def test_redesign_oyenza_tanpa_cdn_eksternal(client):
    for path in ["/", "/onboarding", "/profil", "/pengetahuan", "/beasiswa/SCH-BCAF-2026"]:
        html = client.get(path).get_data(as_text=True).lower()
        for forbidden in ("tailwindcss", "gstatic", "cdn.", "fonts.googleapis"):
            assert forbidden not in html, f"{forbidden} ditemukan pada {path}"


def test_tombol_profil_di_luar_kolom_konten(client):
    for path in ("/", "/beasiswa/SCH-BB-FIN", "/pengetahuan"):
        html = client.get(path).get_data(as_text=True)
        assert html.count('class="ss-account"') == 1
        assert html.count('class="ss-brand-logo"') == 1
        assert '/static/shared/assets/logo.png' in html
        assert re.search(
            r'<main class="oy-main">\s*<div class="ss-corner-bar">\s*'
            r'<a href="/" class="ss-brand-logo"[^>]*>.*?</a>\s*'
            r'<a href="/profil" class="ss-account"',
            html,
            re.DOTALL,
        )
    prof_html = client.get("/profil").get_data(as_text=True)
    assert 'class="ss-account"' not in prof_html
    assert 'class="ss-brand-logo"' in prof_html
    assert '/static/shared/assets/logo.png' in prof_html
    assert client.get("/static/logo.png").status_code == 200
    assert client.get("/static/shared/assets/logo.png").status_code == 200


def test_katalog_tanpa_sidebar_dan_modal_dialog_sheet(client):
    cat_html = client.get("/").get_data(as_text=True)
    assert 'id="sidebar"' not in cat_html
    assert 'class="oy-topbar"' not in cat_html
    assert 'class="ss-account"' in cat_html
    scheme_cards = re.findall(r'<article class="oy-scheme-card"', cat_html)
    assert len(scheme_cards) == 29
    assert '<dialog id="derivationSheet" class="oy-sheet"' in cat_html
    assert '<dialog id="quickFillDialog"' in cat_html
    assert '<dialog id="mobileFilterSheet"' in cat_html
    spotlight = re.search(r'<div class="oy-spotlight">.*?</div>\s*</div>\s*</section>', cat_html, re.DOTALL)
    assert spotlight is not None
    assert "Neo4j" not in spotlight.group(0)

    prof_html = client.get("/profil").get_data(as_text=True)
    assert 'class="ss-back"' in prof_html

    det_html = client.get("/beasiswa/SCH-BB-FIN").get_data(as_text=True)
    assert '<dialog id="rulesSheet" class="oy-sheet"' in det_html
    assert "Aturan &amp; jejak" in det_html
    assert 'class="ss-back"' in det_html


def test_katalog_lipatan_bawah_dan_label_verifikasi(tmp_path):
    students_file = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students_file)

    app_open = create_app({
        "TESTING": True, "DEMO_MODE": True, "STUDENTS_FILE": students_file,
        "GUEST_DB_PATH": tmp_path / "g1.sqlite3", "TODAY": "2026-05-20",
    })
    c = app_open.test_client()
    post_csrf(c, "/mahasiswa", {"student_id": "profil-lengkap"})

    html_all = c.get("/").get_data(as_text=True)
    assert re.search(r'<details[^>]*class="oy-collapsed-section"(?![^>]*\sopen(?:[\s>]|$))', html_all)
    bcaf = html_all.split('href="/beasiswa/SCH-BCAF-2026">')[-1].split("</article>")[0]
    assert "Pendaftaran sampai 21 Juni 2026" in bcaf
    assert "Daftar Sekarang" in bcaf
    assert "bcafinance.co.id" in bcaf
    assert "Jadwal belum terverifikasi" in html_all

    # Filter NOT_ELIGIBLE langsung menampilkan daftar skema tidak cocok
    html_no = c.get("/?filter=NOT_ELIGIBLE").get_data(as_text=True)
    assert 'id="activeSchemesGrid"' in html_no

    det_bcaf = c.get("/beasiswa/SCH-BCAF-2026").get_data(as_text=True)
    assert "Diverifikasi tanggal 13 Desember 2026" in det_bcaf
    det_bi = c.get("/beasiswa/SCH-BI-2026").get_data(as_text=True)
    assert "Diverifikasi tanggal 13 Desember 2026" in det_bi
    assert "Perlu verifikasi" in det_bi

    app_closed = create_app({
        "TESTING": True, "DEMO_MODE": True, "STUDENTS_FILE": students_file,
        "GUEST_DB_PATH": tmp_path / "g2.sqlite3", "TODAY": "2027-01-15",
    })
    c2 = app_closed.test_client()
    post_csrf(c2, "/mahasiswa", {"student_id": "profil-lengkap"})
    html_closed = c2.get("/").get_data(as_text=True)
    assert "Belum ada beasiswa aktif" in html_closed
    assert re.search(r'<details[^>]*class="oy-collapsed-section"[^>]*\sopen(?:[\s>]|$)', html_closed)


def test_semua_29_rute_detail_beasiswa_http_200(client):
    from beasiswa.kb import get_kb
    kb = get_kb()
    assert len(kb.schemes) == 29
    for sid in kb.schemes:
        resp = client.get(f"/beasiswa/{sid}")
        assert resp.status_code == 200, f"Gagal buka /beasiswa/{sid}: {resp.status_code}"
        body = resp.get_data(as_text=True)
        assert "Diverifikasi tanggal" in body, f"Label verifikasi hilang di /beasiswa/{sid}"


def test_brand_scholarsearch_dan_bebas_teks_demo(client):
    for path in ["/", "/onboarding", "/profil", "/pengetahuan", "/beasiswa/SCH-BCAF-2026"]:
        html = client.get(path).get_data(as_text=True)
        assert "ScholarSearch" in html
        assert "data:image/svg+xml" in html
        assert 'name="description"' in html
        assert "Sumber &amp; Cara Kerja" in html
        for forbidden in ("SBP Beasiswa", "target proposal", "(.env)"):
            assert forbidden not in html, f"{forbidden!r} masih muncul di {path}"

    pengetahuan = client.get("/pengetahuan").get_data(as_text=True)
    assert "≥ 50" not in pengetahuan.split("Detail Teknis", 1)[0]
    assert "Detail Teknis &amp; Audit Aturan" in pengetahuan
    assert "R-D1" in pengetahuan


def test_katalog_filter_sedang_dibuka_dan_kotak_cari(tmp_path):
    students_file = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students_file)
    app = create_app({
        "TESTING": True, "DEMO_MODE": True, "STUDENTS_FILE": students_file,
        "GUEST_DB_PATH": tmp_path / "g.sqlite3", "TODAY": "2026-05-20",
    })
    c = app.test_client()
    post_csrf(c, "/mahasiswa", {"student_id": "profil-lengkap"})

    html = c.get("/").get_data(as_text=True)
    assert 'id="catalogSearch"' in html
    assert "Data turunan profil" in html
    assert "sedang dibuka &amp; cocok" in html

    html_open = c.get("/?open=1").get_data(as_text=True)
    assert "SCH-BCAF-2026" in html_open
    assert "SCH-SB-2025" not in html_open.split('<div class="oy-grid-2"', 1)[1].split("</section>", 1)[0]


def test_detail_portal_resmi_dan_alternatif_lokal_tanpa_neo4j(demo_client):
    post_csrf(demo_client, "/mahasiswa", {"student_id": "ipk-315"})
    html = demo_client.get("/beasiswa/SCH-BCAF-2026").get_data(as_text=True)
    assert "Daftar di Portal Resmi ↗" in html
    assert 'target="_blank" rel="noopener"' in html
    assert "syarat utama penentu kelayakan" in html
    assert 'id="alternatifLokal"' in html
    alt_block = html.split('id="alternatifLokal"', 1)[1].split("</div>", 1)[0]
    assert "Alternatif untukmu" in alt_block
    assert "Neo4j" not in alt_block


def test_halaman_error_404_health_dan_redirect_aman(demo_client, client):
    rh = client.get("/health")
    assert rh.status_code == 200
    body = rh.get_json()
    assert body["status"] == "ok"
    assert body["programs"] == 25
    assert body["schemes"] == 29
    assert body["kb_valid"] is True

    r404 = client.get("/beasiswa/TIDAK-ADA")
    assert r404.status_code == 404
    html404 = r404.get_data(as_text=True)
    assert "ScholarSearch" in html404
    assert "Kembali ke Katalog" in html404

    for bad in ("https://evil.example/phish", "//evil.example/phish", "javascript:alert(1)"):
        rm = post_csrf(demo_client, "/mahasiswa", {"student_id": "profil-lengkap", "next": bad})
        assert rm.status_code == 302
        assert "evil.example" not in rm.location
        assert rm.location.endswith("/")

    rd = post_csrf(
        client,
        "/dokumen",
        {"document_id": "DOK-SKTM", "punya": "1"},
        headers={"Referer": "https://evil.example/steal"},
    )
    assert rd.status_code == 302
    assert "evil.example" not in rd.location
    assert rd.location.endswith("/profil#dokumen")


def test_create_app_membaca_secret_key_dari_dotenv(tmp_path, monkeypatch):
    from pathlib import Path
    import beasiswa.app as app_mod

    env_file = tmp_path / ".env"
    env_file.write_text('SECRET_KEY="kunci-uji-dotenv-123456"\n', encoding="utf-8")
    students_file = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students_file)

    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setattr(app_mod, "ROOT", tmp_path)
    (tmp_path / "frontend").symlink_to(Path(__file__).resolve().parents[2] / "frontend")

    app = create_app({
        "STUDENTS_FILE": students_file,
        "GUEST_DB_PATH": tmp_path / "g.sqlite3",
        "NEO4J": None,
    })
    assert app.config["SECRET_KEY"] == "kunci-uji-dotenv-123456"
