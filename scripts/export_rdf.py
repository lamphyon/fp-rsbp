"""Ekspor basis pengetahuan JSON menjadi knowledge graph RDF (Turtle).

    python scripts/export_rdf.py            -> knowledge/graph.ttl

Buka knowledge/ontology.ttl lalu impor graph.ttl di Protégé untuk menelusuri
kelas, instans, dan relasinya.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from beasiswa.graph import to_turtle, triples  # noqa: E402
from beasiswa.kb import KNOWLEDGE_DIR, get_kb  # noqa: E402

if __name__ == "__main__":
    kb = get_kb()
    errors = kb.validate()
    if errors:
        print("Basis pengetahuan tidak konsisten:\n- " + "\n- ".join(errors))
        sys.exit(1)
    out = KNOWLEDGE_DIR / "graph.ttl"
    out.write_text(to_turtle(kb), encoding="utf-8")
    print(f"{len(triples(kb))} triple ditulis ke {out}")
