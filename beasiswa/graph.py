"""Knowledge graph dan semantic network dari basis pengetahuan.

- triples()          : seluruh fakta sebagai triple (subjek, predikat, objek) sesuai ontologi
- student_graph()    : property graph berpusat pada satu mahasiswa (gaya Neo4j):
                       mahasiswa -> atribut -> kriteria -> skema -> program, plus
                       relasi kelayakan hasil inferensi
"""
from __future__ import annotations

import json

from . import engine
from .engine import rule_text
from .kb import KnowledgeBase

NS = "http://example.org/beasiswa#"


class Lit:
    """Nilai literal (bukan node) pada triple."""

    def __init__(self, value, datatype: str | None = None):
        self.value, self.datatype = value, datatype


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

        for sch in prog["schemes"]:
            add(pid, "bs:hasScheme", _iri(sch["id"]))
            add(sch["id"], "a", "bs:ScholarshipScheme")
            add(sch["id"], "bs:name", Lit(sch["name"]))
            scheme = kb.schemes[sch["id"]]
            for crit in scheme.criteria:
                add(sch["id"], "bs:hasCriterion", _iri(crit["id"]))
    return t


# ------------------------------------------------------------ student graph
ELIGIBILITY_REL = {
    engine.ELIGIBLE: "MEMENUHI",
    engine.UNDETERMINED: "BELUM_PASTI",
    engine.NOT_ELIGIBLE: "TIDAK_MEMENUHI",
}


def _criterion_fields(crit: dict) -> list[tuple[str, str]]:
    """(atribut, jenis relasi) yang dipakai sebuah kriteria."""
    out = []
    if crit.get("field"):
        out.append((crit["field"], "MEMERIKSA"))
    out += [(p["field"], "MEMERIKSA") for p in crit.get("parts", [])]
    if "applies_when" in crit:
        out.append((crit["applies_when"]["field"], "BERLAKU_JIKA"))
    return out


def student_graph(kb: KnowledgeBase, student: dict, evaluations: list[dict]) -> dict:
    """Property graph satu mahasiswa terhadap semua skema beasiswa.

    Node punya `labels` dan `properties`, relasi punya `type` dan `properties`,
    mengikuti model property graph Neo4j. Relasi dengan `inferred: true` bukan
    fakta tersimpan, melainkan hasil mesin inferensi (derivasi atau kesimpulan).
    """
    profile = student.get("profile", {})
    facts, trace = engine.derive(engine.normalize_profile(profile, kb), kb)
    crit_eval = {c["id"]: c for ev in evaluations for c in ev["criteria"]}

    nodes: dict[str, dict] = {}
    rels: list[dict] = []

    def node(nid, label, caption, **props):
        nodes.setdefault(nid, {"id": nid, "label": label, "caption": caption,
                               "properties": {k: v for k, v in props.items() if v not in (None, "", [])}})

    def rel(a, b, rtype, inferred=False, **props):
        rels.append({"id": f"{a}|{rtype}|{b}", "from": a, "to": b, "type": rtype,
                     "inferred": inferred,
                     "properties": {k: v for k, v in props.items() if v not in (None, "")}})

    me = "STUDENT"
    node(me, "Mahasiswa", student.get("name", "Mahasiswa"), nama=student.get("name"))

    kampus = facts.get("kampus")
    if kampus in kb.institutions:
        inst = kb.institutions[kampus]
        node(kampus, "PerguruanTinggi", kampus, nama=inst["name"], jenis=inst["jenis"])
        rel(me, kampus, "KULIAH_DI")

    used: set[str] = set()
    for _, crit in kb.all_criteria():
        used |= {f for f, _ in _criterion_fields(crit)}
    for f in list(used):
        used |= set(kb.attributes[f].get("derived_from", []))

    derived_by = {d["derived"]: d["rule_id"] for d in trace}
    for f in sorted(used):
        attr = kb.attributes[f]
        value = facts.get(f)
        node("ATTR-" + f, "Atribut", attr["label"], id=f, tipe=attr["type"],
             konsep=attr.get("concept"), alias=", ".join(attr.get("aliases", [])),
             nilai=engine.fmt_value(kb, f, value) if value is not None else None)
        if value is None:
            rel(me, "ATTR-" + f, "BELUM_MENGISI")
        elif f in derived_by:
            rel(me, "ATTR-" + f, "PUNYA_NILAI", inferred=True,
                nilai=engine.fmt_value(kb, f, value), aturan=derived_by[f])
        else:
            rel(me, "ATTR-" + f, "PUNYA_NILAI", nilai=engine.fmt_value(kb, f, value))
        for src in attr.get("derived_from", []):
            rel("ATTR-" + src, "ATTR-" + f, "MENURUNKAN", aturan="R-D2..R-D4")
    if derived_by.get("jenis_pt") == "R-D1" and kampus in nodes:
        rel(kampus, "ATTR-jenis_pt", "MENURUNKAN", inferred=True, aturan="R-D1")

    for prog in kb.programs:
        node(prog["id"], "Program", prog["name"], penyelenggara=prog["provider"],
             manfaat=prog.get("benefit"),
             pendaftaran=f"{prog['period']['registration_start']} s.d. {prog['period']['registration_end']}")
        for crit in prog["criteria"]:
            ce = crit_eval.get(crit["id"], {})
            node(crit["id"], "Kriteria", crit["label"], id=crit["id"], status=ce.get("status"),
                 wajib=crit.get("mandatory", True), aturan=rule_text(crit, kb),
                 penjelasan=ce.get("message"), aturan_dijalankan=ce.get("fired"))
            for f, rtype in _criterion_fields(crit):
                rel(crit["id"], "ATTR-" + f, rtype)

    for ev in evaluations:
        scheme = kb.schemes[ev["scheme_id"]]
        node(scheme.id, "Skema", scheme.name, id=scheme.id, status=ev["eligibility"]["status"],
             kesimpulan=engine.STATUS_LABEL[ev["eligibility"]["status"]],
             aturan=ev["eligibility"]["rule_id"], penjelasan=ev["eligibility"]["explanation"])
        rel(scheme.program["id"], scheme.id, "PUNYA_SKEMA")
        for crit in scheme.criteria:
            rel(scheme.id, crit["id"], "PUNYA_KRITERIA")
        rel(me, scheme.id, ELIGIBILITY_REL[ev["eligibility"]["status"]], inferred=True,
            aturan=ev["eligibility"]["rule_id"])

    seen, unique = set(), []
    for r in rels:
        if r["id"] not in seen and r["from"] in nodes and r["to"] in nodes:
            seen.add(r["id"])
            unique.append(r)
    return {"nodes": list(nodes.values()), "relationships": unique}
