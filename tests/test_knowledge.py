"""Konsistensi basis pengetahuan dan knowledge graph."""
import pytest

from beasiswa.engine import evaluate_all
from beasiswa.graph import student_graph, triples
from beasiswa.kb import CRITERION_TYPES, KNOWLEDGE_DIR, get_kb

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


def test_knowledge_graph_hanya_merujuk_node_yang_ada():
    subjects = {s for s, _, _ in triples(KB)}
    for s, p, o in triples(KB):
        if isinstance(o, str) and o.startswith("bs:") and p != "a":
            assert o in subjects, (s, p, o)


def test_student_graph_berpusat_pada_mahasiswa():
    student = {"name": "Uji", "profile": {"kampus": "ITS", "jenjang": "S1", "semester": 4, "ipk": 3.15}}
    g = student_graph(KB, student, evaluate_all(student["profile"], KB))
    nodes = {n["id"]: n for n in g["nodes"]}
    rels = {(r["from"], r["type"], r["to"]): r for r in g["relationships"]}
    for r in g["relationships"]:
        assert r["from"] in nodes and r["to"] in nodes
    # semua skema terhubung ke mahasiswa lewat relasi kelayakan hasil inferensi
    for sid in KB.schemes:
        kinds = [t for (a, t, b) in rels if a == "STUDENT" and b == sid]
        assert len(kinds) == 1 and rels[("STUDENT", kinds[0], sid)]["inferred"]
    assert ("STUDENT", "TIDAK_MEMENUHI", "SCH-BCAF-2026") in rels      # IPK 3,15 < 3,30
    assert ("STUDENT", "PUNYA_NILAI", "ATTR-ipk") in rels
    assert ("STUDENT", "BELUM_MENGISI", "ATTR-ips_terakhir") in rels
    assert rels[("ITS", "MENURUNKAN", "ATTR-jenis_pt")]["properties"]["aturan"] == "R-D1"
    assert nodes["K-BCAF-04"]["properties"]["status"] == "FAIL"
    # kriteria umum Bakti BCA dipakai bersama oleh tiga skema
    assert {a for (a, t, b) in rels if t == "PUNYA_KRITERIA" and b == "K-BB-01"} == {
        "SCH-BB-FIN", "SCH-BB-AKD", "SCH-BB-NON"}
