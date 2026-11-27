"""Knowledge graph dan semantic network dari basis pengetahuan.

- triples()          : seluruh fakta sebagai triple (subjek, predikat, objek) sesuai ontologi
- to_turtle()        : serialisasi triple ke RDF Turtle (tanpa dependensi luar)
- semantic_network() : subgraf satu skema (node + edge) untuk divisualisasikan,
                       diwarnai dengan hasil inferensi untuk mahasiswa aktif
"""
from __future__ import annotations

import json

from .engine import rule_text
from .kb import KnowledgeBase

NS = "http://example.org/beasiswa#"


class Lit:
    """Literal RDF."""

    def __init__(self, value, datatype: str | None = None):
        self.value, self.datatype = value, datatype

    def turtle(self) -> str:
        if isinstance(self.value, bool):
            return "true" if self.value else "false"
        if isinstance(self.value, int):
            return str(self.value)
        if isinstance(self.value, float):
            return f'"{self.value}"^^xsd:decimal'
        s = json.dumps(str(self.value), ensure_ascii=False)
        return f"{s}^^xsd:{self.datatype}" if self.datatype else s


def _iri(local: str) -> str:
    return "bs:" + local.replace(" ", "_")


def triples(kb: KnowledgeBase) -> list[tuple[str, str, object]]:
    t: list[tuple[str, str, object]] = []
    add = lambda s, p, o: t.append((_iri(s), p, o))

    for src in kb.sources.values():
        add(src["id"], "a", "bs:OfficialSource")
        add(src["id"], "bs:name", Lit(src["title"]))
        if src.get("url"):
            add(src["id"], "bs:url", Lit(src["url"], "anyURI"))
        add(src["id"], "bs:publishedOn", Lit(src["published"]))
        add(src["id"], "bs:verification", Lit(src["verification"]))

    for attr in kb.attributes.values():
        aid = "ATTR-" + attr["id"]
        add(aid, "a", "bs:ProfileAttribute")
        add(aid, "bs:name", Lit(attr["label"]))
        add(aid, "bs:valueType", Lit(attr["type"]))
        for alias in attr.get("aliases", []):
            add(aid, "bs:alias", Lit(alias))

    for inst in kb.institutions.values():
        add(inst["id"], "a", "bs:Institution")
        add(inst["id"], "bs:name", Lit(inst["name"]))
        add(inst["id"], "bs:institutionType", Lit(inst["jenis"]))

    for doc in kb.documents.values():
        add(doc["id"], "a", "bs:Document")
        add(doc["id"], "bs:name", Lit(doc["name"]))

    for prog in kb.programs:
        pid = prog["id"]
        add(pid, "a", "bs:ScholarshipProgram")
        add(pid, "bs:name", Lit(prog["name"]))
        add(pid, "bs:provider", Lit(prog["provider"]))
        if prog.get("benefit"):
            add(pid, "bs:benefit", Lit(prog["benefit"]))
        for sid in prog.get("source_ids", []):
            add(pid, "bs:supportedBy", _iri(sid))

        per = prog["period"]
        add(pid, "bs:hasPeriod", _iri(per["id"]))
        add(per["id"], "a", "bs:ScholarshipPeriod")
        add(per["id"], "bs:name", Lit(per["name"]))
        add(per["id"], "bs:registrationStart", Lit(per["registration_start"], "date"))
        add(per["id"], "bs:registrationEnd", Lit(per["registration_end"], "date"))
        for sid in per.get("source_ids", []):
            add(per["id"], "bs:supportedBy", _iri(sid))

        for st in prog["stages"]:
            add(per["id"], "bs:hasStage", _iri(st["id"]))
            add(st["id"], "a", "bs:SelectionStage")
            add(st["id"], "bs:name", Lit(st["name"]))
            add(st["id"], "bs:stageOrder", Lit(st["order"]))
            for sid in st.get("source_ids", []):
                add(st["id"], "bs:supportedBy", _iri(sid))

        for crit in prog["criteria"]:
            cid = crit["id"]
            add(cid, "a", "bs:" + crit["type"])
            add(cid, "bs:name", Lit(crit["label"]))
            add(cid, "bs:operator", Lit(crit["operator"]))
            add(cid, "bs:isMandatory", Lit(bool(crit.get("mandatory", True))))
            add(cid, "bs:ruleText", Lit(rule_text(crit, kb)))
            if crit.get("field"):
                add(cid, "bs:evaluates", _iri("ATTR-" + crit["field"]))
                add(cid, "bs:threshold", Lit(json.dumps(crit.get("value"), ensure_ascii=False)))
            if "applies_when" in crit:
                add(cid, "bs:appliesWhen", _iri("ATTR-" + crit["applies_when"]["field"]))
            for part in crit.get("parts", []):
                add(cid, "bs:hasPart", _iri(part["id"]))
                add(part["id"], "a", "bs:CriterionPart")
                add(part["id"], "bs:name", Lit(part["label"]))
                add(part["id"], "bs:evaluates", _iri("ATTR-" + part["field"]))
                add(part["id"], "bs:threshold", Lit(json.dumps(part["value"])))
            for sid in crit.get("source_ids", []):
                add(cid, "bs:supportedBy", _iri(sid))

        for req in prog["document_requirements"]:
            rid = req["id"]
            add(rid, "a", "bs:DocumentRequirement")
            add(rid, "bs:requiresDocument", _iri(req["document_id"]))
            add(rid, "bs:requiredAt", _iri(req["stage_id"]))
            add(rid, "bs:isMandatory", Lit(bool(req.get("mandatory", True))))
            for sid in req.get("source_ids", []):
                add(rid, "bs:supportedBy", _iri(sid))

        for sch in prog["schemes"]:
            add(pid, "bs:hasScheme", _iri(sch["id"]))
            add(sch["id"], "a", "bs:ScholarshipScheme")
            add(sch["id"], "bs:name", Lit(sch["name"]))
            scheme = kb.schemes[sch["id"]]
            for crit in scheme.criteria:
                add(sch["id"], "bs:hasCriterion", _iri(crit["id"]))
            for req in scheme.document_requirements:
                add(sch["id"], "bs:hasDocumentRequirement", _iri(req["id"]))
    return t


def to_turtle(kb: KnowledgeBase) -> str:
    lines = [
        f"@prefix bs: <{NS}> .",
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .",
        "",
        "# Knowledge graph hasil ekspor otomatis dari knowledge/*.json.",
        "# Skema kelas dan properti didefinisikan di knowledge/ontology.ttl.",
        "",
    ]
    current = None
    for s, p, o in triples(kb):
        obj = o.turtle() if isinstance(o, Lit) else o
        if s != current:
            if current is not None:
                lines[-1] = lines[-1][:-2] + " ."
                lines.append("")
            lines.append(f"{s} {p} {obj} ;")
            current = s
        else:
            lines.append(f"    {p} {obj} ;")
    if current is not None:
        lines[-1] = lines[-1][:-2] + " ."
    return "\n".join(lines) + "\n"


# --------------------------------------------------------- semantic network
def semantic_network(kb: KnowledgeBase, scheme_id: str, evaluation: dict | None = None) -> dict:
    """Node dan edge satu skema, dikelompokkan per kolom untuk tata letak berlapis."""
    scheme = kb.schemes[scheme_id]
    crit_status = {c["id"]: c["status"] for c in (evaluation or {}).get("criteria", [])}
    doc_status = {
        i["document_id"]: i["status"]
        for s in (evaluation or {}).get("documents", {}).get("stages", []) for i in s["items"]
    }
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def node(nid, label, kind, col, status=None):
        nodes.setdefault(nid, {"id": nid, "label": label, "kind": kind, "col": col, "status": status})

    def edge(a, b, label):
        edges.append({"from": a, "to": b, "label": label})

    prog = scheme.program
    node(prog["id"], prog["name"], "program", 0)
    node(scheme.id, scheme.name, "scheme", 1)
    edge(prog["id"], scheme.id, "hasScheme")
    per = prog["period"]
    node(per["id"], per["name"], "period", 1)
    edge(prog["id"], per["id"], "hasPeriod")

    for crit in scheme.criteria:
        node(crit["id"], crit["label"], "criterion", 2, crit_status.get(crit["id"]))
        edge(scheme.id, crit["id"], "hasCriterion")
        fields = [crit["field"]] if crit.get("field") else [p["field"] for p in crit.get("parts", [])]
        for f in fields:
            node("ATTR-" + f, kb.attributes[f]["label"], "attribute", 3)
            edge(crit["id"], "ATTR-" + f, "evaluates")
        if "applies_when" in crit:
            f = crit["applies_when"]["field"]
            node("ATTR-" + f, kb.attributes[f]["label"], "attribute", 3)
            edge(crit["id"], "ATTR-" + f, "appliesWhen")
        for sid in crit.get("source_ids", []):
            node(sid, kb.sources[sid]["publisher"], "source", 4)
            edge(crit["id"], sid, "supportedBy")

    for st in scheme.stages:
        node(st["id"], st["name"], "stage", 2)
        edge(per["id"], st["id"], "hasStage")
    for req in scheme.document_requirements:
        doc = kb.documents[req["document_id"]]
        node(doc["id"], doc["name"], "document", 3, doc_status.get(doc["id"]))
        edge(req["stage_id"], doc["id"], "requiresDocument" if req.get("mandatory", True) else "optionalDocument")
        for sid in req.get("source_ids", []):
            node(sid, kb.sources[sid]["publisher"], "source", 4)
            edge(doc["id"], sid, "supportedBy")

    seen = set()
    unique_edges = []
    for e in edges:
        key = (e["from"], e["to"], e["label"])
        if key not in seen:
            seen.add(key)
            unique_edges.append(e)
    return {"nodes": list(nodes.values()), "edges": unique_edges}
