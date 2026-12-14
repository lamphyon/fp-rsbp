"""Ringkasan pendaftaran tanpa mengubah hasil inferensi yang disimpan di cache."""
from urllib.parse import urlsplit

from beasiswa.catalog.domain import official_url_for
from beasiswa.eligibility.models import AVAILABLE, FAIL, NA, PASS, UNKNOWN
from beasiswa.knowledge.models import KnowledgeBase
from beasiswa.utils.date_utils import fmt_date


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
            row = dict(label=label, state="pending", value="Lengkapi data kampus")
            conditions[key] = row
        else:
            status = criterion["status"]
            state = {PASS: "pass", FAIL: "fail", UNKNOWN: "pending"}[status]
            value = criterion["value"] or ("Terpenuhi" if status == PASS else "Tidak terpenuhi")
            if status == UNKNOWN:
                value = "Belum diisi" if criterion["missing"] else "Belum diketahui"
                if criterion["gate"] == "commitment":
                    value = "Belum dikonfirmasi"
            elif status == FAIL and criterion["gate"] == "preparable":
                state, value = "pending", "Perlu disiapkan"
            row = dict(label=label, state=state, value=value)
        rows.append(row)

    for group in ev["documents"]["groups"]:
        if group["order"] != 1:
            continue
        for item in group["items"]:
            if item["mandatory"]:
                ready = item["status"] == AVAILABLE
                rows.append(dict(label=item["name"], state="pass" if ready else "pending",
                                 value="Siap" if ready else "Belum ditandai siap"))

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
