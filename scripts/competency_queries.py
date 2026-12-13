"""Menjawab 8 competency questions proposal untuk satu profil mahasiswa.

    python scripts/competency_queries.py
    python scripts/competency_queries.py profil-lengkap SCH-PTS-2026
"""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from beasiswa import engine  # noqa: E402
from beasiswa.kb import get_kb  # noqa: E402

S = engine.STATUS_LABEL


def main(student_id="contoh-proposal", scheme_id="SCH-BCAF-2026"):
    kb = get_kb()
    path = ROOT / "data" / "students.json"
    if not path.exists():
        path = ROOT / "data" / "seed_students.json"
    student = json.loads(path.read_text())["students"][student_id]
    facts = {
        **student["profile"],
        "documents": student.get("documents", {}),
        "commitments": student.get("commitments", {}),
    }
    today = date.today()
    evals = engine.evaluate_all(facts, kb, today)
    ev = engine.evaluate_scheme(kb.schemes[scheme_id], facts, kb, today)

    print(f"Profil: {student['name']}  |  Skema terpilih: {ev['scheme_name']}")
    print(f"Status: {S[ev['eligibility']['status']]}  |  Kesiapan: {S[ev['readiness']['status']]}\n")
    print("CQ1. Beasiswa yang kriterianya terpenuhi (dan status kesiapan):")
    for e in evals:
        readiness_txt = f" — {S[e['readiness']['status']]}" if e["eligibility"]["status"] == engine.ELIGIBLE else ""
        print(f"   - {e['scheme_name']}: {S[e['eligibility']['status']]}{readiness_txt}")
    print("\nCQ2. Kriteria yang sudah terpenuhi:")
    for c in ev["passed"]:
        print(f"   - {c['label']}: {c['message']}")
    print("\nCQ3. Kriteria wajib yang gagal beserta ambangnya:")
    for c in ev["failed"] or [{"label": "(tidak ada)", "message": "", "threshold": ""}]:
        print(f"   - {c['label']} [{c['threshold']}] {c['message']}")
    print("\nCQ4. Informasi profil tetap yang masih dibutuhkan:")
    for f in ev["missing_fields"] or [{"label": "(tidak ada)"}]:
        print(f"   - {f['label']}")
    print("\nCQ5 & CQ6. Dokumen per tahap (sudah ada / perlu disiapkan):")
    for g in ev["documents"]["groups"] or [{"kapan": "(tidak ada dokumen dipersyaratkan)", "items": []}]:
        print(f"   Tahap {g.get('order', '-')}: {g['kapan']}")
        for i in g["items"]:
            print(f"     - {i['name']}{'' if i['mandatory'] else ' (opsional)'}: {S[i['status']]}")
    if ev["commitments"]:
        print("\nKomitmen khusus program:")
        for c in ev["commitments"]:
            print(f"   - {c['label']}: {S[c['status']]} ({c['message']})")
    if ev["preparation"]["items"]:
        print("\nRingkasan persiapan yang masih perlu dilengkapi:")
        for item in ev["preparation"]["items"]:
            print(f"   - [{item['kind']}] {item['label']} ({item['detail']})")
    print("\nCQ7. Ubah profil/checklist dokumen/komitmen di aplikasi web; perubahan hasil ditampilkan otomatis"
          " (lihat engine.diff_evaluations).")
    print("\nCQ8. Dasar pemeriksaan:")
    p = ev["period"]
    print(f"   Periode {p['name']} ({p['registration_start']} s.d. {p['registration_end']},"
          f" {p['registration_status'].lower()})")
    for sid in ev["source_ids"]:
        s = kb.sources[sid]
        print(f"   - {s['title']} ({s['published']}) {s['url'] or '[URL belum diisi]'} [{s['verification']}]")


if __name__ == "__main__":
    main(*sys.argv[1:3])
