"""Query Cypher yang dipakai halaman web.

Mesin inferensi (engine.py) tetap yang menentukan kelayakan. Neo4j menjawab
pertanyaan lintas beasiswa yang memanfaatkan relasi di graph:

- hampir_cocok      : beasiswa yang gagal hanya karena satu syarat wajib
- data_berpengaruh  : data kosong yang menahan paling banyak beasiswa "belum pasti"
- alternatif        : beasiswa lain yang cocok dan tidak mensyaratkan kendala di beasiswa ini
- juga_diminta      : beasiswa lain yang membutuhkan syarat yang sama persis

Model graph dijelaskan di neo4j_sync.py.
"""
from __future__ import annotations

Q_ADA = "MATCH (m:Mahasiswa {id: $id}) RETURN count(m) AS n"

Q_HAMPIR_COCOK = """
MATCH (m:Mahasiswa {id: $id})-[:TIDAK_COCOK]->(b:Beasiswa)-[:MEMBUTUHKAN {wajib: true}]->(s:Syarat)<-[g:GAGAL]-(m)
WITH b, collect({syarat: s.nama, karena: g.karena}) AS gagal
WHERE size(gagal) = 1
RETURN b.id AS id, b.nama AS nama, gagal[0].syarat AS syarat, gagal[0].karena AS karena
ORDER BY nama
"""

Q_DATA_BERPENGARUH = """
MATCH (m:Mahasiswa {id: $id})-[r:BELUM_DIISI]->(s:Syarat {sifat: 'tetap'})<-[:MEMBUTUHKAN {wajib: true, sifat: 'tetap'}]-(b:Beasiswa)
WHERE EXISTS { (m)-[:BELUM_PASTI]->(b) }
UNWIND r.data AS data
WITH data, collect(DISTINCT {id: b.id, nama: b.nama}) AS beasiswa
RETURN data, beasiswa
ORDER BY size(beasiswa) DESC, data
"""

Q_ALTERNATIF = """
MATCH (m:Mahasiswa {id: $id})-[k:GAGAL|BELUM_DIISI]->(s:Syarat)<-[:MEMBUTUHKAN {wajib: true}]-(:Beasiswa {id: $beasiswa})
WHERE (type(k) = 'GAGAL' AND s.sifat IN ['tetap', 'komitmen'])
   OR (type(k) = 'BELUM_DIISI' AND s.sifat = 'tetap')
WITH m, collect(DISTINCT s) AS kendala
MATCH (m)-[r:COCOK|BELUM_PASTI]->(alt:Beasiswa)
WHERE alt.id <> $beasiswa
WITH alt, type(r) AS status,
     [x IN kendala WHERE NOT EXISTS { (alt)-[:MEMBUTUHKAN {wajib: true}]->(x) } | x.nama] AS tanpa
WHERE size(tanpa) > 0
RETURN alt.id AS id, alt.nama AS nama, status, tanpa
ORDER BY status = 'COCOK' DESC, nama
"""

Q_JUGA_DIMINTA = """
MATCH (:Beasiswa {id: $beasiswa})-[:MEMBUTUHKAN]->(s:Syarat)<-[:MEMBUTUHKAN]-(o:Beasiswa)
WHERE o.id <> $beasiswa
RETURN s.kode AS kode, collect({id: o.id, nama: o.nama}) AS lain
"""


class GraphQueries:
    def __init__(self, driver, database: str | None = None):
        self.driver = driver
        self.database = database

    def _rows(self, query: str, **params) -> list[dict]:
        records, _, _ = self.driver.execute_query(query, params, database_=self.database,
                                                  routing_="r")
        return [dict(r) for r in records]

    def has_student(self, sid: str) -> bool:
        return self._rows(Q_ADA, id=sid)[0]["n"] > 0

    def catalog(self, sid: str) -> dict:
        return {"hampir_cocok": self._rows(Q_HAMPIR_COCOK, id=sid),
                "data_berpengaruh": self._rows(Q_DATA_BERPENGARUH, id=sid)}

    def detail(self, sid: str, scheme_id: str, eligible: bool) -> dict:
        juga: dict[str, list[dict]] = {}
        for row in self._rows(Q_JUGA_DIMINTA, beasiswa=scheme_id):
            for cid in row["kode"]:
                juga[cid] = row["lain"]
        alternatif = [] if eligible else self._rows(Q_ALTERNATIF, id=sid, beasiswa=scheme_id)
        return {"alternatif": alternatif, "juga_diminta": juga}
