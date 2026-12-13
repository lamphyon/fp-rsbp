"""Muat basis pengetahuan, profil mahasiswa, dan hasil inferensi ke Neo4j.

    python scripts/sync_neo4j.py            # tulis ulang seluruh graph
    python scripts/sync_neo4j.py --dry-run  # tampilkan ringkasan tanpa koneksi

Koneksi dibaca dari .env (lihat .env.example):
    NEO4J_URI=neo4j+s://xxxx.databases.neo4j.io
    NEO4J_USERNAME=neo4j
    NEO4J_PASSWORD=...
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from beasiswa import neo4j_sync  # noqa: E402
from beasiswa.kb import get_kb  # noqa: E402


def main(argv):
    neo4j_sync.load_env(ROOT / ".env")
    kb = get_kb()
    errors = kb.validate()
    if errors:
        print("Basis pengetahuan tidak konsisten:\n- " + "\n- ".join(errors))
        return 1
    path = ROOT / "data" / "students.json"
    if not path.exists():
        path = ROOT / "data" / "seed_students.json"
    students = json.loads(path.read_text(encoding="utf-8"))["students"]

    if "--dry-run" in argv:
        stats = neo4j_sync.graph_stats(neo4j_sync.build_graph(kb, students))
        print(f"Akan ditulis: {stats}")
        return 0

    cfg = neo4j_sync.settings()
    if not cfg:
        print("NEO4J_URI belum diisi. Salin .env.example menjadi .env lalu isi koneksinya.")
        return 1
    driver = neo4j_sync.connect(cfg)
    try:
        stats = neo4j_sync.sync_all(driver, kb, students, database=cfg["database"])
    finally:
        driver.close()
    print(f"Selesai: {stats['nodes']} node, {stats['relationships']} relasi "
          f"({stats['beasiswa']} beasiswa, {stats['syarat']} syarat, {stats['dokumen']} dokumen, "
          f"{stats['mahasiswa']} mahasiswa).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
