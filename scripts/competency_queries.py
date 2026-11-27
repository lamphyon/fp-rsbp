"""Menjawab 8 competency questions proposal untuk satu profil mahasiswa.

    python scripts/competency_queries.py                    # profil 'contoh-proposal'
    python scripts/competency_queries.py ipk-315 SCH-SB-2025
"""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from beasiswa import engine  # noqa: E402
from beasiswa.kb import get_kb  # noqa: E402

S = engine.STATUS_LABEL


def main(student_id="contoh-proposal", scheme_id="SCH-BCAF-2026"):
    kb = get_kb()
    path = ROOT / "data" / "students.json"
    if not path.exists():
        path = ROOT / "data" / "seed_students.json"
    student = json.loads(path.read_text())["students"][student_id]
    facts = {**student["profile"], "documents": student.get("documents", {})}
    today = date.today()
    evals = engine.evaluate_all(facts, kb, today)
    ev = engine.evaluate_scheme(kb.schemes[scheme_id], facts, kb, today)

    print(f"Profil: {student['name']}  |  Skema terpilih: {ev['scheme_name']}\n")
    print("CQ1. Beasiswa yang kriterianya terpenuhi:")
    for e in evals:
        print(f"   - {e['scheme_name']}: {S[e['eligibility']['status']]}")
    print("\nCQ2. Kriteria yang sudah terpenuhi:")
    for c in ev["passed"]:
        print(f"   - {c['label']}: {c['message']}")
    print("\nCQ3. Kriteria wajib yang gagal beserta ambangnya:")
    for c in ev["failed"] or [{"label": "(tidak ada)", "message": "", "threshold": ""}]:
        print(f"   - {c['label']} [{c['threshold']}] {c['message']}")
    print("\nCQ4. Informasi yang masih dibutuhkan:")
    for f in ev["missing_fields"] or [{"label": "(tidak ada)"}]:
        print(f"   - {f['label']}")
    print("\nCQ5 & CQ6. Dokumen per tahap seleksi:")
    for st in ev["documents"]["stages"]:
        print(f"   Tahap {st['order']}: {st['name']}")
        for i in st["items"] or [{"name": "(tidak ada dokumen dipersyaratkan)", "status": None, "mandatory": True}]:
            tag = S[i["status"]] if i["status"] else ""
            print(f"     - {i['name']}{'' if i['mandatory'] else ' (opsional)'} {tag}")
    print("\nCQ7. Ubah profil/dokumen di aplikasi web; perubahan hasil ditampilkan otomatis"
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
