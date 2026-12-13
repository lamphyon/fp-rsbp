"""Knowledge graph di Neo4j: model sederhana untuk dibaca manusia.

Empat label node:

    (:Mahasiswa)  profil mahasiswa; nilai profil disimpan sebagai properti
    (:Beasiswa)   satu skema beasiswa (program + kategori digabung)
    (:Syarat)     satu syarat dalam kalimat biasa, mis. "IPK minimal 3,30 (PTN)";
                  syarat yang sama persis (termasuk sifat/gerbangnya) digabung jadi satu node
    (:Dokumen)    dokumen yang perlu disiapkan, mis. "Surat Keterangan Tidak Mampu (SKTM)"

dan relasi:

    (:Beasiswa)-[:MEMBUTUHKAN {wajib, sifat}]->(:Syarat)
    (:Beasiswa)-[:MEMERLUKAN_DOKUMEN {wajib, kapan, tahap}]->(:Dokumen)   (kapan = nama tahap seleksi)
    (:Mahasiswa)-[:SUDAH_PUNYA]->(:Dokumen)            (dicentang sendiri oleh mahasiswa)
    (:Mahasiswa)-[:LOLOS | GAGAL | BELUM_DIISI | BELUM_DIKETAHUI {karena}]->(:Syarat)
    (:Mahasiswa)-[:COCOK | BELUM_PASTI | TIDAK_COCOK {penjelasan, aturan, kesiapan}]->(:Beasiswa)

Status selalu ada di relasi, bukan di node, karena hasilnya bergantung pada
mahasiswa. Relasi dari mahasiswa adalah hasil mesin inferensi Python
(engine.py); Neo4j hanya menyimpan dan menampilkannya. Syarat yang tidak
berlaku untuk mahasiswa (mis. ambang PTS bagi mahasiswa ITS) tidak diberi relasi.

build_graph() murni (tanpa database) sehingga bisa diuji; sync_*() menulisnya
ke Neo4j memakai driver resmi `neo4j`.
"""
from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Any

from . import engine
from .kb import KnowledgeBase

SCHEME_REL = {engine.ELIGIBLE: "COCOK", engine.UNDETERMINED: "BELUM_PASTI",
              engine.NOT_ELIGIBLE: "TIDAK_COCOK"}
RESULT_REL_TYPES = ["LOLOS", "GAGAL", "BELUM_DIISI", "BELUM_DIKETAHUI", *SCHEME_REL.values(),
                    "SUDAH_PUNYA"]
GATE_TO_SIFAT = {
    "fixed": "tetap",
    "preparable": "persiapan",
    "commitment": "komitmen",
}


# --------------------------------------------------------------- kalimat syarat
def _num(v) -> str:
    return f"{v:.2f}".replace(".", ",") if isinstance(v, float) else str(v)


def _fmt_thresh(field: str, v: Any, kb: KnowledgeBase) -> str:
    attr = kb.attributes.get(field, {})
    if attr.get("unit") == "idr" and isinstance(v, (int, float)):
        return engine.fmt_idr(v)
    if attr.get("options_from") and isinstance(v, str):
        return engine.fmt_value(kb, field, v)
    return _num(v)


def _condition_caption(cond: dict, kb: KnowledgeBase) -> str:
    field, op, v = cond.get("field"), cond["operator"], cond.get("value")
    label = kb.attributes.get(field, {}).get("label", field)
    short = {
        "ipk": "IPK",
        "ips_terakhir": "IPS terakhir",
        "toefl": "TOEFL",
        "ielts": "IELTS",
        "ukbi": "UKBI",
        "semester": "Semester",
        "sks_ditempuh": "Total SKS",
        "domisili_kota": "Domisili",
        "domisili_provinsi": "Provinsi domisili",
        "desil_dtks": "Desil DTKS",
        "penghasilan_ortu": "Penghasilan orang tua",
        "penghasilan_per_kapita": "Penghasilan per kapita",
        "akreditasi_kampus": "Akreditasi kampus",
        "akreditasi_prodi": "Akreditasi prodi",
        "rumpun_ilmu": "Rumpun ilmu",
        "nilai_rapor_sma": "Nilai rapor SMA",
        "skor_utbk": "Skor UTBK",
        "golongan_ukt": "Golongan UKT",
    }.get(field, label)
    if op == "gte":
        return f"{short} minimal {_fmt_thresh(field, v, kb)}"
    if op == "lte":
        return f"{short} maksimal {_fmt_thresh(field, v, kb)}"
    if op == "between":
        return f"{short} {v[0]}" if v[0] == v[1] else f"{short} {v[0]}–{v[1]}"
    if op == "in":
        vals = "/".join(_fmt_thresh(field, x, kb) for x in v)
        return f"{short} {vals}"
    if op == "eq":
        return f"{short} {_fmt_thresh(field, v, kb)}"
    if op == "is_true":
        return label
    if op == "is_false":
        return f"Tidak: {label.lower()}"
    if op == "no_overlap":
        excl = v.get("exclude_types")
        suffix = f", kecuali {', '.join(excl)}" if excl else ""
        return (f"Tidak menerima beasiswa lain ({engine.fmt_month(v['start'])} – "
                f"{engine.fmt_month(v['end'])}{suffix})")
    if op == "age_lte":
        return f"Usia maksimal {v['max']} tahun per {engine.fmt_date(v['reference_date'])}"
    if op == "level_gte":
        return f"{label.split(' (')[0]} minimal tingkat {v.replace('_', '/')}"
    return label


def criterion_caption(crit: dict, kb: KnowledgeBase) -> str:
    if crit["operator"] == "any_of":
        text = " atau ".join(_condition_caption(p, kb) for p in crit["parts"])
    elif crit["operator"] in ("in_known_list", "level_gte", "is_false"):
        text = crit["label"]
    else:
        text = _condition_caption(crit, kb)
    if "applies_when" in crit:
        text += f" ({crit['applies_when']['value']})"
    if crit.get("gate") == "commitment" and not text.lower().startswith(("bersedia", "berkomitmen")):
        text += " (komitmen)"
    if not crit.get("mandatory", True):
        text += " (nilai tambah)"
    return text


def _criterion_key(crit: dict) -> str:
    """Dua kriteria dianggap syarat yang sama bila kondisi dan gerbangnya identik."""
    keep = {k: crit.get(k) for k in ("field", "operator", "value", "applies_when", "mandatory")}
    keep["gate"] = crit.get("gate", "fixed")
    keep["parts"] = [{k: p.get(k) for k in ("field", "operator", "value")} for p in crit.get("parts", [])]
    return json.dumps(keep, sort_keys=True)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _clean(props: dict) -> dict:
    """Neo4j hanya menerima nilai primitif atau list primitif; None dibuang."""
    out = {}
    for k, v in props.items():
        if v is None or v == "" or v == []:
            continue
        out[k] = v if isinstance(v, (str, int, float, bool, list)) else str(v)
    return out


# ------------------------------------------------------------------ graph builder
def knowledge_graph(kb: KnowledgeBase) -> dict:
    """Bagian statis: node Beasiswa, node Syarat, dan relasi MEMBUTUHKAN."""
    syarat: dict[str, dict] = {}
    crit_to_syarat: dict[str, str] = {}
    by_key: dict[str, str] = {}
    for _, crit in kb.all_criteria():
        key = _criterion_key(crit)
        sifat = GATE_TO_SIFAT.get(crit.get("gate", "fixed"), "tetap")
        if key not in by_key:
            caption = criterion_caption(crit, kb)
            sid = "syarat-" + _slug(caption)
            assert sid not in syarat, f"dua syarat berbeda dengan kalimat sama: {caption}"
            by_key[key] = sid
            syarat[sid] = {"id": sid, "nama": caption, "sifat": sifat,
                           "aturan": engine.rule_text(crit, kb),
                           "kode": [], "sumber": []}
        sid = by_key[key]
        crit_to_syarat[crit["id"]] = sid
        syarat[sid]["kode"].append(crit["id"])
        for src in crit.get("source_ids", []):
            url = kb.sources[src].get("url") or kb.sources[src]["title"]
            if url not in syarat[sid]["sumber"]:
                syarat[sid]["sumber"].append(url)

    beasiswa, membutuhkan, memerlukan = [], [], []
    for scheme in kb.schemes.values():
        prog, per = scheme.program, scheme.period
        beasiswa.append(_clean({
            "id": scheme.id, "nama": scheme.name, "program": prog["name"],
            "penyelenggara": prog["provider"], "manfaat": prog.get("benefit"),
            "keterangan": scheme.description,
            "pendaftaran_mulai": per["registration_start"], "pendaftaran_selesai": per["registration_end"],
            "tahapan": [f"{st['order']}. {st['name']}" for st in scheme.stages],
            "sumber": [kb.sources[s].get("url") or kb.sources[s]["title"] for s in prog.get("source_ids", [])],
        }))
        for crit in scheme.criteria:
            sifat = GATE_TO_SIFAT.get(crit.get("gate", "fixed"), "tetap")
            membutuhkan.append({"beasiswa": scheme.id, "syarat": crit_to_syarat[crit["id"]],
                                "wajib": bool(crit.get("mandatory", True)), "sifat": sifat})
        stage = {st["id"]: st for st in scheme.stages}
        for req in scheme.document_requirements:
            st = stage[req["stage_id"]]
            memerlukan.append({"beasiswa": scheme.id, "dokumen": req["document_id"],
                               "wajib": bool(req.get("mandatory", True)), "kapan": st["name"],
                               "tahap": st["order"]})
    dokumen = [_clean({"id": d["id"], "nama": d["name"], "keterangan": d.get("description")})
               for d in kb.documents.values()]
    return {"beasiswa": beasiswa, "syarat": [_clean(s) for s in syarat.values()], "dokumen": dokumen,
            "membutuhkan": membutuhkan, "memerlukan": memerlukan, "crit_to_syarat": crit_to_syarat}


def student_graph(kb: KnowledgeBase, sid: str, student: dict, today: date | None = None,
                  static: dict | None = None) -> dict:
    """Bagian dinamis satu mahasiswa: node Mahasiswa dan relasi hasil inferensi."""
    static = static or knowledge_graph(kb)
    profile = student.get("profile", {})
    documents = student.get("documents") or {}
    commitments = student.get("commitments") or {}
    facts = {**profile, "documents": documents, "commitments": commitments}
    evals = engine.evaluate_all(facts, kb, today)
    node = _clean({
        "id": sid, "nama": student.get("name", sid),
        **{k: v for k, v in profile.items() if k in kb.attributes},
        **{k: v for k, v in commitments.items() if k in kb.attributes},
    })

    rels: dict[str, list[dict]] = {t: [] for t in RESULT_REL_TYPES}
    seen_syarat = set()
    for ev in evals:
        rel_type = SCHEME_REL[ev["eligibility"]["status"]]
        scheme_props = {
            "penjelasan": ev["eligibility"]["explanation"],
            "aturan": ev["eligibility"]["rule_id"],
            "data_kurang": [m["label"] for m in ev["missing_fields"]],
            "kesiapan": ev["readiness"]["status"],
        }
        rels[rel_type].append({
            "to": ev["scheme_id"],
            "props": _clean(scheme_props),
        })
        for c in ev["criteria"]:
            target = static["crit_to_syarat"][c["id"]]
            if target in seen_syarat or c["status"] == engine.NA:
                continue
            seen_syarat.add(target)
            if c["status"] == engine.PASS:
                rtype = "LOLOS"
            elif c["status"] == engine.FAIL:
                rtype = "GAGAL"
            elif c["missing"]:
                rtype = "BELUM_DIISI"
            else:
                rtype = "BELUM_DIKETAHUI"
            rels[rtype].append({"to": target, "props": _clean({
                "karena": c["message"], "aturan": c.get("fired"),
                "data": [engine.label_of(kb, m) for m in c["missing"]],
            })})
    rels["SUDAH_PUNYA"] = [{"to": did, "props": {}} for did, ok in documents.items()
                           if ok and did in kb.documents]
    return {"mahasiswa": node, "rels": rels}


def build_graph(kb: KnowledgeBase, students: dict[str, dict], today: date | None = None) -> dict:
    static = knowledge_graph(kb)
    return {"static": static,
            "students": [student_graph(kb, sid, st, today, static) for sid, st in students.items()]}


def graph_stats(graph: dict) -> dict:
    s = graph["static"]
    rels = (len(s["membutuhkan"]) + len(s["memerlukan"])
            + sum(len(v) for st in graph["students"] for v in st["rels"].values()))
    return {"nodes": len(s["beasiswa"]) + len(s["syarat"]) + len(s["dokumen"]) + len(graph["students"]),
            "relationships": rels, "beasiswa": len(s["beasiswa"]), "syarat": len(s["syarat"]),
            "dokumen": len(s["dokumen"]), "mahasiswa": len(graph["students"])}


# ------------------------------------------------------------------------ Neo4j
CONSTRAINTS = [
    "CREATE CONSTRAINT beasiswa_id IF NOT EXISTS FOR (n:Beasiswa) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT syarat_id IF NOT EXISTS FOR (n:Syarat) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT mahasiswa_id IF NOT EXISTS FOR (n:Mahasiswa) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT dokumen_id IF NOT EXISTS FOR (n:Dokumen) REQUIRE n.id IS UNIQUE",
]

Q_BEASISWA = "UNWIND $rows AS row MERGE (b:Beasiswa {id: row.id}) SET b = row"
Q_SYARAT = "UNWIND $rows AS row MERGE (s:Syarat {id: row.id}) SET s = row"
Q_MEMBUTUHKAN_RESET = "MATCH (:Beasiswa)-[r:MEMBUTUHKAN]->(:Syarat) DELETE r"
Q_MEMBUTUHKAN = """UNWIND $rows AS row
MATCH (b:Beasiswa {id: row.beasiswa}), (s:Syarat {id: row.syarat})
MERGE (b)-[r:MEMBUTUHKAN]->(s) SET r.wajib = row.wajib, r.sifat = row.sifat"""
Q_DOKUMEN = "UNWIND $rows AS row MERGE (d:Dokumen {id: row.id}) SET d = row"
Q_MEMERLUKAN_RESET = "MATCH (:Beasiswa)-[r:MEMERLUKAN_DOKUMEN]->(:Dokumen) DELETE r"
Q_MEMERLUKAN = """UNWIND $rows AS row
MATCH (b:Beasiswa {id: row.beasiswa}), (d:Dokumen {id: row.dokumen})
MERGE (b)-[r:MEMERLUKAN_DOKUMEN]->(d) SET r.wajib = row.wajib, r.kapan = row.kapan, r.tahap = row.tahap"""
Q_PRUNE_STATIC = """MATCH (n) WHERE (n:Beasiswa AND NOT n.id IN $beasiswa)
   OR (n:Syarat AND NOT n.id IN $syarat) OR (n:Dokumen AND NOT n.id IN $dokumen) DETACH DELETE n"""
Q_MAHASISWA = "MERGE (m:Mahasiswa {id: $node.id}) SET m = $node"
Q_RESULTS_RESET = "MATCH (m:Mahasiswa {id: $id})-[r]->() DELETE r"
Q_PRUNE_STUDENTS = "MATCH (m:Mahasiswa) WHERE NOT m.id IN $ids DETACH DELETE m"


def _q_result(rtype: str) -> str:
    assert rtype in RESULT_REL_TYPES  # tipe relasi tidak bisa jadi parameter Cypher
    return (f"UNWIND $rows AS row MATCH (m:Mahasiswa {{id: $id}}), (x {{id: row.to}}) "
            f"WHERE x:Syarat OR x:Beasiswa OR x:Dokumen CREATE (m)-[r:{rtype}]->(x) SET r = row.props")


def _write_static(session, static: dict):
    for q in CONSTRAINTS:
        session.run(q)
    session.run(Q_BEASISWA, rows=static["beasiswa"])
    session.run(Q_SYARAT, rows=static["syarat"])
    session.run(Q_MEMBUTUHKAN_RESET)
    session.run(Q_MEMBUTUHKAN, rows=static["membutuhkan"])
    session.run(Q_DOKUMEN, rows=static["dokumen"])
    session.run(Q_MEMERLUKAN_RESET)
    session.run(Q_MEMERLUKAN, rows=static["memerlukan"])
    session.run(Q_PRUNE_STATIC, beasiswa=[b["id"] for b in static["beasiswa"]],
                syarat=[s["id"] for s in static["syarat"]], dokumen=[d["id"] for d in static["dokumen"]])


def _write_student(session, sg: dict):
    sid = sg["mahasiswa"]["id"]
    session.run(Q_MAHASISWA, node=sg["mahasiswa"])
    session.run(Q_RESULTS_RESET, id=sid)
    for rtype, rows in sg["rels"].items():
        if rows:
            session.run(_q_result(rtype), id=sid, rows=rows)


def sync_all(driver, kb: KnowledgeBase, students: dict[str, dict], today: date | None = None,
             database: str | None = None) -> dict:
    """Tulis ulang seluruh graph: basis pengetahuan dan semua mahasiswa."""
    graph = build_graph(kb, students, today)
    with driver.session(database=database) as session:
        _write_static(session, graph["static"])
        for sg in graph["students"]:
            _write_student(session, sg)
        session.run(Q_PRUNE_STUDENTS, ids=list(students))
    return graph_stats(graph)


def sync_student(driver, kb: KnowledgeBase, sid: str, student: dict, today: date | None = None,
                 database: str | None = None):
    """Perbarui satu mahasiswa saja (dipanggil setiap profil disimpan)."""
    with driver.session(database=database) as session:
        _write_student(session, student_graph(kb, sid, student, today))


# ---------------------------------------------------------------- konfigurasi
def load_env(path: Path):
    """Baca KEY=VALUE dari .env ke os.environ (tanpa menimpa variabel yang sudah ada)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def settings() -> dict[str, Any] | None:
    uri = os.environ.get("NEO4J_URI")
    if not uri:
        return None
    return {"uri": uri, "user": os.environ.get("NEO4J_USERNAME") or os.environ.get("NEO4J_USER") or "neo4j",
            "password": os.environ.get("NEO4J_PASSWORD", ""),
            "database": os.environ.get("NEO4J_DATABASE") or None}


def connect(cfg: dict):
    from neo4j import GraphDatabase  # impor di sini: aplikasi tetap jalan tanpa paket neo4j
    driver = GraphDatabase.driver(cfg["uri"], auth=(cfg["user"], cfg["password"]))
    driver.verify_connectivity()
    return driver
