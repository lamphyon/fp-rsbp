"""Model graph Neo4j (tanpa database) dan query yang dikirim ke driver."""
import json
import os
from datetime import date

import pytest

from beasiswa import neo4j_sync
from beasiswa.kb import get_kb
from beasiswa.store import SEED_FILE

KB = get_kb()
TODAY = date(2026, 11, 27)
SEED = json.loads(SEED_FILE.read_text())["students"]


def rels_of(sg, rtype):
    return {r["to"]: r["props"] for r in sg["rels"][rtype]}


def test_hanya_tiga_label_dan_syarat_dalam_kalimat_biasa():
    g = neo4j_sync.knowledge_graph(KB)
    assert len(g["beasiswa"]) == len(KB.schemes)
    names = {s["nama"] for s in g["syarat"]}
    assert {"IPK minimal 3,30 (PTN)", "IPS terakhir minimal 3,10 (PTN)", "Semester 4–6",
            "Mahasiswa aktif (tidak cuti)", "IPK minimal 3,00 atau IPS terakhir minimal 3,00"} <= names
    assert not any(n.startswith("K-") for n in names)          # tidak ada kode internal sebagai caption


def test_syarat_identik_digabung_menjadi_satu_node():
    g = neo4j_sync.knowledge_graph(KB)
    aktif = next(s for s in g["syarat"] if s["nama"] == "Mahasiswa aktif (tidak cuti)")
    assert {"K-BCAF-02", "K-SB-03", "K-BB-04", "K-BI-04", "K-PTS-06"} <= set(aktif["kode"])
    pemakai = {r["beasiswa"] for r in g["membutuhkan"] if r["syarat"] == aktif["id"]}
    assert {"SCH-BCAF-2026", "SCH-SB-2025", "SCH-BB-FIN", "SCH-BB-AKD", "SCH-BB-NON",
            "SCH-BI-2026", "SCH-PTS-2026"} <= pemakai
    # syarat dengan nilai berbeda tetap terpisah
    assert {"Semester 4–6", "Semester 2–6", "Semester 3", "Semester 3–6", "Semester 1–8"} <= {s["nama"] for s in g["syarat"]}


def test_relasi_mahasiswa_membawa_status_dan_alasan():
    sg = neo4j_sync.student_graph(KB, "contoh-proposal", SEED["contoh-proposal"], TODAY)
    assert sg["mahasiswa"]["nama"].startswith("Contoh: Sem. 4")
    assert "SCH-BCAF-2026" in rels_of(sg, "BELUM_PASTI")
    lolos = rels_of(sg, "LOLOS")
    assert "IPK" in lolos["syarat-ipk-minimal-3-30-ptn"]["karena"]
    kosong = rels_of(sg, "BELUM_DIISI")["syarat-ips-terakhir-minimal-3-10-ptn"]
    assert kosong["data"] == ["IPS terakhir"]
    # syarat PTS tidak berlaku untuk mahasiswa ITS: tidak ada relasi sama sekali
    targets = {r["to"] for rows in sg["rels"].values() for r in rows}
    assert "syarat-ipk-minimal-3-50-pts" not in targets


def test_gagal_menyebut_nilai_mahasiswa_dan_ambang():
    sg = neo4j_sync.student_graph(KB, "ipk-315", SEED["ipk-315"], TODAY)
    alasan = rels_of(sg, "GAGAL")["syarat-ipk-minimal-3-30-ptn"]["karena"]
    assert "3,15" in alasan and "3,30" in alasan
    assert "SCH-BCAF-2026" in rels_of(sg, "TIDAK_COCOK")
    assert "SCH-SB-2025" in rels_of(sg, "COCOK")


def test_properti_hanya_nilai_primitif():
    g = neo4j_sync.build_graph(KB, SEED, TODAY)
    nodes = g["static"]["beasiswa"] + g["static"]["syarat"] + [s["mahasiswa"] for s in g["students"]]
    props = [n for n in nodes] + [r["props"] for s in g["students"] for rows in s["rels"].values() for r in rows]
    for p in props:
        for v in p.values():
            assert v is not None
            assert isinstance(v, (str, int, float, bool)) or all(isinstance(x, (str, int, float)) for x in v)


class FakeSession:
    def __init__(self, log):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def run(self, query, **params):
        self.log.append((query, params))


class FakeDriver:
    def __init__(self):
        self.log = []

    def session(self, database=None):
        return FakeSession(self.log)


def test_sync_all_mengirim_query_yang_benar():
    drv = FakeDriver()
    stats = neo4j_sync.sync_all(drv, KB, SEED, TODAY)
    queries = [q for q, _ in drv.log]
    assert sum(q.startswith("CREATE CONSTRAINT") for q in queries) == 4
    assert neo4j_sync.Q_DOKUMEN in queries and neo4j_sync.Q_MEMERLUKAN in queries
    assert neo4j_sync.Q_BEASISWA in queries and neo4j_sync.Q_SYARAT in queries
    created = [q for q in queries if "CREATE (m)-[r:" in q]
    assert any("[r:GAGAL]" in q for q in created) and any("[r:COCOK]" in q for q in created)
    assert drv.log[-1] == (neo4j_sync.Q_PRUNE_STUDENTS, {"ids": list(SEED)})
    assert stats["mahasiswa"] == len(SEED) and stats["beasiswa"] == len(KB.schemes)


def test_sync_student_menghapus_relasi_lama_dulu():
    drv = FakeDriver()
    neo4j_sync.sync_student(drv, KB, "ipk-315", SEED["ipk-315"], TODAY)
    queries = [q for q, _ in drv.log]
    assert queries[:2] == [neo4j_sync.Q_MAHASISWA, neo4j_sync.Q_RESULTS_RESET]
    assert all("Beasiswa {id: row.id}" not in q for q in queries)   # basis pengetahuan tidak disentuh


def test_tipe_relasi_tidak_dikenal_ditolak():
    with pytest.raises(AssertionError):
        neo4j_sync._q_result("HAPUS_SEMUA")


def test_aplikasi_tanpa_neo4j_tetap_jalan(tmp_path):
    from beasiswa.app import create_app
    app = create_app({"TESTING": True, "STUDENTS_FILE": tmp_path / "s.json", "TODAY": "2026-11-27"})
    assert app.config["NEO4J"] is None
    body = app.test_client().get("/pengetahuan").get_data(as_text=True)
    assert "Mode mesin lokal aktif" in body


@pytest.mark.skipif(not os.environ.get("NEO4J_TEST_URI"),
                    reason="set NEO4J_TEST_URI/NEO4J_TEST_PASSWORD ke database kosong untuk uji integrasi")
def test_integrasi_neo4j_sungguhan():
    cfg = {"uri": os.environ["NEO4J_TEST_URI"], "user": os.environ.get("NEO4J_TEST_USER", "neo4j"),
           "password": os.environ.get("NEO4J_TEST_PASSWORD", ""), "database": None}
    driver = neo4j_sync.connect(cfg)
    try:
        neo4j_sync.sync_all(driver, KB, SEED, TODAY)
        rows, _, _ = driver.execute_query(
            "MATCH (m:Mahasiswa {id: 'ipk-315'})-[r:GAGAL]->(s:Syarat) RETURN s.nama AS syarat")
        assert "IPK minimal 3,30 (PTN)" in [r["syarat"] for r in rows]
    finally:
        driver.close()


# ------------------------------------------------- halaman web yang membaca dari Neo4j
from beasiswa import graph_queries as gq  # noqa: E402

CANNED = {
    gq.Q_HAMPIR_COCOK: [{"id": "SCH-BCAF-2026", "nama": "BCA Finance Peduli 2026",
                         "syarat": "IPK minimal 3,30 (PTN)", "karena": "IPK 3,15 berada di bawah batas minimum 3,30."}],
    gq.Q_DATA_BERPENGARUH: [{"data": "IPS terakhir", "beasiswa": [{"id": "SCH-BCAF-2026", "nama": "BCA Finance Peduli 2026"}]}],
    gq.Q_ALTERNATIF: [{"id": "SCH-SB-2025", "nama": "Sobat Bumi 2025", "status": "COCOK",
                       "tanpa": ["IPK minimal 3,30 (PTN)"]}],
    gq.Q_JUGA_DIMINTA: [{"kode": ["K-BCAF-02", "K-SB-03"], "lain": [{"id": "SCH-SB-2025", "nama": "Sobat Bumi 2025"}]}],
}


class FakeGraphDriver(FakeDriver):
    def __init__(self, broken=False):
        super().__init__()
        self.broken = broken
        self.reads = []

    def execute_query(self, query, params, database_=None, routing_=None):
        if self.broken:
            raise ConnectionError("Neo4j mati")
        self.reads.append((query, params))
        return CANNED.get(query, []), None, None


def make_client(tmp_path, driver):
    import shutil
    from beasiswa.app import create_app
    from conftest import post_csrf
    students = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students)
    app = create_app({"TESTING": True, "DEMO_MODE": True, "STUDENTS_FILE": students,
                      "GUEST_DB_PATH": tmp_path / "guests.sqlite3", "TODAY": "2026-11-27",
                      "NEO4J": {"uri": "fake", "user": "neo4j", "password": "", "database": None},
                      "NEO4J_DRIVER": driver})
    client = app.test_client()
    post_csrf(client, "/mahasiswa", {"student_id": "ipk-315"})
    return client


def test_katalog_menampilkan_hasil_query_graph(tmp_path):
    drv = FakeGraphDriver()
    html = make_client(tmp_path, drv).get("/").get_data(as_text=True)
    assert "Dari knowledge graph" in html
    assert "Data yang paling berpengaruh" in html and "IPS terakhir" in html
    assert "Gagal hanya karena satu syarat" in html and "IPK 3,15 berada di bawah" in html
    assert (gq.Q_HAMPIR_COCOK, {"id": "ipk-315"}) in drv.reads
    # koneksi pertama menulis ulang seluruh graph agar Neo4j sama dengan JSON
    assert any(q == neo4j_sync.Q_PRUNE_STUDENTS for q, _ in drv.log)


def test_detail_menampilkan_alternatif_dan_syarat_bersama(tmp_path):
    drv = FakeGraphDriver()
    html = make_client(tmp_path, drv).get("/beasiswa/SCH-BCAF-2026").get_data(as_text=True)
    assert "Alternatif untukmu" in html and "tidak mensyaratkan IPK minimal 3,30 (PTN)" in html
    assert "Juga diminta oleh:" in html
    assert (gq.Q_ALTERNATIF, {"id": "ipk-315", "beasiswa": "SCH-BCAF-2026"}) in drv.reads


def test_simpan_profil_tamu_tidak_mengirim_data_pribadi_ke_neo4j(tmp_path):
    import shutil
    from beasiswa.app import create_app
    from conftest import post_csrf
    drv = FakeGraphDriver()
    students = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students)
    app = create_app({"TESTING": True, "STUDENTS_FILE": students,
                      "GUEST_DB_PATH": tmp_path / "guests.sqlite3", "TODAY": "2026-11-27",
                      "NEO4J": {"uri": "fake", "user": "neo4j", "password": "", "database": None},
                      "NEO4J_DRIVER": drv})
    client = app.test_client()
    post_csrf(client, "/onboarding/lewati")
    drv.log.clear()
    post_csrf(client, "/profil", {"kampus": "ITS", "ipk": "3.40", "semester": "4"})
    assert drv.log == []
    assert drv.reads == []


def test_neo4j_mati_halaman_tetap_jalan(tmp_path):
    drv = FakeGraphDriver(broken=True)
    r = make_client(tmp_path, drv).get("/beasiswa/SCH-BCAF-2026")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "Knowledge graph sedang tidak dapat dihubungi" in html
    assert "Pemeriksaan kriteria" in html          # hasil mesin inferensi tetap tampil


def test_dokumen_di_graph():
    g = neo4j_sync.knowledge_graph(KB)
    assert {"id": "DOK-SKTM", "nama": "Surat Keterangan Tidak Mampu (SKTM)",
            "keterangan": "Dari kelurahan sesuai daerah asal pada KTP (softcopy)."} in g["dokumen"]
    assert {"beasiswa": "SCH-BCAF-2026", "dokumen": "DOK-SKTM", "wajib": True,
            "kapan": "Setelah lolos Seleksi Tahap 1", "tahap": 2} in g["memerlukan"]
    st = {"name": "X", "profile": {"kampus": "ITS"}, "documents": {"DOK-SKTM": True, "DOK-HILANG": True}}
    sg = neo4j_sync.student_graph(KB, "x", st, TODAY)
    assert sg["rels"]["SUDAH_PUNYA"] == [{"to": "DOK-SKTM", "props": {}}]


def test_centang_dokumen_dari_halaman_detail(tmp_path):
    import shutil
    from beasiswa.app import create_app
    from conftest import post_csrf
    students = tmp_path / "students.json"
    shutil.copy(SEED_FILE, students)
    app = create_app({"TESTING": True, "STUDENTS_FILE": students,
                      "GUEST_DB_PATH": tmp_path / "guests.sqlite3", "TODAY": "2026-11-27"})
    client = app.test_client()
    post_csrf(client, "/onboarding/lewati")
    html = client.get("/beasiswa/SCH-BCAF-2026").get_data(as_text=True)
    assert "Setelah lolos Seleksi Tahap 1" in html and "Surat Keterangan Tidak Mampu (SKTM)" in html
    r = post_csrf(client, "/dokumen", {"document_id": "DOK-LISTRIK", "punya": "1"},
                  headers={"Referer": "/beasiswa/SCH-BCAF-2026"})
    assert r.location.endswith("/beasiswa/SCH-BCAF-2026#dokumen")
    html = client.get("/beasiswa/SCH-BCAF-2026").get_data(as_text=True)
    assert "Perubahan hasil setelah pembaruan terakhir" not in html
    assert "oy-changes" not in html
    assert "Sudah ada" in html or "Ada" in html


def test_syarat_napza_bca_finance_dan_sobat_bumi_satu_node():
    g = neo4j_sync.knowledge_graph(KB)
    napza = next(s for s in g["syarat"] if "K-BCAF-10" in s["kode"])
    assert {"K-BCAF-10", "K-SB-09"} <= set(napza["kode"])
    assert any(s["nama"] == "Tidak bekerja full-time / terikat dinas" for s in g["syarat"])


def test_properti_sifat_kesiapan_dan_sinkronisasi_komitmen():
    g = neo4j_sync.knowledge_graph(KB)
    by_kode = {cid: s for s in g["syarat"] for cid in s["kode"]}
    assert by_kode["K-BCAF-04"]["sifat"] == "tetap"
    assert by_kode["K-SB-10"]["sifat"] == "persiapan"
    assert by_kode["K-BB-10"]["sifat"] == "komitmen"
    assert all("sifat" in r for r in g["membutuhkan"])
    assert "sifat: 'tetap'" in gq.Q_DATA_BERPENGARUH

    # Komitmen ditolak -> TIDAK_COCOK; komitmen disetujui -> COCOK dengan properti kesiapan
    st_no = {**SEED["semester-3-prestasi"], "commitments": {"bersedia_program_pengembangan": False}}
    sg_no = neo4j_sync.student_graph(KB, "s3", st_no, TODAY)
    assert "SCH-BB-FIN" in rels_of(sg_no, "TIDAK_COCOK")

    st_yes = {**SEED["semester-3-prestasi"], "commitments": {"bersedia_program_pengembangan": True}}
    sg_yes = neo4j_sync.student_graph(KB, "s3", st_yes, TODAY)
    cocok = rels_of(sg_yes, "COCOK")
    assert "SCH-BB-FIN" in cocok
    assert cocok["SCH-BB-FIN"]["kesiapan"] in ("READY", "NEEDS_PREPARATION")


def test_q_alternatif_membedakan_sifat_gagal_dan_belum_diisi():
    assert "type(k) = 'GAGAL' AND s.sifat IN ['tetap', 'komitmen']" in gq.Q_ALTERNATIF
    assert "type(k) = 'BELUM_DIISI' AND s.sifat = 'tetap'" in gq.Q_ALTERNATIF


def test_build_graph_memproses_seluruh_29_skema():
    g = neo4j_sync.build_graph(KB, SEED, TODAY)
    beasiswa_ids = {b["id"] for b in g["static"]["beasiswa"]}
    assert len(beasiswa_ids) == 29
    assert beasiswa_ids == set(KB.schemes)
    by_kode = {cid: s for s in g["static"]["syarat"] for cid in s["kode"]}
    assert by_kode["K-BB-08"]["sifat"] == "tetap"
    assert by_kode["K-RK-07"]["sifat"] == "tetap"
    assert by_kode["K-BB-08"]["id"] == by_kode["K-RK-07"]["id"]
