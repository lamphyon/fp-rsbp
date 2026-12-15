"""Pengujian rute web & UI fitur profil (Guest Mode SQLite, dokumen, komitmen, isolasi)."""
import re
import shutil

import pytest

from beasiswa.app import create_app
from beasiswa.store import SEED_FILE
from conftest import post_csrf


def _current_sid(client) -> str:
    data = client.get("/api/students").get_json()
    assert len(data) == 1
    return next(iter(data))


def test_simpan_profil_menghitung_ulang_tanpa_kotak_perubahan(client):
    r = client.get("/beasiswa/SCH-BCAF-2026")
    assert "Belum dapat dipastikan" in r.get_data(as_text=True)
    form = {"kampus": "ITS", "jenjang": "S1", "status_aktif": "ya", "semester": "4", "ipk": "3.30",
            "ips_terakhir": "3.40", "wni": "ya", "aktif_organisasi": "ya",
            "bebas_pidana_napza": "ya", "menerima_beasiswa_lain": "tidak"}
    r = post_csrf(client, "/profil", form, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Perubahan hasil setelah pembaruan terakhir" not in html
    assert "oy-changes" not in html
    sid = _current_sid(client)
    evals = client.get(f"/api/students/{sid}/evaluations").get_json()
    bcaf = next(e for e in evals if e["scheme_id"] == "SCH-BCAF-2026")
    assert bcaf["eligibility"]["status"] == "ELIGIBLE"


def test_checklist_dokumen_di_profil(client):
    assert "Dokumen yang sudah kamu punya" in client.get("/profil").get_data(as_text=True)
    form = {"kampus": "ITS", "semester": "4", "doc_DOK-SKTM": "1", "doc_DOK-LISTRIK": "1"}
    post_csrf(client, "/profil", form)
    sid = _current_sid(client)
    st = client.get("/api/students").get_json()[sid]
    assert st["documents"] == {"DOK-SKTM": True, "DOK-LISTRIK": True}
    post_csrf(client, "/dokumen", {"document_id": "DOK-LISTRIK"})  # hapus centang
    st = client.get("/api/students").get_json()[sid]
    assert st["documents"] == {"DOK-SKTM": True}
    assert post_csrf(client, "/dokumen", {"document_id": "DOK-ASING"}).status_code == 400


def test_profil_dua_lapis_tanpa_komitmen(demo_client):
    post_csrf(demo_client, "/mahasiswa", {"student_id": "profil-lengkap"})
    html = demo_client.get("/profil").get_data(as_text=True)
    assert "Profil Inti" in html
    assert "Tambahan" in html
    assert "Dokumen" in html
    assert "Institut Teknologi Sepuluh Nopember" in html
    assert "Fakta diturunkan otomatis" in html
    assert 'name="bersedia_program_pengembangan"' not in html


def test_komitmen_di_halaman_detail_dan_terjaga_saat_simpan_profil(client):
    post_csrf(client, "/profil", {
        "kampus": "ITS", "jenjang": "S1", "status_aktif": "ya", "semester": "3",
        "ipk": "3.20", "wni": "ya", "tanggal_lahir": "2006-05-01",
        "aktif_organisasi": "ya", "belum_menikah": "ya", "bekerja_full_time": "tidak",
        "menerima_beasiswa_lain": "tidak",
    })
    sid = _current_sid(client)
    detail_html = client.get("/beasiswa/SCH-BB-FIN").get_data(as_text=True)
    assert "Komitmen khusus program" in detail_html
    assert 'name="scheme_id" value="SCH-BB-FIN"' in detail_html

    r = post_csrf(client, "/komitmen", {
        "scheme_id": "SCH-BB-FIN", "field": "bersedia_program_pengembangan", "value": "tidak",
    })
    assert r.status_code == 302 and r.location.endswith("/beasiswa/SCH-BB-FIN#komitmen")
    evals = client.get(f"/api/students/{sid}/evaluations").get_json()
    bb_fin = next(e for e in evals if e["scheme_id"] == "SCH-BB-FIN")
    assert bb_fin["eligibility"]["status"] == "NOT_ELIGIBLE"

    post_csrf(client, "/komitmen", {"field": "bersedia_program_pengembangan", "value": ""})
    evals = client.get(f"/api/students/{sid}/evaluations").get_json()
    bb_fin = next(e for e in evals if e["scheme_id"] == "SCH-BB-FIN")
    assert bb_fin["eligibility"]["status"] == "ELIGIBLE"
    assert bb_fin["readiness"]["status"] == "NEEDS_PREPARATION"

    post_csrf(client, "/komitmen", {"field": "bersedia_program_pengembangan", "value": "ya"})
    post_csrf(client, "/profil", {"kampus": "ITS", "jenjang": "S1", "semester": "3", "ipk": "3.20"})
    st = client.get("/api/students").get_json()[sid]
    assert st["commitments"] == {"bersedia_program_pengembangan": True}

    assert post_csrf(client, "/komitmen", {"field": "ipk", "value": "ya"}).status_code == 400


def test_komitmen_menolak_open_redirect_referer_eksternal(client):
    r1 = post_csrf(
        client,
        "/komitmen",
        {"scheme_id": "SCH-BB-FIN", "field": "bersedia_program_pengembangan", "value": "ya"},
        headers={"Referer": "https://evil.example/phish"},
    )
    assert r1.status_code == 302
    assert "evil.example" not in r1.location
    assert r1.location.endswith("/beasiswa/SCH-BB-FIN#komitmen")

    r2 = post_csrf(
        client,
        "/komitmen",
        {"field": "bersedia_program_pengembangan", "value": "ya"},
        headers={"Referer": "https://evil.example/phish"},
    )
    assert r2.status_code == 302
    assert "evil.example" not in r2.location
    assert r2.location.endswith("/")

    r3 = post_csrf(
        client,
        "/komitmen",
        {"scheme_id": "TIDAK-ADA", "field": "bersedia_program_pengembangan", "value": "ya"},
        headers={"Referer": "https://evil.example/phish"},
    )
    assert r3.status_code == 302
    assert "evil.example" not in r3.location
    assert r3.location.endswith("/")


@pytest.mark.parametrize(("stored", "expected"), [({}, True), ({"bersedia_program_pengembangan": False}, False)])
def test_simpan_profil_mempertahankan_komitmen_lama(client, stored, expected):
    field = "bersedia_program_pengembangan"
    sid = _current_sid(client)
    gs = client.application.extensions["guest_store"]
    student = gs.get(sid)
    student["profile"][field] = "ya"
    student["commitments"] = stored
    gs.save(sid, student)

    response = post_csrf(client, "/profil", {"kampus": "ITS", "penghasilan_ortu": "3550000", field: "tidak"})
    assert response.status_code == 302
    saved = gs.get(sid)
    assert field not in saved["profile"]
    assert saved["profile"]["penghasilan_ortu"] == 3550000
    assert saved["commitments"][field] is expected
    selected = "ya" if expected else "tidak"
    detail = client.get("/beasiswa/SCH-BB-FIN").get_data(as_text=True)
    assert f'name="value" value="{selected}" class="active"' in detail
    profile = client.get("/profil").get_data(as_text=True)
    assert re.search(r'<input type="number" step="1"[^>]*name="penghasilan_ortu"[^>]*value="3550000"', profile)


def test_profil_tidak_merender_derived_strip_kosong(client):
    post_csrf(client, "/profil", {"kampus": "LAINNYA", "menerima_beasiswa_lain": "tidak"})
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
            resp = post_csrf(client, "/komitmen", {
                "scheme_id": sid,
                "field": field,
                "value": "ya",
            })
            assert resp.status_code == 302, f"POST /komitmen gagal untuk {sid}/{crit['id']} ({field}): {resp.status_code}"
            assert resp.location.endswith(f"/beasiswa/{sid}#komitmen")
            checked += 1
    assert checked >= 6


def test_onboarding_dan_pembaruan_tidak_menampilkan_kotak_perubahan(tmp_path):
    students_file = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students_file)
    app = create_app({
        "TESTING": True,
        "STUDENTS_FILE": students_file,
        "GUEST_DB_PATH": tmp_path / "guests.sqlite3",
        "TODAY": "2026-05-20",
    })
    client_a = app.test_client()
    client_b = app.test_client()

    r_onb = post_csrf(
        client_a,
        "/onboarding",
        {"kampus": "ITS", "jenjang": "S1", "semester": "4", "ipk": "3.50", "status_aktif": "ya"},
        follow_redirects=True,
    )
    html_onb = r_onb.get_data(as_text=True)
    assert "Perubahan hasil setelah pembaruan terakhir" not in html_onb
    assert "oy-changes" not in html_onb

    post_csrf(client_b, "/onboarding/lewati")
    r = post_csrf(client_a, "/profil", {"kampus": "ITS", "ipk": "2.50", "semester": "4"})
    assert r.status_code == 302

    html_b = client_b.get("/").get_data(as_text=True)
    assert "Perubahan hasil setelah pembaruan terakhir" not in html_b

    html_a = client_a.get("/").get_data(as_text=True)
    assert "Perubahan hasil setelah pembaruan terakhir" not in html_a
    assert "oy-changes" not in html_a


def test_reset_dan_hapus_profil_serta_tolak_hapus_demo(client, demo_client):
    post_csrf(demo_client, "/mahasiswa", {"student_id": "profil-lengkap"})
    assert post_csrf(demo_client, "/profil/reset").status_code == 400
    assert post_csrf(demo_client, "/profil/hapus").status_code == 400
    html_demo = demo_client.get("/profil").get_data(as_text=True)
    assert "Reset isian" not in html_demo
    assert "Hapus Data Saya" not in html_demo

    html_user = client.get("/profil").get_data(as_text=True)
    assert "Reset isian" in html_user
    assert "Hapus Data Saya" in html_user
    form = html_user.split('id="profileForm"', 1)[1].split('</form>', 1)[0]
    first_submit = re.search(r'<button type="submit"[^>]*>(.*?)</button>', form)
    assert first_submit and "Simpan" in first_submit.group(1)
    assert "formaction" not in first_submit.group(0)

    sid = _current_sid(client)
    post_csrf(client, "/profil", {"kampus": "ITS", "semester": "4", "ipk": "3.50"})
    assert client.get("/api/students").get_json()[sid]["profile"].get("kampus") == "ITS"

    r_reset = post_csrf(client, "/profil/reset")
    assert r_reset.status_code == 302 and r_reset.location.endswith("/profil")
    st_reset = client.get("/api/students").get_json()[sid]
    assert st_reset["profile"] == {} and st_reset["documents"] == {} and st_reset["commitments"] == {}

    r_del = post_csrf(client, "/profil/hapus")
    assert r_del.status_code == 302 and r_del.location.endswith("/onboarding")
    assert client.application.extensions["guest_store"].get(sid) is None


def test_profil_progres_inti_dan_ringkasan_dokumen(demo_client):
    from html.parser import HTMLParser

    post_csrf(demo_client, "/mahasiswa", {"student_id": "profil-lengkap"})
    html = demo_client.get("/profil").get_data(as_text=True)
    assert "data inti terisi" in html
    assert "Informasi Tambahan &amp; Afirmasi" in html
    assert "Override Manual" not in html
    assert '<details class="oy-inline-more"' in html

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
