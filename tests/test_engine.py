"""Skenario demonstrasi (proposal 5.1 & 5.2) dan perilaku aturan lainnya."""
from datetime import date

from beasiswa.engine import (COMPLETE, DOCS_INCOMPLETE, ELIGIBLE, FAIL, INCOMPLETE, NA,
                             NEEDS_PREPARATION, NOT_ELIGIBLE, NOT_READY, PASS, READY,
                             UNDETERMINED, UNKNOWN, derive, diff_evaluations, eval_condition,
                             evaluate_all, evaluate_scheme, fmt_value, normalize_profile,
                             rule_text)
from beasiswa.kb import Scheme, get_kb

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
    """PTN semester 4, IPK 3,30, IPS kosong -> belum dapat dipastikan; SKTM disiapkan setelah lolos Tahap 1."""
    e = ev("SCH-BCAF-2026", **PROPOSAL_51)
    assert crit(e, "K-BCAF-03")["status"] == PASS
    assert crit(e, "K-BCAF-04")["status"] == PASS
    assert crit(e, "K-BCAF-05")["status"] == UNKNOWN
    assert e["eligibility"]["status"] == UNDETERMINED
    assert e["eligibility"]["rule_id"] == "R-E2"
    e2 = ev("SCH-BCAF-2026", **PROPOSAL_51, ips_terakhir=3.40)
    assert e2["eligibility"]["status"] == ELIGIBLE
    group = next(g for g in e2["documents"]["groups"] if g["kapan"] == "Setelah lolos Seleksi Tahap 1")
    assert "Surat Keterangan Tidak Mampu (SKTM)" in group["missing"]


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
    # skenario 4: kekurangan dokumen ikut berubah setelah checklist diperbarui
    after_doc = evaluate_all({**PROPOSAL_51, "ips_terakhir": 3.40, "documents": {"DOK-SKTM": True}}, KB, TODAY)
    dchanges = {c["scheme_id"]: c for c in diff_evaluations(after, after_doc)}
    assert dchanges["SCH-BCAF-2026"]["documents"] == [
        {"name": "Surat Keterangan Tidak Mampu (SKTM)", "kapan": "Setelah lolos Seleksi Tahap 1",
         "before": "MISSING", "after": "AVAILABLE"}]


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
    assert crit(fin, "K-BB-02")["status"] == PASS          # 21 tahun tepat pada 31-12-2026
    assert fin["eligibility"]["status"] == ELIGIBLE
    assert akd["eligibility"]["status"] == NOT_ELIGIBLE     # IPK 3,10 < 3,25
    assert non["eligibility"]["status"] == ELIGIBLE         # tanpa syarat IPK
    oldest_ok = ev("SCH-BB-FIN", **{**p, "tanggal_lahir": "2005-01-01"})
    assert crit(oldest_ok, "K-BB-02")["status"] == PASS     # masih 21 tahun per 31-12-2026
    older = ev("SCH-BB-FIN", **{**p, "tanggal_lahir": "2004-12-31"})
    assert crit(older, "K-BB-02")["status"] == FAIL         # sudah 22 tahun per 31-12-2026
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


def test_kriteria_umum_bakti_bca():
    p = dict(PROPOSAL_51, semester=3, ipk=3.10, tanggal_lahir="2006-01-01", belum_menikah=True,
             bekerja_full_time=False, bersedia_program_pengembangan=True)
    assert ev("SCH-BB-FIN", **p)["eligibility"]["status"] == ELIGIBLE
    menikah = ev("SCH-BB-FIN", **{**p, "belum_menikah": False})
    assert crit(menikah, "K-BB-08")["status"] == FAIL and menikah["eligibility"]["status"] == NOT_ELIGIBLE
    kerja = ev("SCH-BB-FIN", **{**p, "bekerja_full_time": True})
    assert crit(kerja, "K-BB-09")["status"] == FAIL
    pidana = ev("SCH-BCAF-2026", **{**PROPOSAL_51, "ips_terakhir": 3.5, "bebas_pidana_napza": False})
    assert crit(pidana, "K-BCAF-10")["status"] == FAIL


def test_dokumen_dikelompokkan_per_tahap_seleksi():
    e = ev("SCH-BB-NON", **PROPOSAL_51)
    assert [g["kapan"] for g in e["documents"]["groups"]] == [
        "Pendaftaran daring & seleksi administrasi", "Asesmen daring",
        "Asesmen tahap II & wawancara", "Pengumuman penerima"]
    assert [i["document_id"] for i in e["documents"]["groups"][0]["items"]] == [
        "DOK-PRESTASI-NONAKADEMIS", "DOK-VIDEO-BAKAT"]
    assert e["documents"]["groups"][1]["items"] == []          # tahap tanpa dokumen tetap tampil


def test_kesiapan_mendaftar_menggabungkan_kelayakan_dan_dokumen():
    """R-R*: kelayakan tetap dari kriteria; persiapan menentukan kesiapan mendaftar."""
    assert DOCS_INCOMPLETE == NEEDS_PREPARATION
    layak = dict(PROPOSAL_51, ips_terakhir=3.40)
    e = ev("SCH-BCAF-2026", **layak)
    assert e["eligibility"]["status"] == ELIGIBLE
    assert e["documents"]["status"] == INCOMPLETE
    assert e["preparation"]["status"] == INCOMPLETE
    assert e["readiness"]["status"] == NEEDS_PREPARATION
    assert e["readiness"]["rule_id"] == "R-R2"

    semua = {r["document_id"]: True for r in KB.schemes["SCH-BCAF-2026"].document_requirements}
    e2 = ev("SCH-BCAF-2026", **layak, documents=semua)
    assert e2["eligibility"]["status"] == ELIGIBLE
    assert e2["readiness"]["status"] == READY
    assert e2["readiness"]["rule_id"] == "R-R1"

    e3 = ev("SCH-BCAF-2026", **PROPOSAL_51, documents=semua)
    assert e3["eligibility"]["status"] == UNDETERMINED
    assert e3["readiness"]["status"] == NOT_READY


def test_derivasi_kampus_prodi_domisili_dan_ekonomi():
    raw = {
        "kampus": "ITS", "prodi": "INFORMATIKA", "domisili_kota": "Surabaya",
        "penghasilan_ortu": 3500000, "jumlah_tanggungan": 4, "menerima_beasiswa_lain": False,
    }
    facts, trace = derive(normalize_profile(raw, KB), KB)
    assert facts["jenis_pt"] == "PTN"
    assert facts["akreditasi_kampus"] == "Unggul"
    assert facts["rumpun_ilmu"] == "STEM"
    assert facts["domisili_provinsi"] == "Jawa Timur"
    assert facts["daerah_3t"] is False
    assert facts["penghasilan_per_kapita"] == 875000
    assert [t["rule_id"] for t in trace[:6]] == ["R-D1", "R-D2", "R-D3", "R-D4", "R-D5", "R-D6"]
    assert fmt_value(KB, "penghasilan_ortu", 3500000) == "Rp3.500.000"
    assert fmt_value(KB, "kampus", "BINUS") == "Universitas Bina Nusantara"


def test_override_manual_saat_lainnya():
    # Kampus LAINNYA -> minta jenis_pt dan akreditasi_kampus manual di Profil Tambahan
    base_pts = dict(wni=True, domisili_kota="Surabaya", jenjang="S1", status_aktif=True,
                    semester=4, desil_dtks=4, menerima_beasiswa_lain=False)
    e_empty = ev("SCH-PTS-2026", **base_pts)
    mf_empty = {m["field"]: m for m in e_empty["missing_fields"]}
    assert "kampus" in mf_empty and mf_empty["kampus"]["tier"] == "core"

    e_lain = ev("SCH-PTS-2026", **base_pts, kampus="LAINNYA")
    mf_lain = {m["field"]: m for m in e_lain["missing_fields"]}
    assert mf_lain["jenis_pt"]["tier"] == "additional"
    assert mf_lain["akreditasi_kampus"]["tier"] == "additional"

    e_override = ev("SCH-PTS-2026", **base_pts, kampus="LAINNYA", jenis_pt="PTN",
                    akreditasi_kampus="Baik Sekali")
    assert e_override["eligibility"]["status"] == ELIGIBLE


def test_gerbang_preparable_wajib_dan_opsional():
    # Opsional (K-SB-10 TOEFL) tidak membuat persiapan INCOMPLETE
    sb_docs = {"DOK-KARYA-TULIS": True}
    e_sb = ev("SCH-SB-2025", **PROPOSAL_51, toefl=450, documents=sb_docs)
    assert e_sb["eligibility"]["status"] == ELIGIBLE
    assert e_sb["preparation"]["status"] == COMPLETE
    assert e_sb["readiness"]["status"] == READY

    # Wajib preparable: kosong atau di bawah target -> ELIGIBLE + NEEDS_PREPARATION
    dummy = Scheme("SCH-PREP", "Skema Uji Persiapan", "", KB.programs[0], criteria=[
        {"id": "K-P1", "label": "WNI", "type": "PersonalCriterion", "gate": "fixed",
         "field": "wni", "operator": "is_true", "mandatory": True, "source_ids": ["SRC-SB-ITB"]},
        {"id": "K-P2", "label": "IELTS ≥ 6,50", "type": "PreparationCriterion", "gate": "preparable",
         "field": "ielts", "operator": "gte", "value": 6.5, "mandatory": True, "source_ids": ["SRC-SB-ITB"]},
    ], document_requirements=[])
    e_unk = evaluate_scheme(dummy, {"wni": True}, KB, TODAY)
    assert e_unk["eligibility"]["status"] == ELIGIBLE
    assert e_unk["readiness"]["status"] == NEEDS_PREPARATION
    e_low = evaluate_scheme(dummy, {"wni": True, "ielts": 5.5}, KB, TODAY)
    assert e_low["eligibility"]["status"] == ELIGIBLE
    assert e_low["readiness"]["status"] == NEEDS_PREPARATION
    e_ok = evaluate_scheme(dummy, {"wni": True, "ielts": 7.0}, KB, TODAY)
    assert e_ok["eligibility"]["status"] == ELIGIBLE
    assert e_ok["readiness"]["status"] == READY


def test_gerbang_commitment_bakti_bca():
    base = dict(PROPOSAL_51, semester=3, ipk=3.20, tanggal_lahir="2006-05-01",
                belum_menikah=True, bekerja_full_time=False,
                documents={"DOK-REKOM-FINANSIAL": True, "DOK-ORGANISASI": True})
    e_unk = ev("SCH-BB-FIN", **base)
    assert e_unk["eligibility"]["status"] == ELIGIBLE
    assert e_unk["readiness"]["status"] == NEEDS_PREPARATION
    assert len(e_unk["preparation"]["commitments_pending"]) == 1

    e_no = ev("SCH-BB-FIN", **base, commitments={"bersedia_program_pengembangan": False})
    assert e_no["eligibility"]["status"] == NOT_ELIGIBLE
    assert e_no["readiness"]["status"] == NOT_READY

    e_yes = ev("SCH-BB-FIN", **base, commitments={"bersedia_program_pengembangan": True})
    assert e_yes["eligibility"]["status"] == ELIGIBLE
    assert e_yes["readiness"]["status"] == READY
    diffs = diff_evaluations([e_unk], [e_yes])
    assert len(diffs) == 1
    assert diffs[0]["readiness_before"] == NEEDS_PREPARATION
    assert diffs[0]["readiness_after"] == READY
    assert len(diffs[0]["commitments"]) == 1


def test_no_overlap_pengecualian_kipk():
    cond = {"field": "periode_beasiswa_lain", "operator": "no_overlap",
            "value": {"start": "2026-01", "end": "2026-12", "exclude_types": ["KIP-K"]}}
    f_kipk, _ = derive(normalize_profile({
        "menerima_beasiswa_lain": True, "jenis_beasiswa_lain": "KIP-K",
        "beasiswa_lain_mulai": "2025-08",
    }, KB), KB)
    assert eval_condition(cond, f_kipk, KB)["status"] == PASS
    f_lain, _ = derive(normalize_profile({
        "menerima_beasiswa_lain": True, "jenis_beasiswa_lain": "Swasta_Yayasan",
        "beasiswa_lain_mulai": "2025-08",
    }, KB), KB)
    assert eval_condition(cond, f_lain, KB)["status"] == FAIL


def test_program_baru_bank_indonesia_dan_pemuda_tangguh():
    p_bi = dict(PROPOSAL_51, semester=4, sks_ditempuh=45, ipk=3.20, tanggal_lahir="2005-05-01")
    assert ev("SCH-BI-2026", **p_bi)["eligibility"]["status"] == ELIGIBLE
    assert ev("SCH-BI-2026", **{**p_bi, "sks_ditempuh": 36})["eligibility"]["status"] == NOT_ELIGIBLE

    p_pts = dict(wni=True, kampus="ITS", domisili_kota="Surabaya", jenjang="S1",
                 status_aktif=True, semester=4, penghasilan_ortu=3500000,
                 menerima_beasiswa_lain=False)
    e_pts = ev("SCH-PTS-2026", **p_pts)
    assert e_pts["eligibility"]["status"] == ELIGIBLE
    assert crit(e_pts, "K-PTS-04")["status"] == PASS  # akreditasi_kampus diturunkan dari ITS
    assert ev("SCH-PTS-2026", **{**p_pts, "domisili_kota": "Sidoarjo"})["eligibility"]["status"] == NOT_ELIGIBLE


def test_prioritas_5_tingkat_dan_tie_breaker():
    from beasiswa.engine import period_meta, priority_key, priority_of

    t = date(2026, 6, 1)

    def make_ev(sid, name, start, end, elig, readiness, n_fail=0, n_unk=0):
        pinfo = period_meta({"registration_start": start, "registration_end": end}, t)
        prio = priority_of(pinfo["registration_status"], elig, readiness, n_fail, n_unk)
        return {
            "scheme_id": sid,
            "scheme_name": name,
            "period": pinfo,
            "priority": prio,
            "eligibility": {"status": elig},
            "readiness": {"status": readiness},
            "failed": [{}] * n_fail,
            "unknown": [{}] * n_unk,
        }

    items = [
        make_ev("5b", "5b Dibuka gagal+unk", "2026-05-01", "2026-06-30", NOT_ELIGIBLE, NOT_READY, 1, 1),
        make_ev("5a", "5a Ditutup layak", "2026-01-01", "2026-02-01", ELIGIBLE, READY),
        make_ev("4b", "4b Belum dibuka hampir", "2026-06-10", "2026-07-01", NOT_ELIGIBLE, NOT_READY, 1, 0),
        make_ev("4a", "4a Dibuka hampir", "2026-05-01", "2026-06-12", NOT_ELIGIBLE, NOT_READY, 1, 0),
        make_ev("3c", "3c Belum dibuka unk", "2026-06-04", "2026-07-01", UNDETERMINED, NOT_READY, 0, 1),
        make_ev("3b", "3b Belum dibuka prep", "2026-06-08", "2026-07-01", ELIGIBLE, NEEDS_PREPARATION),
        make_ev("3a", "3a Belum dibuka ready", "2026-06-15", "2026-07-01", ELIGIBLE, READY),
        make_ev("2b", "2b Dibuka unk", "2026-05-01", "2026-06-03", UNDETERMINED, NOT_READY, 0, 1),
        make_ev("2a", "2a Dibuka prep", "2026-05-01", "2026-06-10", ELIGIBLE, NEEDS_PREPARATION),
        make_ev("1b", "1b Dibuka ready jauh", "2026-05-01", "2026-06-20", ELIGIBLE, READY),
        make_ev("1a", "1a Dibuka ready dekat", "2026-05-01", "2026-06-05", ELIGIBLE, READY),
    ]
    ordered = sorted(items, key=priority_key)
    assert [e["scheme_id"] for e in ordered] == [
        "1a", "1b", "2a", "2b", "3a", "3b", "3c", "4a", "4b", "5a", "5b"
    ]
    by_id = {e["scheme_id"]: e for e in ordered}
    assert by_id["1a"]["period"]["days_to_end"] == 4
    assert by_id["1a"]["period"]["deadline_badge"] == "Tutup 4 hari lagi"
    assert by_id["3a"]["period"]["days_to_start"] == 14
    assert by_id["3a"]["period"]["deadline_badge"] == "Buka 14 hari lagi"
    assert by_id["4a"]["priority"]["is_near_match"] is True
    assert by_id["5a"]["priority"]["tier"] == 5 and by_id["5a"]["priority"]["collapsed"] is True
    assert by_id["5a"]["period"]["deadline_badge"] == "Ditutup"
    assert by_id["5b"]["priority"]["tier"] == 5 and by_id["5b"]["priority"]["is_near_match"] is False


def test_evaluate_all_urgensi_dan_verifikasi():
    profile = dict(
        PROPOSAL_51,
        ips_terakhir=3.50,
        documents={"DOK-SKTM": True, "DOK-LISTRIK": True, "DOK-SK-FAKULTAS": True},
    )
    evals = evaluate_all(profile, KB, date(2026, 5, 20))
    assert evals[0]["scheme_id"] == "SCH-BCAF-2026"
    assert evals[0]["priority"]["tier"] == 1
    assert evals[0]["verification"] == {"verified_at": "2026-12-13", "status": "terverifikasi"}
    sb = next(e for e in evals if e["scheme_id"] == "SCH-SB-2025")
    assert sb["eligibility"]["status"] == ELIGIBLE
    assert sb["priority"]["tier"] == 5 and sb["priority"]["collapsed"] is True
    bi = next(e for e in evals if e["scheme_id"] == "SCH-BI-2026")
    assert bi["verification"] == {"verified_at": "2026-12-13", "status": "perlu_verifikasi"}
