"""Pengujian rute web & UI fitur."""
import json
import re
import shutil

import pytest

from beasiswa.app import create_app
from beasiswa.store import SEED_FILE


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


def test_profil_tidak_merender_derived_strip_kosong(client):
    client.post("/mahasiswa", data={"student_id": "__new__"})
    client.post("/profil", data={"kampus": "LAINNYA", "menerima_beasiswa_lain": "tidak"})
    html = client.get("/profil").get_data(as_text=True)
    assert "derived-strip" not in html
    assert "Fakta diturunkan otomatis:" not in html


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
