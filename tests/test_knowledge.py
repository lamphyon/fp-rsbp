"""Struktur ontologi, konsistensi relasi, dan knowledge graph."""
import pytest

from beasiswa.graph import semantic_network, to_turtle, triples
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
        for r in p["document_requirements"]:
            assert r["source_ids"], r["id"]


def test_validator_mendeteksi_rujukan_rusak(tmp_path):
    import json
    import shutil
    d = tmp_path / "knowledge"
    shutil.copytree(KNOWLEDGE_DIR, d)
    f = d / "programs" / "bca-finance-peduli-2026.json"
    data = json.loads(f.read_text())
    data["criteria"][0]["source_ids"] = ["SRC-TIDAK-ADA"]
    data["document_requirements"][0]["stage_id"] = "STG-X"
    data["criteria"][1]["field"] = "atribut_asing"
    f.write_text(json.dumps(data))
    from beasiswa.kb import KnowledgeBase
    errors = KnowledgeBase(d).validate()
    assert any("SRC-TIDAK-ADA" in e for e in errors)
    assert any("STG-X" in e for e in errors)
    assert any("atribut_asing" in e for e in errors)


rdflib = pytest.importorskip("rdflib")


def _graphs():
    from rdflib import Graph
    onto = Graph().parse(KNOWLEDGE_DIR / "ontology.ttl", format="turtle")
    kg = Graph().parse(data=to_turtle(KB), format="turtle")
    return onto, kg


def test_ontologi_dan_graph_valid_turtle():
    onto, kg = _graphs()
    assert len(onto) > 50
    assert len(kg) == len(triples(KB))


def test_setiap_kelas_dan_properti_graph_didefinisikan_di_ontologi():
    from rdflib import OWL, RDF, RDFS
    onto, kg = _graphs()
    classes = set(onto.subjects(RDF.type, OWL.Class))
    props = set(onto.subjects(RDF.type, OWL.ObjectProperty)) | set(onto.subjects(RDF.type, OWL.DatatypeProperty))
    for _, p, o in kg:
        if p == RDF.type:
            assert o in classes, o
        else:
            assert p in props, p
    # subkelas kriteria sesuai daftar tipe di validator
    crit_root = next(c for c in classes if str(c).endswith("EligibilityCriterion"))
    subs = {str(s).split("#")[1] for s in onto.subjects(RDFS.subClassOf, crit_root)}
    assert subs == CRITERION_TYPES


def test_domain_range_object_property_terpenuhi():
    from rdflib import OWL, RDF, RDFS
    onto, kg = _graphs()

    def types(node):
        ts = set(kg.objects(node, RDF.type))
        for t in list(ts):
            ts |= set(onto.objects(t, RDFS.subClassOf))
        return ts

    for prop in onto.subjects(RDF.type, OWL.ObjectProperty):
        dom = onto.value(prop, RDFS.domain)
        rng = onto.value(prop, RDFS.range)
        for s, o in kg.subject_objects(prop):
            if dom is not None:
                assert dom in types(s), (s, prop)
            if rng is not None:
                assert rng in types(o), (prop, o)


def test_semantic_network_skema():
    net = semantic_network(KB, "SCH-BCAF-2026")
    ids = {n["id"] for n in net["nodes"]}
    assert {"PRG-BCAF", "SCH-BCAF-2026", "K-BCAF-04", "DOK-SKTM", "SRC-BF-OFFICIAL"} <= ids
    assert {"from": "STG-BCAF-2", "to": "DOK-SKTM", "label": "requiresDocument"} in net["edges"]
    for e in net["edges"]:
        assert e["from"] in ids and e["to"] in ids
