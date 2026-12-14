"""Ringkasan pendaftaran tanpa mengubah hasil inferensi yang disimpan di cache."""
from __future__ import annotations

from urllib.parse import urlsplit

from beasiswa.catalog.domain import official_url_for
from beasiswa.eligibility.models import AVAILABLE, FAIL, NA, PASS, UNKNOWN
from beasiswa.knowledge.models import KnowledgeBase
from beasiswa.utils.date_utils import fmt_date


def _pick_editable_field(criterion: dict, kb: KnowledgeBase) -> tuple[str | None, str | None]:
    """Tentukan jenis aksi ('attribute' atau 'commitment') dan ID field yang dapat diisi langsung."""
    field = criterion.get("field")
    missing = criterion.get("missing") or []

    if criterion.get("gate") == "commitment" and field and field in kb.attributes:
        return "commitment", field

    for fid in missing:
        attr = kb.attributes.get(fid)
        if attr and not attr.get("derived") and attr.get("tier") in ("core", "additional"):
            return "attribute", fid

    if field and field in kb.attributes:
        attr = kb.attributes[field]
        if not attr.get("derived") and attr.get("tier") in ("core", "additional"):
            return "attribute", field
    return None, None


def registration_card(ev: dict, kb: KnowledgeBase) -> dict:
    rows = []
    conditions = {}
    rules = {rule["id"]: rule for rule in kb.schemes[ev["scheme_id"]].criteria}
    for criterion in ev["criteria"]:
        if not criterion["mandatory"] or criterion["status"] == NA:
            continue
        label = criterion["label"]
        field = criterion["field"]
        rule = rules[criterion["id"]]
        campus = rule.get("applies_when", {})
        by_campus = campus.get("field") == "jenis_pt" and field in ("ipk", "ips_terakhir")
        if by_campus:
            name = "IPK" if field == "ipk" else "IPS terakhir"
            minimum = format(rule["value"], ".2f").replace(".", ",")
            label = f"{name} minimal {minimum} untuk {campus['value']}"
        # Ambang PTN dan PTS adalah pilihan, bukan dua kewajiban.
        if by_campus and "kampus" in criterion["missing"]:
            key = (field, tuple(criterion["missing"]))
            if key in conditions:
                conditions[key]["label"] += " atau " + label
                continue
            row = dict(
                label=label,
                state="pending",
                value="Lengkapi data kampus",
                action_kind="attribute",
                action_field="kampus",
                action_label=kb.attributes["kampus"]["label"],
            )
            conditions[key] = row
        else:
            status = criterion["status"]
            state = {PASS: "pass", FAIL: "fail", UNKNOWN: "pending"}[status]
            value = criterion["value"] or ("Terpenuhi" if status == PASS else "Tidak terpenuhi")
            action_kind = None
            action_field = None
            action_label = None
            if status == UNKNOWN:
                value = "Belum diisi" if criterion["missing"] else "Belum diketahui"
                if criterion["gate"] == "commitment":
                    value = "Belum dikonfirmasi"
                action_kind, action_field = _pick_editable_field(criterion, kb)
                if action_field and action_field in kb.attributes:
                    action_label = kb.attributes[action_field]["label"]
            elif status == FAIL and criterion["gate"] == "preparable":
                state, value = "pending", "Perlu disiapkan"
                action_kind, action_field = _pick_editable_field(criterion, kb)
                if action_field and action_field in kb.attributes:
                    action_label = kb.attributes[action_field]["label"]
            row = dict(
                label=label,
                state=state,
                value=value,
                action_kind=action_kind,
                action_field=action_field,
                action_label=action_label,
            )
        rows.append(row)

    for group in ev["documents"]["groups"]:
        if group["order"] != 1:
            continue
        for item in group["items"]:
            if item["mandatory"]:
                ready = item["status"] == AVAILABLE
                rows.append(dict(
                    label=item["name"],
                    state="pass" if ready else "pending",
                    value="Siap" if ready else "Belum ditandai siap",
                    action_kind=None if ready else "document",
                    action_field=None if ready else item["document_id"],
                    action_label=None if ready else item["name"],
                ))

    rank = {"fail": 0, "pending": 1, "pass": 2}
    rows.sort(key=lambda row: rank[row["state"]])
    period = ev["period"]
    status = period["registration_status"]
    if ev["verification"]["status"] != "terverifikasi":
        schedule, action = "Jadwal belum terverifikasi", "Cek Situs Resmi"
    elif status == "Dibuka":
        schedule = "Pendaftaran sampai " + fmt_date(period["registration_end"])
        action = "Daftar Sekarang"
    elif status == "Belum dibuka":
        schedule = "Pendaftaran mulai " + fmt_date(period["registration_start"])
        action = "Lihat Informasi"
    else:
        schedule = "Pendaftaran ditutup pada " + fmt_date(period["registration_end"])
        action = "Lihat Pengumuman"

    program = kb.program_of(ev["scheme_id"])
    url = (program.get("registration_url") if action == "Daftar Sekarang" else None)
    url = url or program.get("portal_url") or official_url_for(ev, kb)
    try:
        parsed = urlsplit(url or "")
        host = parsed.hostname if parsed.scheme in ("http", "https") else None
    except ValueError:
        host = None
    return dict(rows=rows, passed=sum(r["state"] == "pass" for r in rows),
                schedule=schedule, action=action, url=url if host else None, host=host)


def quick_fill_catalog_meta(kb: KnowledgeBase) -> dict:
    """Metadata ringan atribut & dokumen untuk membangun input modal '+ Isi' di browser."""
    attrs: dict[str, dict] = {}
    for fid, attr in kb.attributes.items():
        if attr.get("derived"):
            continue
        entry: dict = {
            "id": fid,
            "label": attr["label"],
            "type": attr.get("type", "bool"),
            "tier": attr.get("tier", "core"),
            "help": attr.get("help", ""),
            "unit": attr.get("unit", ""),
            "min": attr.get("min"),
            "max": attr.get("max"),
        }
        if attr.get("type") == "enum":
            opts = []
            if attr.get("options_from"):
                coll = getattr(kb, attr["options_from"], {})
                for oid, item in coll.items():
                    opts.append({"value": oid, "label": item["name"]})
                other_lbl = (
                    "Perguruan tinggi lain" if fid == "kampus"
                    else ("Program studi lain" if fid == "prodi" else "Kota/kabupaten lain")
                )
                opts.append({"value": "LAINNYA", "label": other_lbl})
            else:
                for o in attr.get("options", []):
                    opts.append({"value": o, "label": o.replace("_", " ")})
            entry["options"] = opts
        elif attr.get("type") == "level":
            entry["options"] = [
                {"value": o, "label": o.replace("_", "/").replace("tidak/ada", "tidak ada")}
                for o in kb.levels.get(attr.get("scale", ""), [])
            ]
        attrs[fid] = entry

    docs = {
        did: {"id": did, "label": d["name"], "help": d.get("description", "")}
        for did, d in kb.documents.items()
    }
    return {"attributes": attrs, "documents": docs}
