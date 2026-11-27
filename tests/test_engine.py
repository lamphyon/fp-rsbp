"""Skenario demonstrasi (proposal 5.1 & 5.2) dan perilaku aturan lainnya."""
from datetime import date

from beasiswa.engine import (ELIGIBLE, FAIL, NA, NOT_ELIGIBLE, PASS, UNDETERMINED, UNKNOWN,
                             derive, diff_evaluations, evaluate_all, evaluate_scheme,
                             normalize_profile, rule_text)
from beasiswa.kb import get_kb

KB = get_kb()
TODAY = date(2026, 11, 27)


def ev(scheme_id, **profile):
    return evaluate_scheme(KB.schemes[scheme_id], profile, KB, TODAY)


def crit(e, cid):
    return next(c for c in e["criteria"] if c["id"] == cid)


PROPOSAL_51 = dict(kampus="ITS", jenjang="S1", status_aktif=True, semester=4, ipk=3.30,
                   wni=True, aktif_organisasi=True, bebas_pidana_napza=True,
                   menerima_beasiswa_lain=False)


def test_contoh_inferensi_51():
    """PTN semester 4, IPK 3,30, IPS kosong -> belum dapat dipastikan; SKTM pada tahap setelah Tahap 1."""
    e = ev("SCH-BCAF-2026", **PROPOSAL_51)
    assert crit(e, "K-BCAF-03")["status"] == PASS
    assert crit(e, "K-BCAF-04")["status"] == PASS
    assert crit(e, "K-BCAF-05")["status"] == UNKNOWN
    assert e["eligibility"]["status"] == UNDETERMINED
    assert e["eligibility"]["rule_id"] == "R-E2"
    # Setelah IPS diisi: profil terpenuhi tetapi SKTM masih perlu disiapkan setelah lolos Tahap 1
    e2 = ev("SCH-BCAF-2026", **PROPOSAL_51, ips_terakhir=3.40)
    assert e2["eligibility"]["status"] == ELIGIBLE
    stage = next(s for s in e2["documents"]["stages"] if s["name"].startswith("Setelah lolos"))
    assert "Surat Keterangan Tidak Mampu (SKTM)" in stage["missing"]


def test_skenario_2_profil_sama_dua_program_ambang_berbeda():
    p = dict(PROPOSAL_51, ipk=3.20, ips_terakhir=3.20)
    sb, bf = ev("SCH-SB-2025", **p), ev("SCH-BCAF-2026", **p)
    assert sb["eligibility"]["status"] == ELIGIBLE
    assert bf["eligibility"]["status"] == NOT_ELIGIBLE


def test_skenario_4_hitung_ulang_setelah_profil_diperbarui():
    before = evaluate_all(PROPOSAL_51, KB, TODAY)
    after = evaluate_all({**PROPOSAL_51, "ips_terakhir": 3.40}, KB, TODAY)
    changes = {c["scheme_id"]: c for c in diff_evaluations(before, after)}
    assert changes["SCH-BCAF-2026"]["before"] == UNDETERMINED
    assert changes["SCH-BCAF-2026"]["after"] == ELIGIBLE
    assert any(k["id"] == "K-BCAF-05" for k in changes["SCH-BCAF-2026"]["criteria"])


def test_ambang_bergantung_jenis_pt():
    p = dict(PROPOSAL_51, ipk=3.40, ips_terakhir=3.20)
    ptn = ev("SCH-BCAF-2026", **p)
    pts = ev("SCH-BCAF-2026", **{**p, "kampus": "LAINNYA", "jenis_pt": "PTS"})
    assert crit(ptn, "K-BCAF-06")["status"] == NA
    assert ptn["eligibility"]["status"] == ELIGIBLE
    assert crit(pts, "K-BCAF-04")["status"] == NA
    assert crit(pts, "K-BCAF-06")["status"] == FAIL
    assert pts["eligibility"]["status"] == NOT_ELIGIBLE


def test_jenis_pt_diturunkan_dari_kampus_dan_unknown_bila_tidak_diketahui():
    facts, trace = derive(normalize_profile({"kampus": "ITS"}, KB), KB)
    assert facts["jenis_pt"] == "PTN"
    assert trace[0]["rule_id"] == "R-D1"
    e = ev("SCH-BCAF-2026", **{**PROPOSAL_51, "kampus": "LAINNYA", "ips_terakhir": 3.5})
    assert crit(e, "K-BCAF-04")["status"] == UNKNOWN
    assert "jenis_pt" in [m["field"] for m in e["missing_fields"]]


def test_kampus_mitra_open_world():
    e = ev("SCH-SB-2025", **{**PROPOSAL_51, "kampus": "LAINNYA", "jenis_pt": "PTN"})
    assert crit(e, "K-SB-02")["status"] == UNKNOWN


def test_any_of_logika_tiga_nilai():
    base = dict(PROPOSAL_51)
    assert crit(ev("SCH-SB-2025", **{**base, "ipk": 2.9, "ips_terakhir": 3.1}), "K-SB-06")["status"] == PASS
    assert crit(ev("SCH-SB-2025", **{**base, "ipk": 2.9, "ips_terakhir": 2.8}), "K-SB-06")["status"] == FAIL
    assert crit(ev("SCH-SB-2025", **{**base, "ipk": 2.9}), "K-SB-06")["status"] == UNKNOWN


def test_kriteria_tidak_wajib_tidak_memengaruhi_kesimpulan():
    e = ev("SCH-SB-2025", **{**PROPOSAL_51, "toefl": 450})
    assert crit(e, "K-SB-10")["status"] == FAIL
    assert e["eligibility"]["status"] == ELIGIBLE


def test_usia_dan_tingkat_prestasi_bakti_bca():
    p = dict(PROPOSAL_51, semester=3, ipk=3.10, tanggal_lahir="2005-12-31", belum_menikah=True,
             bekerja_full_time=False, bersedia_program_pengembangan=True,
             prestasi_non_akademis="provinsi")
    fin, akd, non = ev("SCH-BB-FIN", **p), ev("SCH-BB-AKD", **p), ev("SCH-BB-NON", **p)
    assert crit(fin, "K-BB-03")["status"] == PASS          # 21 tahun tepat pada 31-12-2026
    assert fin["eligibility"]["status"] == ELIGIBLE
    assert akd["eligibility"]["status"] == NOT_ELIGIBLE     # IPK 3,10 < 3,25
    assert non["eligibility"]["status"] == ELIGIBLE         # tanpa syarat IPK
    oldest_ok = ev("SCH-BB-FIN", **{**p, "tanggal_lahir": "2005-01-01"})
    assert crit(oldest_ok, "K-BB-03")["status"] == PASS     # masih 21 tahun per 31-12-2026
    older = ev("SCH-BB-FIN", **{**p, "tanggal_lahir": "2004-12-31"})
    assert crit(older, "K-BB-03")["status"] == FAIL         # sudah 22 tahun per 31-12-2026
    low = ev("SCH-BB-NON", **{**p, "prestasi_non_akademis": "kabupaten_kota"})
    assert low["eligibility"]["status"] == NOT_ELIGIBLE


def test_beasiswa_lain_masih_berjalan():
    p = dict(PROPOSAL_51, ips_terakhir=3.5, menerima_beasiswa_lain=True, beasiswa_lain_mulai="2024-01")
    assert crit(ev("SCH-BCAF-2026", **p), "K-BCAF-08")["status"] == FAIL
    p_unknown = dict(PROPOSAL_51, ips_terakhir=3.5, menerima_beasiswa_lain=None)
    e = ev("SCH-BCAF-2026", **p_unknown)
    assert crit(e, "K-BCAF-08")["status"] == UNKNOWN
    assert "menerima_beasiswa_lain" in [m["field"] for m in e["missing_fields"]]


def test_normalisasi_masukan_formulir():
    f = normalize_profile({"ipk": "3,45", "semester": "4", "status_aktif": "ya", "ips_terakhir": "",
                           "toefl": "9999", "jenjang": "S9"}, KB)
    assert f["ipk"] == 3.45 and f["semester"] == 4 and f["status_aktif"] is True
    assert f["ips_terakhir"] is None and f["toefl"] is None and f["jenjang"] is None


def test_rule_text_dan_sumber():
    c = next(c for c in KB.schemes["SCH-BCAF-2026"].criteria if c["id"] == "K-BCAF-04")
    assert rule_text(c, KB) == "IF jenis_pt = PTN AND ipk ≥ 3,30 THEN K-BCAF-04 = TERPENUHI"
    e = ev("SCH-BCAF-2026", **PROPOSAL_51)
    assert "SRC-BF-OFFICIAL" in e["source_ids"]
    assert e["period"]["registration_status"] == "Ditutup"
