"""Konsistensi basis pengetahuan."""
from beasiswa.kb import KNOWLEDGE_DIR, get_kb

KB = get_kb()


def test_basis_pengetahuan_konsisten():
    assert KB.validate() == []


def test_minimal_50_fakta():
    assert KB.stats()["total"] >= 50


def test_katalog_3_sampai_5_program():
    assert len(KB.programs) == 25
    assert len(KB.schemes) == 29
    assert len(KB.sources) == 50
    assert len(KB.documents) == 21
    assert len(KB.study_programs) >= 20
    assert len(KB.regions) >= 12
    stats = KB.stats()
    assert stats["StudyProgram"] == len(KB.study_programs)
    assert stats["Region"] == len(KB.regions)


def test_semua_25_program_memiliki_verified_at_valid():
    from datetime import date
    assert len(KB.programs) == 25
    for prog in KB.programs:
        va = prog.get("verified_at")
        assert isinstance(va, str) and date.fromisoformat(va), prog["id"]
    for src in KB.sources.values():
        va = src.get("verified_at")
        assert isinstance(va, str) and date.fromisoformat(va), src["id"]


def test_setiap_kriteria_dan_dokumen_terhubung_ke_sumber():
    for _, c in KB.all_criteria():
        assert c["source_ids"], c["id"]
    for p in KB.programs:
        assert p["source_ids"], p["id"]


def test_validator_mendeteksi_rujukan_rusak(tmp_path):
    import json
    import shutil
    d = tmp_path / "knowledge"
    shutil.copytree(KNOWLEDGE_DIR, d)
    f = d / "programs" / "bca-finance-peduli-2026.json"
    data = json.loads(f.read_text())
    data["criteria"][0]["source_ids"] = ["SRC-TIDAK-ADA"]
    data["criteria"][2]["schemes"] = ["SCH-X"]
    data["criteria"][1]["field"] = "atribut_asing"
    f.write_text(json.dumps(data))
    from beasiswa.kb import KnowledgeBase
    errors = KnowledgeBase(d).validate()
    assert any("SRC-TIDAK-ADA" in e for e in errors)
    assert any("SCH-X" in e for e in errors)
    assert any("atribut_asing" in e for e in errors)


def test_validator_mendeteksi_tier_nature_dan_gate_tidak_valid(tmp_path):
    import json
    import shutil
    d = tmp_path / "knowledge"
    shutil.copytree(KNOWLEDGE_DIR, d)
    af = d / "attributes.json"
    adata = json.loads(af.read_text())
    adata["attributes"][0]["tier"] = "lapisan_asing"
    adata["attributes"][0]["nature"] = "sifat_asing"
    af.write_text(json.dumps(adata))
    pf = d / "programs" / "bakti-bca-2026.json"
    pdata = json.loads(pf.read_text())
    pdata["criteria"][0]["gate"] = "gerbang_asing"
    pf.write_text(json.dumps(pdata))
    from beasiswa.kb import KnowledgeBase
    errors = KnowledgeBase(d).validate()
    assert any("lapisan_asing" in e for e in errors)
    assert any("sifat_asing" in e for e in errors)
    assert any("gerbang_asing" in e for e in errors)


def test_validator_memeriksa_verified_at(tmp_path):
    import json
    import shutil
    d = tmp_path / "knowledge"
    shutil.copytree(KNOWLEDGE_DIR, d)
    sf = d / "sources.json"
    sdata = json.loads(sf.read_text())
    sdata["sources"][0]["verified_at"] = ""
    sf.write_text(json.dumps(sdata))
    pf = d / "programs" / "bca-finance-peduli-2026.json"
    pdata = json.loads(pf.read_text())
    pdata["verified_at"] = "13-12-2026"
    pf.write_text(json.dumps(pdata))
    from beasiswa.kb import KnowledgeBase
    errors = KnowledgeBase(d).validate()
    assert any("verified_at wajib diisi" in e for e in errors)
    assert any("format verified_at tidak valid" in e for e in errors)


def test_validator_menolak_commitment_bukan_tier_program(tmp_path):
    import json
    import shutil
    from beasiswa.kb import KnowledgeBase

    # Semua kriteria commitment di KB saat ini valid dan bertier 'program'
    assert KB.validate() == []
    commit_crits = [c for _, c in KB.all_criteria() if c.get("gate") == "commitment"]
    assert commit_crits
    for c in commit_crits:
        for part in [c, *c.get("parts", [])]:
            fid = part.get("field")
            if fid:
                assert KB.attributes[fid]["tier"] == "program", f"{c['id']} -> {fid}"

    # Kriteria commitment yang merujuk atribut bukan tier 'program' harus ditolak
    d = tmp_path / "knowledge"
    shutil.copytree(KNOWLEDGE_DIR, d)
    pf = d / "programs" / "rumah-kepemimpinan-2026.json"
    pdata = json.loads(pf.read_text())
    k7 = next(c for c in pdata["criteria"] if c["id"] == "K-RK-07")
    k7["gate"] = "commitment"
    pf.write_text(json.dumps(pdata))
    errors = KnowledgeBase(d).validate()
    assert any("K-RK-07" in e and "belum_menikah" in e and "program" in e for e in errors)
