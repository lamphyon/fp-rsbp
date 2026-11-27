"""12 kasus uji dari Rencana Validasi proposal (Bagian 6).

Pada uji yang mengubah satu kondisi, kriteria lain diasumsikan terpenuhi:
setiap kasus berangkat dari profil dasar yang memenuhi seluruh kriteria
BCA Finance Peduli 2026 (PTN) lalu mengubah satu fakta.
"""
from datetime import date

import pytest

from beasiswa.engine import (AVAILABLE, COMPLETE, ELIGIBLE, FAIL, MISSING, NOT_ELIGIBLE, PASS,
                             UNDETERMINED, UNKNOWN, evaluate_scheme)
from beasiswa.kb import get_kb

KB = get_kb()
TODAY = date(2026, 11, 27)
BCAF, SB, BB_FIN = "SCH-BCAF-2026", "SCH-SB-2025", "SCH-BB-FIN"

BASE = {
    "kampus": "ITS", "jenjang": "S1", "status_aktif": True, "semester": 4,
    "ipk": 3.50, "ips_terakhir": 3.50, "wni": True, "aktif_organisasi": True,
    "bebas_pidana_napza": True, "menerima_beasiswa_lain": False,
    "tanggal_lahir": "2006-05-01", "belum_menikah": True, "bekerja_full_time": False,
    "bersedia_program_pengembangan": True,
}
ALL_DOCS = {d: {"available": True} for d in KB.documents}


def run(scheme_id, documents=None, **changes):
    profile = {**BASE, **changes, "documents": documents or {}}
    profile = {k: v for k, v in profile.items() if v is not None or k == "documents"}
    return evaluate_scheme(KB.schemes[scheme_id], profile, KB, TODAY)


def crit(ev, cid):
    return next(c for c in ev["criteria"] if c["id"] == cid)


def test_01_semua_kriteria_dan_dokumen_lengkap():
    ev = run(BCAF, documents=ALL_DOCS)
    assert ev["eligibility"]["status"] == ELIGIBLE
    assert ev["documents"]["status"] == COMPLETE


def test_02_ipk_tepat_pada_ambang_minimum():
    ev = run(BCAF, ipk=3.30)
    assert crit(ev, "K-BCAF-04")["status"] == PASS
    assert ev["eligibility"]["status"] == ELIGIBLE


def test_03_ipk_001_di_bawah_ambang():
    ev = run(BCAF, ipk=3.29)
    c = crit(ev, "K-BCAF-04")
    assert c["status"] == FAIL
    assert "3,30" in c["message"] and "3,29" in c["message"]   # ambang ditampilkan
    assert ev["eligibility"]["status"] == NOT_ELIGIBLE


def test_04_semester_tepat_batas_bawah():
    assert crit(run(BCAF, semester=4), "K-BCAF-03")["status"] == PASS


def test_05_semester_tepat_batas_atas():
    assert crit(run(BCAF, semester=6), "K-BCAF-03")["status"] == PASS


def test_06_semester_melewati_batas_atas():
    ev = run(BCAF, semester=7)
    assert crit(ev, "K-BCAF-03")["status"] == FAIL
    assert ev["eligibility"]["status"] == NOT_ELIGIBLE


def test_07_ipk_kosong_syarat_lain_terpenuhi():
    ev = run(BCAF, ipk=None)
    assert crit(ev, "K-BCAF-04")["status"] == UNKNOWN
    assert ev["eligibility"]["status"] == UNDETERMINED
    assert [m["field"] for m in ev["missing_fields"]] == ["ipk"]


def test_08_ipk_di_bawah_ambang_dan_ips_kosong():
    ev = run(BCAF, ipk=3.00, ips_terakhir=None)
    assert ev["eligibility"]["status"] == NOT_ELIGIBLE
    assert crit(ev, "K-BCAF-04")["status"] == FAIL
    assert crit(ev, "K-BCAF-05")["status"] == UNKNOWN
    assert "ips_terakhir" in [m["field"] for m in ev["missing_fields"]]


def test_09_menerima_beasiswa_lain_pada_periode_terlarang():
    ev = run(SB, menerima_beasiswa_lain=True,
             beasiswa_lain_mulai="2025-09", beasiswa_lain_selesai="2026-02")
    assert crit(ev, "K-SB-08")["status"] == FAIL
    assert ev["eligibility"]["status"] == NOT_ELIGIBLE
    # Periode yang sama tidak beririsan dengan masa pendaftaran BCA Finance (Mei–Juni 2026)
    ev2 = run(BCAF, menerima_beasiswa_lain=True,
              beasiswa_lain_mulai="2025-09", beasiswa_lain_selesai="2026-02")
    assert crit(ev2, "K-BCAF-08")["status"] == PASS


def test_10_dokumen_tahap_lanjutan_belum_tersedia():
    docs = {**ALL_DOCS, "DOK-SKTM": {"available": False}}
    ev = run(BCAF, documents=docs)
    stage2 = next(s for s in ev["documents"]["stages"] if s["id"] == "STG-BCAF-2")
    sktm = next(i for i in stage2["items"] if i["document_id"] == "DOK-SKTM")
    assert sktm["status"] == MISSING
    assert "Surat Keterangan Tidak Mampu (SKTM)" in stage2["missing"]
    assert ev["eligibility"]["status"] == ELIGIBLE   # dokumen tidak memengaruhi kelayakan profil


def test_11_status_dokumen_diperbarui_menjadi_tersedia():
    docs = {"DOK-SKTM": {"available": False}}
    before = run(BCAF, documents=docs)
    docs["DOK-SKTM"] = {"available": True}
    after = run(BCAF, documents=docs)
    get = lambda ev: next(i for s in ev["documents"]["stages"] for i in s["items"]
                          if i["document_id"] == "DOK-SKTM")
    assert get(before)["status"] == MISSING
    assert get(after)["status"] == AVAILABLE


def test_12_ipk_315_sobat_bumi_vs_bca_finance_ptn():
    sb = run(SB, ipk=3.15, ips_terakhir=None)
    bf = run(BCAF, ipk=3.15)
    assert crit(sb, "K-SB-06")["status"] == PASS
    assert crit(bf, "K-BCAF-04")["status"] == FAIL
    assert "3,30" in crit(bf, "K-BCAF-04")["message"]
