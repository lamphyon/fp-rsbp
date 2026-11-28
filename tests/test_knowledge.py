"""Konsistensi basis pengetahuan."""
from beasiswa.kb import KNOWLEDGE_DIR, get_kb

KB = get_kb()


def test_basis_pengetahuan_konsisten():
    assert KB.validate() == []


def test_minimal_50_fakta():
    assert KB.stats()["total"] >= 50


def test_katalog_3_sampai_5_program():
    assert 3 <= len(KB.programs) <= 5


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
