"""Mesin inferensi berbasis aturan produksi.

Alur untuk satu mahasiswa dan satu skema beasiswa:

1. normalize_profile  : masukan formulir -> fakta bertipe (None = belum diketahui)
2. derive             : forward chaining aturan derivasi (R-D*) sampai tidak ada fakta baru
3. evaluate_criterion : aturan kriteria (R-C*) -> PASS / FAIL / UNKNOWN / NOT_APPLICABLE
4. conclude           : aturan kesimpulan (R-E*) dengan resolusi konflik berdasarkan prioritas
5. evaluate_documents : aturan dokumen (R-DOC*) -> checklist dokumen per tahap seleksi

Setiap langkah mencatat aturan yang dijalankan sehingga hasil dapat dijelaskan
dan ditelusuri ke sumber pengumuman resmi.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from .kb import KnowledgeBase, Scheme

PASS, FAIL, UNKNOWN, NA = "PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE"
ELIGIBLE, NOT_ELIGIBLE, UNDETERMINED = "ELIGIBLE", "NOT_ELIGIBLE", "UNDETERMINED"
AVAILABLE, MISSING = "AVAILABLE", "MISSING"
COMPLETE, INCOMPLETE = "COMPLETE", "INCOMPLETE"
READY, DOCS_INCOMPLETE, NOT_READY = "READY", "DOCS_INCOMPLETE", "NOT_READY"

STATUS_LABEL = {
    PASS: "Terpenuhi",
    FAIL: "Tidak terpenuhi",
    UNKNOWN: "Belum diketahui",
    NA: "Tidak berlaku",
    ELIGIBLE: "Memenuhi kriteria",
    NOT_ELIGIBLE: "Tidak memenuhi kriteria",
    UNDETERMINED: "Belum dapat dipastikan",
    AVAILABLE: "Sudah ada",
    MISSING: "Perlu disiapkan",
    COMPLETE: "Lengkap",
    INCOMPLETE: "Belum lengkap",
    READY: "Siap mendaftar",
    DOCS_INCOMPLETE: "Layak, dokumen belum lengkap",
    NOT_READY: "Belum dapat mendaftar",
}

MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
          "Agustus", "September", "Oktober", "November", "Desember"]

OP_SYMBOL = {"gte": "≥", "lte": "≤", "eq": "=", "in": "∈", "in_known_list": "∈"}


# formatting untuk f
def fmt_month(ym: str) -> str:
    if ym == "9999-12":
        return "sekarang"
    y, m = ym.split("-")
    return f"{MONTHS[int(m) - 1]} {y}"


def fmt_date(iso: str | None) -> str:
    if not iso:
        return "—"
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def fmt_value(kb: KnowledgeBase, field: str, value: Any) -> str:
    if value is None:
        return "belum diisi"
    attr = kb.attributes.get(field, {})
    t = attr.get("type")
    if t == "float":
        return f"{float(value):.2f}".replace(".", ",")
    if t == "bool":
        return "ya" if value else "tidak"
    if t == "level":
        return str(value).replace("_", "/")
    if t == "date":
        return fmt_date(value)
    if t == "month":
        return fmt_month(value)
    if t == "periods":
        if not value:
            return "tidak ada"
        return "; ".join(f"{fmt_month(p['start'])} – {fmt_month(p['end'])}" for p in value)
    if isinstance(value, list):
        return "/".join(str(v) for v in value)
    return str(value)


def label_of(kb: KnowledgeBase, field: str) -> str:
    return kb.attributes.get(field, {}).get("label", field)


# ------------------------------------------------------------ 1. normalisasi
def _to_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        s = v.strip().lower()
        if s in {"ya", "true", "1", "yes", "on"}:
            return True
        if s in {"tidak", "false", "0", "no", "off"}:
            return False
    return None


def normalize_profile(raw: dict, kb: KnowledgeBase) -> dict:
    """Ubah masukan mentah menjadi fakta bertipe. Nilai kosong/tidak valid -> None."""
    facts: dict[str, Any] = {}
    for fid, attr in kb.attributes.items():
        if attr.get("derived"):
            facts[fid] = None
            continue
        v = raw.get(fid)
        if v is None or (isinstance(v, str) and v.strip() == ""):
            facts[fid] = None
            continue
        t = attr["type"]
        try:
            if t == "int":
                v = int(v)
            elif t == "float":
                v = round(float(str(v).replace(",", ".")), 2)
            elif t == "bool":
                v = _to_bool(v)
            elif t == "date":
                v = date.fromisoformat(str(v)).isoformat()
            elif t == "month":
                v = str(v)[:7]
                int(v[:4]), int(v[5:7])
            elif t in {"enum", "level"}:
                v = str(v)
                allowed = attr.get("options") or kb.levels.get(attr.get("scale", ""), [])
                if v not in allowed:
                    v = None
        except (TypeError, ValueError):
            v = None
        if v is not None and t in {"int", "float"}:
            lo, hi = attr.get("min"), attr.get("max")
            if (lo is not None and v < lo) or (hi is not None and v > hi):
                v = None
        facts[fid] = v
    return facts


# derivasi
def _cond_holds(cond: dict, facts: dict) -> bool:
    v = facts.get(cond["field"])
    op = cond["operator"]
    if op == "is_missing":
        return v is None
    if op == "is_known":
        return v is not None
    if op == "is_true":
        return v is True
    if op == "is_false":
        return v is False
    raise ValueError(f"operator derivasi tidak dikenal: {op}")


def _fill_template(tpl, facts):
    if isinstance(tpl, str) and tpl.startswith("$"):
        return facts.get(tpl[1:])
    if isinstance(tpl, list):
        return [_fill_template(t, facts) for t in tpl]
    if isinstance(tpl, dict):
        return {k: _fill_template(v, facts) for k, v in tpl.items()}
    return tpl


def derive(facts: dict, kb: KnowledgeBase) -> tuple[dict, list[dict]]:
    """Forward chaining: jalankan aturan derivasi sampai tidak ada fakta baru."""
    facts = dict(facts)
    trace: list[dict] = []
    fired: set[str] = set()
    changed = True
    while changed: # loop sampai tidak ada fakta baru
        changed = False
        for rule in kb.rules["derivation_rules"]:
            if rule["id"] in fired:
                continue
            if not all(_cond_holds(c, facts) for c in rule["if"]):
                continue
            then = rule["then"]
            target = then["set"]
            if "lookup" in then:
                lk = then["lookup"]
                coll = getattr(kb, lk["collection"])
                item = coll.get(facts.get(lk["key_field"]))
                value = item.get(lk["attribute"]) if item else None
            elif "template" in then:
                value = _fill_template(then["template"], facts)
            else:
                value = then["value"]
            fired.add(rule["id"])
            if value is None or facts.get(target) == value:
                continue
            facts[target] = value
            trace.append({
                "rule_id": rule["id"],
                "description": rule["description"],
                "derived": target,
                "value": fmt_value(kb, target, value),
            })
            changed = True
    return facts, trace


# evaluasi kriteria karena kriteria bisa gabungan (any_of) dan ada syarat keberlakuan (applies_when)
def _missing_inputs(kb: KnowledgeBase, field: str, facts: dict) -> list[str]:
    attr = kb.attributes.get(field, {})
    if attr.get("derived"):
        for src in attr.get("derived_from", []):
            if facts.get(src) is None:
                return [src]
        return attr.get("derived_from", [])[:1]
    return [field]


def _overlaps(a_start: str, a_end: str, b_start: str, b_end: str) -> bool:
    return a_start <= b_end and b_start <= a_end


def _age_at(birth: str, ref: str) -> int:
    b, r = date.fromisoformat(birth), date.fromisoformat(ref)
    return r.year - b.year - ((r.month, r.day) < (b.month, b.day))


def eval_condition(cond: dict, facts: dict, kb: KnowledgeBase) -> dict:
    """Evaluasi satu kondisi atomik. Mengembalikan status dan kalimat penjelasan."""
    field, op, t = cond["field"], cond["operator"], cond.get("value")
    v = facts.get(field)
    label = label_of(kb, field)
    if v is None:
        return {"status": UNKNOWN, "missing": _missing_inputs(kb, field, facts),
                "message": f"{label} belum diisi sehingga syarat ini belum dapat diperiksa."}

    fv = fmt_value(kb, field, v)
    ft = (lambda x: fmt_value(kb, field, x))

    if op == "gte":
        ok = v >= t
        msg = (f"{label} {fv} memenuhi batas minimum {ft(t)}." if ok
               else f"{label} {fv} berada di bawah batas minimum {ft(t)}.")
    elif op == "lte":
        ok = v <= t
        msg = (f"{label} {fv} tidak melebihi batas maksimum {ft(t)}." if ok
               else f"{label} {fv} melebihi batas maksimum {ft(t)}.")
    elif op == "between":
        lo, hi = t
        ok = lo <= v <= hi
        rng = f"{lo}" if lo == hi else f"{lo}-{hi}"
        msg = (f"{label} {fv} berada dalam rentang {rng}." if ok
               else f"{label} {fv} berada di luar rentang {rng}.")
    elif op == "eq":
        ok = v == t
        msg = (f"{label}: {fv}, sesuai ketentuan." if ok
               else f"{label}: {fv}, sedangkan ketentuan mensyaratkan {ft(t)}.")
    elif op == "in":
        ok = v in t
        msg = (f"{label}: {fv}, termasuk yang diizinkan ({'/'.join(t)})." if ok
               else f"{label}: {fv}, tidak termasuk yang diizinkan ({'/'.join(t)}).")
    elif op == "in_known_list":
        if v in t:
            ok = True
            msg = f"{label} {fv} tercatat dalam daftar mitra pada basis pengetahuan."
        else:
            return {"status": UNKNOWN, "missing": [],
                    "message": (f"{label} {fv} tidak tercatat dalam daftar mitra pada basis "
                                "pengetahuan. Daftar tersebut tidak lengkap, sehingga statusnya "
                                "belum diketahui (bukan otomatis gagal).")}
    elif op == "is_true":
        ok = v is True
        msg = (f"{label}: ya." if ok else f"{label}: tidak, sedangkan syarat mewajibkan 'ya'.")
    elif op == "is_false":
        ok = v is False
        msg = (f"{label}: tidak." if ok else f"{label}: ya, sedangkan syarat mewajibkan 'tidak'.")
    elif op == "no_overlap":
        win = f"{fmt_month(t['start'])} – {fmt_month(t['end'])}"
        clash = [p for p in v if _overlaps(p["start"], p["end"], t["start"], t["end"])]
        ok = not clash
        if ok:
            msg = ("Tidak menerima beasiswa lain." if not v else
                   f"Beasiswa lain ({fv}) tidak beririsan dengan periode terlarang {win}.")
        else:
            p = clash[0]
            msg = (f"Beasiswa lain ({fmt_month(p['start'])} – {fmt_month(p['end'])}) beririsan "
                   f"dengan periode terlarang {win}.")
    elif op == "age_lte":
        age = _age_at(v, t["reference_date"])
        ok = age <= t["max"]
        msg = (f"Usia per {fmt_date(t['reference_date'])} adalah {age} tahun "
               f"({'tidak melebihi' if ok else 'melebihi'} batas {t['max']} tahun).")
    elif op == "level_gte":
        scale = kb.levels[kb.attributes[field]["scale"]]
        ok = scale.index(v) >= scale.index(t)
        msg = (f"{label}: tingkat {fv}, {'memenuhi' if ok else 'belum memenuhi'} "
               f"minimal tingkat {ft(t)}.")
    else:
        raise ValueError(f"operator tidak dikenal: {op}")
    return {"status": PASS if ok else FAIL, "missing": [], "message": msg}


def _condition_text(cond: dict, kb: KnowledgeBase) -> str:
    field, op, t = cond.get("field"), cond["operator"], cond.get("value")
    if op == "any_of":
        return "(" + " OR ".join(_condition_text(p, kb) for p in cond["parts"]) + ")"
    if op in {"gte", "lte", "eq"}:
        return f"{field} {OP_SYMBOL[op]} {fmt_value(kb, field, t)}"
    if op in {"in", "in_known_list"}:
        return f"{field} ∈ {{{', '.join(t)}}}"
    if op == "between":
        return f"{t[0]} ≤ {field} ≤ {t[1]}"
    if op == "is_true":
        return f"{field} = ya"
    if op == "is_false":
        return f"{field} = tidak"
    if op == "no_overlap":
        return f"{field} tidak beririsan [{t['start']} … {t['end']}]"
    if op == "age_lte":
        return f"usia({field}, {t['reference_date']}) ≤ {t['max']}"
    if op == "level_gte":
        return f"{field} ≥ tingkat {t}"
    return op


def rule_text(crit: dict, kb: KnowledgeBase) -> str:
    cond = _condition_text(crit, kb)
    if "applies_when" in crit:
        cond = f"{_condition_text(crit['applies_when'], kb)} AND {cond}"
    return f"IF {cond} THEN {crit['id']} = TERPENUHI"


def evaluate_criterion(crit: dict, facts: dict, kb: KnowledgeBase) -> dict:
    result = {
        "id": crit["id"],
        "label": crit["label"],
        "type": crit.get("type"),
        "mandatory": crit.get("mandatory", True),
        "field": crit.get("field"),
        "value": fmt_value(kb, crit["field"], facts.get(crit["field"])) if crit.get("field") else None,
        "threshold": _condition_text(crit, kb),
        "rule": rule_text(crit, kb),
        "note": crit.get("note"),
        "source_ids": crit.get("source_ids", []),
        "parts": [],
        "missing": [],
    }

    # R-C1 / R-C2: syarat keberlakuan
    if "applies_when" in crit:
        cond = eval_condition(crit["applies_when"], facts, kb)
        aw_label = label_of(kb, crit["applies_when"]["field"])
        if cond["status"] == FAIL:
            result.update(status=NA, fired="R-C1",
                          message=f"Tidak berlaku: kriteria ini hanya untuk {aw_label} = "
                                  f"{crit['applies_when']['value']}.")
            return result
        if cond["status"] == UNKNOWN:
            result.update(status=UNKNOWN, fired="R-C2", missing=cond["missing"],
                          message=f"{aw_label} belum diketahui sehingga ambang yang berlaku "
                                  "belum dapat ditentukan.")
            return result

    # R-C5: kriteria gabungan dengan logika tiga nilai
    if crit["operator"] == "any_of":
        parts = []
        for p in crit["parts"]:
            r = eval_condition(p, facts, kb)
            parts.append({"id": p["id"], "label": p["label"], **r,
                          "value": fmt_value(kb, p["field"], facts.get(p["field"]))})
        statuses = [p["status"] for p in parts]
        if PASS in statuses:
            status = PASS
            msg = "Terpenuhi karena minimal satu bagian terpenuhi: " + "; ".join(
                p["message"] for p in parts if p["status"] == PASS)
        elif all(s == FAIL for s in statuses):
            status = FAIL
            msg = "Tidak terpenuhi karena semua bagian gagal: " + " ".join(p["message"] for p in parts)
        else:
            status = UNKNOWN
            msg = ("Belum ada bagian yang terpenuhi dan sebagian data masih kosong: "
                   + " ".join(p["message"] for p in parts))
        missing = [m for p in parts if p["status"] == UNKNOWN for m in p["missing"]]
        result.update(status=status, fired="R-C5", message=msg, parts=parts, missing=missing)
        return result

    # R-C2 / R-C3 / R-C4
    cond = eval_condition(crit, facts, kb)
    fired = {UNKNOWN: "R-C2", PASS: "R-C3", FAIL: "R-C4"}[cond["status"]]
    result.update(status=cond["status"], fired=fired, message=cond["message"], missing=cond["missing"])
    return result


# ------------------------------------------------------------ 4. kesimpulan
def conclude(results: list[dict], kb: KnowledgeBase) -> dict:
    mandatory = [r["status"] for r in results if r["mandatory"]]
    for rule in sorted(kb.rules["eligibility_rules"], key=lambda r: r["priority"]):
        cond = rule["if"]
        ok = True
        if "any_mandatory" in cond:
            ok &= cond["any_mandatory"] in mandatory
        if "no_mandatory" in cond:
            ok &= cond["no_mandatory"] not in mandatory
        if "all_mandatory_in" in cond:
            ok &= all(s in cond["all_mandatory_in"] for s in mandatory)
        if ok:
            return {"status": rule["then"], "rule_id": rule["id"], "explanation": rule["explanation"]}
    raise RuntimeError("tidak ada aturan kesimpulan yang cocok")


# -------------------------------------------------------------- 5. dokumen
def evaluate_documents(scheme: Scheme, documents: dict, kb: KnowledgeBase) -> dict:
    """Checklist dokumen per tahap seleksi. `documents` = {id dokumen: True bila sudah punya}.

    Status hanya menunjukkan pengakuan mahasiswa bahwa dokumen sudah ada; isi dan
    keabsahannya tidak diperiksa. Dokumen tidak memengaruhi kesimpulan kelayakan.
    """
    groups = []
    for st in scheme.stages:
        items = []
        for req in scheme.document_requirements:
            if req["stage_id"] != st["id"]:
                continue
            doc = kb.documents[req["document_id"]]
            status = AVAILABLE if documents.get(doc["id"]) else MISSING
            items.append({
                "requirement_id": req["id"], "document_id": doc["id"], "name": doc["name"],
                "description": doc.get("description", ""), "mandatory": req.get("mandatory", True),
                "status": status, "fired": "R-DOC1" if status == AVAILABLE else "R-DOC2",
                "source_ids": req.get("source_ids", []),
            })
        missing = [i["name"] for i in items if i["mandatory"] and i["status"] == MISSING]
        groups.append({
            "id": st["id"], "order": st["order"], "kapan": st["name"], "start": st.get("start"),
            "end": st.get("end"), "description": st.get("description", ""),
            "source_ids": st.get("source_ids", []), "items": items, "missing": missing,
            "status": INCOMPLETE if missing else COMPLETE,
        })
    mandatory = [i for g in groups for i in g["items"] if i["mandatory"]]
    missing = [i for i in mandatory if i["status"] == MISSING]
    return {"groups": groups, "status": INCOMPLETE if missing else COMPLETE,
            "fired": "R-DOC3", "required_count": len(mandatory), "missing_count": len(missing)}


#  kesiapan daftar
def conclude_readiness(eligibility: str, documents: str, kb: KnowledgeBase) -> dict:
    """Gabungkan kesimpulan kelayakan dan status dokumen (R-R*), aturan pertama yang cocok menang.

    Kelayakan tetap murni dari kriteria; kesiapan menjawab "apakah sudah bisa mendaftar".
    """
    actual = {"eligibility": eligibility, "documents": documents}
    for rule in sorted(kb.rules["readiness_rules"], key=lambda r: r["priority"]):
        if all(actual[k] == v for k, v in rule["if"].items()):
            return {"status": rule["then"], "rule_id": rule["id"], "explanation": rule["explanation"]}
    raise RuntimeError("tidak ada aturan kesiapan yang cocok")


def documents_of(profile: dict) -> dict:
    return profile.get("documents") or {}


# ---------------------------------------------------------- orkestrasi
def registration_status(period: dict, today: date) -> str:
    start = date.fromisoformat(period["registration_start"])
    end = date.fromisoformat(period["registration_end"])
    if today < start:
        return "Belum dibuka"
    if today > end:
        return "Ditutup"
    return "Dibuka"


def evaluate_scheme(scheme: Scheme, profile: dict, kb: KnowledgeBase,
                    today: date | None = None) -> dict:
    today = today or date.today()
    facts = normalize_profile(profile, kb)
    facts, derivations = derive(facts, kb)
    results = [evaluate_criterion(c, facts, kb) for c in scheme.criteria]
    conclusion = conclude(results, kb)
    docs = evaluate_documents(scheme, documents_of(profile), kb)
    readiness = conclude_readiness(conclusion["status"], docs["status"], kb)

    missing: list[str] = []
    for r in results:
        if r["mandatory"] and r["status"] == UNKNOWN:
            for m in r["missing"]:
                if m not in missing:
                    missing.append(m)

    source_ids: list[str] = []
    for sid in [*scheme.program.get("source_ids", []), *scheme.period.get("source_ids", []),
                *(s for r in results for s in r["source_ids"])]:
        if sid not in source_ids:
            source_ids.append(sid)

    by = lambda st: [r for r in results if r["status"] == st]
    return {
        "scheme_id": scheme.id,
        "scheme_name": scheme.name,
        "scheme_description": scheme.description,
        "program_id": scheme.program["id"],
        "program_name": scheme.program["name"],
        "provider": scheme.program["provider"],
        "benefit": scheme.program.get("benefit"),
        "period": {**scheme.period,
                   "registration_status": registration_status(scheme.period, today)},
        "eligibility": conclusion,
        "readiness": readiness,
        "criteria": results,
        "passed": by(PASS),
        "failed": [r for r in by(FAIL) if r["mandatory"]],
        "unknown": [r for r in by(UNKNOWN) if r["mandatory"]],
        "missing_fields": [{"field": m, "label": label_of(kb, m)} for m in missing],
        "documents": docs,
        "derivations": derivations,
        "source_ids": source_ids,
    }


ELIGIBILITY_ORDER = {ELIGIBLE: 0, UNDETERMINED: 1, NOT_ELIGIBLE: 2}


def evaluate_all(profile: dict, kb: KnowledgeBase, today: date | None = None) -> list[dict]:
    evals = [evaluate_scheme(s, profile, kb, today) for s in kb.schemes.values()]
    return sorted(evals, key=lambda e: (ELIGIBILITY_ORDER[e["eligibility"]["status"]],
                                        len(e["failed"]), len(e["unknown"]), e["scheme_name"]))


def diff_evaluations(before: list[dict], after: list[dict]) -> list[dict]:
    """Bandingkan hasil sebelum dan sesudah profil atau checklist dokumen diperbarui (CQ7)."""
    prev = {e["scheme_id"]: e for e in before}
    changes = []
    for e in after:
        b = prev.get(e["scheme_id"])
        if not b:
            continue
        crit_before = {c["id"]: c["status"] for c in b["criteria"]}
        crit_changes = [
            {"id": c["id"], "label": c["label"], "before": crit_before.get(c["id"]), "after": c["status"]}
            for c in e["criteria"] if crit_before.get(c["id"]) != c["status"]
        ]
        doc_before = {i["requirement_id"]: i["status"]
                      for g in b["documents"]["groups"] for i in g["items"]}
        doc_changes = [
            {"name": i["name"], "kapan": g["kapan"], "before": doc_before.get(i["requirement_id"]),
             "after": i["status"]}
            for g in e["documents"]["groups"] for i in g["items"]
            if doc_before.get(i["requirement_id"]) != i["status"]
        ]
        if (b["eligibility"]["status"] != e["eligibility"]["status"] or crit_changes or doc_changes):
            changes.append({
                "scheme_id": e["scheme_id"], "scheme_name": e["scheme_name"],
                "before": b["eligibility"]["status"], "after": e["eligibility"]["status"],
                "criteria": crit_changes, "documents": doc_changes,
            })
    return changes
