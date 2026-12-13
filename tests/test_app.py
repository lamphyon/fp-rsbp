"""Uji aplikasi web Flask dan API."""
import json
import re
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
    for path in ["/", "/profil", "/pengetahuan", "/beasiswa/SCH-BCAF-2026",
                 "/beasiswa/SCH-SB-2025", "/beasiswa/SCH-BB-NON",
                 "/beasiswa/SCH-BI-2026", "/beasiswa/SCH-PTS-2026", "/?filter=ELIGIBLE"]:
        r = client.get(path)
        assert r.status_code == 200, path
    assert client.get("/beasiswa/TIDAK-ADA").status_code == 404


def test_simpan_profil_menghitung_ulang_dan_menampilkan_perubahan(client):
    client.post("/mahasiswa", data={"student_id": "contoh-proposal"})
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


def test_checklist_dokumen_di_profil(client):
    client.post("/mahasiswa", data={"student_id": "contoh-proposal"})
    assert "Dokumen yang sudah kamu punya" in client.get("/profil").get_data(as_text=True)
    form = {"kampus": "ITS", "semester": "4", "doc_DOK-SKTM": "1", "doc_DOK-LISTRIK": "1"}
    client.post("/profil", data=form)
    st = client.get("/api/students").get_json()["contoh-proposal"]
    assert st["documents"] == {"DOK-SKTM": True, "DOK-LISTRIK": True}
    client.post("/dokumen", data={"document_id": "DOK-LISTRIK"})            # hapus centang
    st = client.get("/api/students").get_json()["contoh-proposal"]
    assert st["documents"] == {"DOK-SKTM": True}
    assert client.post("/dokumen", data={"document_id": "DOK-ASING"}).status_code == 400


def test_api_evaluate(client):
    r = client.post("/api/evaluate", json={"scheme_id": "SCH-SB-2025",
                                           "profile": {"kampus": "ITS", "ipk": 3.15}})
    body = r.get_json()
    assert body["eligibility"]["status"] == "UNDETERMINED"
    assert next(c for c in body["criteria"] if c["id"] == "K-SB-06")["status"] == "PASS"
    assert client.get("/api/kb").get_json()["validation_errors"] == []


def test_buat_profil_baru_dari_dropdown(client):
    r = client.post("/mahasiswa", data={"student_id": "__new__"})
    assert r.status_code == 302 and r.location.endswith("/profil")
    assert "mahasiswa-baru" in client.get("/api/students").get_json()
    assert client.get("/mahasiswa").status_code == 405   # halaman daftar mahasiswa sudah dihapus


def test_profil_dua_lapis_tanpa_komitmen(client):
    client.post("/mahasiswa", data={"student_id": "profil-lengkap"})
    html = client.get("/profil").get_data(as_text=True)
    assert "Profil Inti" in html
    assert "Tambahan" in html
    assert "Dokumen" in html
    assert "Institut Teknologi Sepuluh Nopember" in html
    assert "Fakta diturunkan otomatis" in html
    assert 'name="bersedia_program_pengembangan"' not in html


def test_komitmen_di_halaman_detail_dan_terjaga_saat_simpan_profil(client):
    client.post("/mahasiswa", data={"student_id": "semester-3-prestasi"})
    detail_html = client.get("/beasiswa/SCH-BB-FIN").get_data(as_text=True)
    assert "Komitmen khusus program" in detail_html
    assert 'name="scheme_id" value="SCH-BB-FIN"' in detail_html

    # Pilih Tidak bersedia -> NOT_ELIGIBLE
    r = client.post("/komitmen", data={"scheme_id": "SCH-BB-FIN",
                                       "field": "bersedia_program_pengembangan", "value": "tidak"})
    assert r.status_code == 302 and r.location.endswith("/beasiswa/SCH-BB-FIN#komitmen")
    evals = client.get("/api/students/semester-3-prestasi/evaluations").get_json()
    bb_fin = next(e for e in evals if e["scheme_id"] == "SCH-BB-FIN")
    assert bb_fin["eligibility"]["status"] == "NOT_ELIGIBLE"

    # Reset ke belum diputuskan -> ELIGIBLE + NEEDS_PREPARATION
    client.post("/komitmen", data={"field": "bersedia_program_pengembangan", "value": ""})
    evals = client.get("/api/students/semester-3-prestasi/evaluations").get_json()
    bb_fin = next(e for e in evals if e["scheme_id"] == "SCH-BB-FIN")
    assert bb_fin["eligibility"]["status"] == "ELIGIBLE"
    assert bb_fin["readiness"]["status"] == "NEEDS_PREPARATION"

    # Set Ya, lalu simpan /profil -> komitmen tidak tertimpa
    client.post("/komitmen", data={"field": "bersedia_program_pengembangan", "value": "ya"})
    client.post("/profil", data={"kampus": "ITS", "jenjang": "S1", "semester": "3", "ipk": "3.20"})
    st = client.get("/api/students").get_json()["semester-3-prestasi"]
    assert st["commitments"] == {"bersedia_program_pengembangan": True}

    # Field bukan tier program ditolak 400
    assert client.post("/komitmen", data={"field": "ipk", "value": "ya"}).status_code == 400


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


def test_komitmen_menolak_open_redirect_referer_eksternal(client):
    client.post("/mahasiswa", data={"student_id": "semester-3-prestasi"})
    # Dengan scheme_id valid: tetap redirect internal ke detail#komitmen, bukan host eksternal
    r1 = client.post(
        "/komitmen",
        data={"scheme_id": "SCH-BB-FIN", "field": "bersedia_program_pengembangan", "value": "ya"},
        headers={"Referer": "https://evil.example/phish"},
    )
    assert r1.status_code == 302
    assert "evil.example" not in r1.location
    assert r1.location.endswith("/beasiswa/SCH-BB-FIN#komitmen")

    # Tanpa scheme_id atau scheme_id tidak dikenal: fallback ke katalog (/), bukan host eksternal
    r2 = client.post(
        "/komitmen",
        data={"field": "bersedia_program_pengembangan", "value": "ya"},
        headers={"Referer": "https://evil.example/phish"},
    )
    assert r2.status_code == 302
    assert "evil.example" not in r2.location
    assert r2.location.endswith("/")

    r3 = client.post(
        "/komitmen",
        data={"scheme_id": "TIDAK-ADA", "field": "bersedia_program_pengembangan", "value": "ya"},
        headers={"Referer": "https://evil.example/phish"},
    )
    assert r3.status_code == 302
    assert "evil.example" not in r3.location
    assert r3.location.endswith("/")


def test_komitmen_format_lama_di_profile_sinkron_dan_bisa_direset(tmp_path):
    students_file = tmp_path / "students.json"
    data = json.loads(SEED_FILE.read_text())
    legacy = json.loads(json.dumps(data["students"]["semester-3-prestasi"]))
    legacy["name"] = "Profil Format Lama"
    legacy["profile"]["bersedia_program_pengembangan"] = True
    legacy.pop("commitments", None)
    data["students"]["profil-lama"] = legacy
    students_file.write_text(json.dumps(data))

    app = create_app({"TESTING": True, "STUDENTS_FILE": students_file, "TODAY": "2026-11-27"})
    c = app.test_client()
    c.post("/mahasiswa", data={"student_id": "profil-lama"})

    html_before = c.get("/beasiswa/SCH-BB-FIN").get_data(as_text=True)
    assert 'name="value" value="ya" class="active"' in html_before
    assert 'name="value" value="" class="active"' not in html_before

    # Reset ke Belum diputuskan via POST /komitmen (value="")
    r = c.post("/komitmen", data={"scheme_id": "SCH-BB-FIN",
                                  "field": "bersedia_program_pengembangan", "value": ""})
    assert r.status_code == 302 and r.location.endswith("/beasiswa/SCH-BB-FIN#komitmen")

    st = c.get("/api/students").get_json()["profil-lama"]
    assert "bersedia_program_pengembangan" not in st.get("profile", {})
    assert "bersedia_program_pengembangan" not in st.get("commitments", {})

    evals = c.get("/api/students/profil-lama/evaluations").get_json()
    bb_fin = next(e for e in evals if e["scheme_id"] == "SCH-BB-FIN")
    k_bb_10 = next(x for x in bb_fin["criteria"] if x["id"] == "K-BB-10")
    assert k_bb_10["status"] == "UNKNOWN"
    assert bb_fin["eligibility"]["status"] == "ELIGIBLE"
    assert bb_fin["readiness"]["status"] == "NEEDS_PREPARATION"

    html_after = c.get("/beasiswa/SCH-BB-FIN").get_data(as_text=True)
    assert 'name="value" value="" class="active"' in html_after
    assert 'name="value" value="ya" class="active"' not in html_after


@pytest.mark.parametrize(("stored", "expected"), [({}, True), ({"bersedia_program_pengembangan": False}, False)])
def test_simpan_profil_mempertahankan_komitmen_lama(client, stored, expected):
    field = "bersedia_program_pengembangan"
    sid = "semester-3-prestasi"
    store = client.application.extensions["store"]
    student = store.get(sid)
    student["profile"][field] = "ya"
    student["commitments"] = stored
    store.save(sid, student)
    client.post("/mahasiswa", data={"student_id": sid})

    response = client.post("/profil", data={"kampus": "ITS", "penghasilan_ortu": "3550000", field: "tidak"})

    assert response.status_code == 302
    saved = store.get(sid)
    assert field not in saved["profile"]
    assert saved["profile"]["penghasilan_ortu"] == 3550000
    assert saved["commitments"][field] is expected
    selected = "ya" if expected else "tidak"
    detail = client.get("/beasiswa/SCH-BB-FIN").get_data(as_text=True)
    assert f'name="value" value="{selected}" class="active"' in detail
    profile = client.get("/profil").get_data(as_text=True)
    assert re.search(r'<input type="number" step="1"[^>]*name="penghasilan_ortu"[^>]*value="3550000"', profile)


def test_sorotan_katalog_memperhitungkan_syarat_yang_masih_kosong(client):
    client.post("/mahasiswa", data={"student_id": "contoh-proposal"})
    html = client.get("/").get_data(as_text=True)
    spotlight = html.split('<div class="oy-spotlight">', 1)[1].split("</section>", 1)[0]
    assert "/beasiswa/SCH-BB-FIN" not in spotlight
    assert "Lengkapi " in spotlight
    assert "Semua data kelayakan wajib sudah terisi" not in spotlight

    client.post("/mahasiswa", data={"student_id": "profil-lengkap"})
    html = client.get("/").get_data(as_text=True)
    spotlight = html.split('<div class="oy-spotlight">', 1)[1].split("</section>", 1)[0]
    assert "/beasiswa/SCH-BB-FIN" in spotlight
    assert "/beasiswa/SCH-BB-NON" not in spotlight


def test_katalog_progress_bar_tidak_melebihi_100_saat_komitmen_ditolak(client):
    client.post("/mahasiswa", data={"student_id": "semester-3-prestasi"})
    client.post("/komitmen", data={"scheme_id": "SCH-BB-FIN",
                                   "field": "bersedia_program_pengembangan", "value": "tidak"})
    html = client.get("/").get_data(as_text=True)
    match = re.search(
        r'<article class="oy-scheme-card"[^>]*>(?:(?!</article>).)*?/beasiswa/SCH-BB-FIN(?:(?!</article>).)*?</article>',
        html,
        re.DOTALL,
    )
    assert match is not None
    card = match.group(0)
    widths = [float(w) for w in re.findall(r'class="m-(?:pass|fail|unknown)" style="width:\s*([0-9.]+)%"', card)]
    assert len(widths) == 3
    assert sum(widths) <= 100.0
    assert "<b>10</b> terpenuhi" in card
    assert "<b>0</b> gagal" in card
    assert "dari 10 syarat utama" in card
    assert "<b>Gagal:</b>" in card
    assert "program pengembangan" in card.lower()


def test_profil_tidak_merender_derived_strip_kosong(client):
    client.post("/mahasiswa", data={"student_id": "__new__"})
    client.post("/profil", data={"kampus": "LAINNYA", "menerima_beasiswa_lain": "tidak"})
    html = client.get("/profil").get_data(as_text=True)
    assert "derived-strip" not in html
    assert "Fakta diturunkan otomatis:" not in html


def test_redesign_oyenza_tanpa_cdn_eksternal(client):
    for path in ["/", "/profil", "/pengetahuan", "/beasiswa/SCH-BCAF-2026"]:
        html = client.get(path).get_data(as_text=True).lower()
        for forbidden in ("tailwindcss", "gstatic", "cdn.", "fonts.googleapis"):
            assert forbidden not in html, f"{forbidden} ditemukan pada {path}"


def test_profil_tiga_tab_dalam_satu_form(client):
    html = client.get("/profil").get_data(as_text=True)
    form_match = re.search(r'<form method="post" id="profileForm".*?</form>', html, re.DOTALL)
    assert form_match is not None
    form_html = form_match.group(0)
    assert 'id="tab-core"' in form_html
    assert 'id="tab-additional"' in form_html
    assert 'id="tab-docs"' in form_html
    assert 'name="kampus"' in form_html
    assert 'name="desil_dtks"' in form_html
    assert 'name="doc_DOK-SKTM"' in form_html


def test_tombol_profil_di_luar_kolom_konten(client):
    for path in ("/", "/beasiswa/SCH-BB-FIN", "/pengetahuan"):
        html = client.get(path).get_data(as_text=True)
        assert html.count('class="ss-account"') == 1
        assert html.count('class="ss-brand-logo"') == 1
        assert '/static/logo.png' in html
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
    assert '/static/logo.png' in prof_html
    assert client.get("/static/logo.png").status_code == 200


def test_katalog_tanpa_sidebar_dan_modal_dialog_sheet(client):
    cat_html = client.get("/").get_data(as_text=True)
    # Sidebar dan navbar atas sudah dihapus sesuai desain ScholarSearch tanpa navbar
    assert 'id="sidebar"' not in cat_html
    assert 'class="oy-topbar"' not in cat_html
    assert 'class="ss-account"' in cat_html
    scheme_cards = re.findall(r'<article class="oy-scheme-card"', cat_html)
    assert len(scheme_cards) == 29
    assert '<dialog id="derivationSheet" class="oy-sheet"' in cat_html
    # Saat Neo4j mati (TESTING=True), kartu sorotan lokal tidak boleh mengklaim label Neo4j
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

    # Saat 2026-05-20: BCA Finance Peduli 2026 sedang dibuka (aktif), sisanya ditutup/tidak cocok
    app_open = create_app({"TESTING": True, "STUDENTS_FILE": students_file, "TODAY": "2026-05-20"})
    c = app_open.test_client()
    c.post("/mahasiswa", data={"student_id": "profil-lengkap"})

    html_all = c.get("/").get_data(as_text=True)
    assert re.search(r'<details[^>]*class="oy-collapsed-section"(?![^>]*\sopen(?:[\s>]|$))', html_all)
    assert "Diverifikasi 13 Desember 2026" in html_all
    assert "Dibuka · Tutup 32 hari lagi" in html_all

    # Filter NOT_ELIGIBLE: lipatan bawah harus terbuka
    html_no = c.get("/?filter=NOT_ELIGIBLE").get_data(as_text=True)
    assert re.search(r'<details[^>]*class="oy-collapsed-section"[^>]*\sopen(?:[\s>]|$)', html_no)

    # Halaman detail menampilkan label Diverifikasi tanggal X
    det_bcaf = c.get("/beasiswa/SCH-BCAF-2026").get_data(as_text=True)
    assert "Diverifikasi tanggal 13 Desember 2026" in det_bcaf
    det_bi = c.get("/beasiswa/SCH-BI-2026").get_data(as_text=True)
    assert "Diverifikasi tanggal 13 Desember 2026" in det_bi
    assert "Perlu verifikasi" in det_bi

    # Saat 2027-01-15: semua skema 2026 sudah ditutup -> pesan ramah + lipatan terbuka otomatis
    app_closed = create_app({"TESTING": True, "STUDENTS_FILE": students_file, "TODAY": "2027-01-15"})
    c2 = app_closed.test_client()
    c2.post("/mahasiswa", data={"student_id": "profil-lengkap"})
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


def test_post_komitmen_semua_kriteria_commitment_di_kb_tidak_400(client):
    from beasiswa.kb import get_kb
    kb = get_kb()
    checked = 0
    for sid, scheme in kb.schemes.items():
        for crit in scheme.criteria:
            if crit.get("gate") != "commitment":
                continue
            field = crit.get("field")
            assert field, crit["id"]
            resp = client.post("/komitmen", data={
                "scheme_id": sid,
                "field": field,
                "value": "ya",
            })
            assert resp.status_code == 302, f"POST /komitmen gagal untuk {sid}/{crit['id']} ({field}): {resp.status_code}"
            assert resp.location.endswith(f"/beasiswa/{sid}#komitmen")
            checked += 1
    assert checked >= 6


def test_isolasi_recent_changes_antar_sesi_profil_sama(tmp_path):
    students_file = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students_file)
    app = create_app({"TESTING": True, "STUDENTS_FILE": students_file, "TODAY": "2026-05-20"})
    client_a = app.test_client()
    client_b = app.test_client()

    # Kedua sesi memilih profil yang sama
    client_a.post("/mahasiswa", data={"student_id": "profil-lengkap"})
    client_b.post("/mahasiswa", data={"student_id": "profil-lengkap"})

    # Sesi A mengubah profil (mengubah IPK agar ada diff evaluasi)
    r = client_a.post("/profil", data={"kampus": "ITS", "ipk": "2.50", "semester": "4"})
    assert r.status_code == 302

    # Sesi B membuka katalog lebih dulu: tidak boleh mengambil/melihat changes milik sesi A
    html_b = client_b.get("/").get_data(as_text=True)
    assert "Perubahan hasil setelah pembaruan terakhir" not in html_b

    # Sesi A tetap melihat changes miliknya sendiri saat redirect ke katalog
    html_a = client_a.get("/").get_data(as_text=True)
    assert "Perubahan hasil setelah pembaruan terakhir" in html_a


def test_brand_scholarsearch_dan_bebas_teks_demo(client):
    for path in ["/", "/profil", "/pengetahuan", "/beasiswa/SCH-BCAF-2026"]:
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


def test_onboarding_pengunjung_baru_dan_profil_baru_tanpa_paksa_its(client):
    # Pengunjung baru mendapat profil kosong + kartu onboarding
    html = client.get("/").get_data(as_text=True)
    assert "Cek kelayakanmu di 29 skema beasiswa S1" in html
    assert "Isi Profil Sekarang" in html
    assert "Coba Profil Contoh" in html
    assert 'label="Profil Saya"' in html
    assert 'label="Simulasi Profil Contoh"' in html

    # Pindah ke profil contoh menampilkan pita simulasi
    client.post("/mahasiswa", data={"student_id": "profil-lengkap"})
    demo_html = client.get("/").get_data(as_text=True)
    assert "Sedang melihat simulasi profil contoh" in demo_html
    assert "Buat / Gunakan Profil Saya" in demo_html

    # Buat profil baru tidak memaksa kampus ITS
    r = client.post("/mahasiswa", data={"student_id": "__new__"})
    assert r.status_code == 302 and r.location.endswith("/profil")
    new_st = client.get("/api/students").get_json()["mahasiswa-baru"]
    assert new_st["profile"] == {}


def test_reset_dan_hapus_profil_serta_tolak_hapus_demo(client):
    # Profil contoh tidak boleh direset atau dihapus (HTTP 400), data tetap utuh, tombol disembunyikan
    client.post("/mahasiswa", data={"student_id": "profil-lengkap"})
    demo_before = client.get("/api/students").get_json()["profil-lengkap"]
    assert len(demo_before["profile"]) > 0

    assert client.post("/profil/reset").status_code == 400
    demo_after = client.get("/api/students").get_json()["profil-lengkap"]
    assert demo_after == demo_before

    html_demo = client.get("/profil").get_data(as_text=True)
    assert "Reset isian" not in html_demo
    assert "Hapus profil" not in html_demo

    assert client.post("/profil/hapus").status_code == 400

    # Buat profil baru, cek tombol tampil, isi, reset, lalu hapus
    client.post("/mahasiswa", data={"student_id": "__new__"})
    html_user = client.get("/profil").get_data(as_text=True)
    assert "Reset isian" in html_user
    assert "Hapus profil" in html_user
    form = html_user.split('id="profileForm"', 1)[1].split('</form>', 1)[0]
    # Enter di kolom profil harus memilih Simpan, bukan Reset atau Hapus.
    first_submit = re.search(r'<button type="submit"[^>]*>(.*?)</button>', form)
    assert first_submit and "Simpan" in first_submit.group(1)
    assert "formaction" not in first_submit.group(0)

    client.post("/profil", data={"kampus": "ITS", "semester": "4", "ipk": "3.50"})
    st_filled = client.get("/api/students").get_json()["mahasiswa-baru"]
    assert st_filled["profile"].get("kampus") == "ITS"

    r_reset = client.post("/profil/reset")
    assert r_reset.status_code == 302 and r_reset.location.endswith("/profil")
    st_reset = client.get("/api/students").get_json()["mahasiswa-baru"]
    assert st_reset["profile"] == {} and st_reset["documents"] == {} and st_reset["commitments"] == {}

    r_del = client.post("/profil/hapus")
    assert r_del.status_code == 302 and r_del.location.endswith("/")
    assert "mahasiswa-baru" not in client.get("/api/students").get_json()


def test_katalog_filter_sedang_dibuka_dan_kotak_cari(tmp_path):
    students_file = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students_file)
    app = create_app({"TESTING": True, "STUDENTS_FILE": students_file, "TODAY": "2026-05-20"})
    c = app.test_client()
    c.post("/mahasiswa", data={"student_id": "profil-lengkap"})

    html = c.get("/").get_data(as_text=True)
    assert 'id="catalogSearch"' in html
    assert "Data turunan profil" in html
    assert "sedang dibuka &amp; cocok" in html

    html_open = c.get("/?open=1").get_data(as_text=True)
    assert "SCH-BCAF-2026" in html_open
    assert "SCH-SB-2025" not in html_open.split('<div class="oy-grid-2"', 1)[1].split("</section>", 1)[0]


def test_detail_portal_resmi_dan_alternatif_lokal_tanpa_neo4j(client):
    client.post("/mahasiswa", data={"student_id": "ipk-315"})
    html = client.get("/beasiswa/SCH-BCAF-2026").get_data(as_text=True)
    assert "Daftar di Portal Resmi ↗" in html
    assert 'target="_blank" rel="noopener"' in html
    assert "syarat utama penentu kelayakan" in html
    assert 'id="alternatifLokal"' in html
    alt_block = html.split('id="alternatifLokal"', 1)[1].split("</div>", 1)[0]
    assert "Alternatif untukmu" in alt_block
    assert "Neo4j" not in alt_block


def test_profil_progres_inti_dan_ringkasan_dokumen(client):
    from html.parser import HTMLParser

    client.post("/mahasiswa", data={"student_id": "profil-lengkap"})
    html = client.get("/profil").get_data(as_text=True)
    assert "data inti terisi" in html
    assert "Informasi Tambahan &amp; Afirmasi" in html
    assert "Override Manual" not in html
    assert '<details class="oy-inline-more"' in html

    # Pastikan <details class="oy-inline-more"> tidak bersarang di dalam <label>
    class _LabelDetailsChecker(HTMLParser):
        def __init__(self):
            super().__init__()
            self.label_depth = 0
            self.inline_more_count = 0
            self.nested_in_label = 0

        def handle_starttag(self, tag, attrs):
            if tag == "label":
                self.label_depth += 1
            elif tag == "details":
                cls = dict(attrs).get("class", "").split()
                if "oy-inline-more" in cls:
                    self.inline_more_count += 1
                    if self.label_depth > 0:
                        self.nested_in_label += 1

        def handle_endtag(self, tag):
            if tag == "label" and self.label_depth > 0:
                self.label_depth -= 1

    checker = _LabelDetailsChecker()
    checker.feed(html)
    assert checker.inline_more_count > 0
    assert checker.nested_in_label == 0


def test_halaman_error_404_health_dan_redirect_aman(client):
    # GET /health
    rh = client.get("/health")
    assert rh.status_code == 200
    body = rh.get_json()
    assert body["status"] == "ok"
    assert body["programs"] == 25
    assert body["schemes"] == 29
    assert body["kb_valid"] is True

    # 404 page bergaya ScholarSearch
    r404 = client.get("/beasiswa/TIDAK-ADA")
    assert r404.status_code == 404
    html404 = r404.get_data(as_text=True)
    assert "ScholarSearch" in html404
    assert "Kembali ke Katalog" in html404

    # Anti open-redirect di POST /mahasiswa dan POST /dokumen
    for bad in ("https://evil.example/phish", "//evil.example/phish", "javascript:alert(1)"):
        rm = client.post("/mahasiswa", data={"student_id": "profil-lengkap", "next": bad})
        assert rm.status_code == 302
        assert "evil.example" not in rm.location
        assert rm.location.endswith("/")

    rd = client.post(
        "/dokumen",
        data={"document_id": "DOK-SKTM", "punya": "1"},
        headers={"Referer": "https://evil.example/steal"},
    )
    assert rd.status_code == 302
    assert "evil.example" not in rd.location
    assert rd.location.endswith("/profil#dokumen")


def test_create_app_membaca_secret_key_dari_dotenv(tmp_path, monkeypatch):
    from pathlib import Path
    import beasiswa.app as app_mod

    env_file = tmp_path / ".env"
    env_file.write_text('SECRET_KEY="kunci-uji-dotenv"\n', encoding="utf-8")
    students_file = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students_file)

    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setattr(app_mod, "ROOT", tmp_path)
    # Buat symlink templates/static agar create_app tetap menemukan folder asli
    (tmp_path / "templates").symlink_to(Path(__file__).resolve().parents[1] / "templates")
    (tmp_path / "static").symlink_to(Path(__file__).resolve().parents[1] / "static")

    app = create_app({"STUDENTS_FILE": students_file, "NEO4J": None})
    assert app.config["SECRET_KEY"] == "kunci-uji-dotenv"
