// Status selalu ada di relasi (LOLOS/GAGAL/...), bukan di node, karena hasilnya bergantung pada mahasiswa. 
:param mahasiswa => 'contoh-proposal';
:param beasiswa => 'SCH-BCAF-2026';

// Syarat apa yang paling sering menggugurkan mahasiswa?
MATCH (mahasiswa:Mahasiswa)-[:GAGAL]->(syarat:Syarat)
RETURN syarat.nama             AS `Syarat`,
       count(mahasiswa)        AS `Jumlah mahasiswa yang gagal`,
       collect(mahasiswa.nama) AS `Mahasiswa`
ORDER BY `Jumlah mahasiswa yang gagal` DESC;


// Beasiswa dengan syarat paling mirip?
MATCH (a:Beasiswa)-[:MEMBUTUHKAN]->(syarat:Syarat)<-[:MEMBUTUHKAN]-(b:Beasiswa)
WHERE a.id < b.id
RETURN a.nama              AS `Beasiswa`,
       b.nama              AS `Mirip dengan`,
       count(syarat)       AS `Jumlah syarat yang sama`,
       collect(syarat.nama) AS `Syarat yang sama`
ORDER BY `Jumlah syarat yang sama` DESC;

// CQ1. Beasiswa apa yang cocok untukku?
MATCH (m:Mahasiswa {id: $mahasiswa})-[r:COCOK|BELUM_PASTI|TIDAK_COCOK]->(b:Beasiswa)
RETURN m, r, b;


// CQ2. Syarat mana yang sudah kupenuhi untuk beasiswa ini?
MATCH (m:Mahasiswa {id: $mahasiswa})-[r:LOLOS]->(s:Syarat)<-[:MEMBUTUHKAN]-(b:Beasiswa {id: $beasiswa})
RETURN m, r, s, b;


// CQ3. Kenapa aku tidak cocok? (syarat yang gagal beserta ambang dan nilaiku)
MATCH (m:Mahasiswa {id: $mahasiswa})-[r:GAGAL]->(s:Syarat)<-[:MEMBUTUHKAN {wajib: true}]-(b:Beasiswa)
RETURN m, r, s, b;

// ...versi tabel:
MATCH (m:Mahasiswa {id: $mahasiswa})-[r:GAGAL]->(s:Syarat)<-[:MEMBUTUHKAN {wajib: true}]-(b:Beasiswa)
RETURN b.nama AS beasiswa, s.nama AS syarat, r.karena AS alasan
ORDER BY beasiswa;


// CQ4. Data apa yang harus kuisi supaya hasilnya pasti? (hanya syarat profil tetap)
MATCH (m:Mahasiswa {id: $mahasiswa})-[r:BELUM_DIISI]->(s:Syarat {sifat: 'tetap'})<-[:MEMBUTUHKAN {wajib: true, sifat: 'tetap'}]-(b:Beasiswa)
RETURN m, r, s, b;


// CQ5. Dokumen apa yang wajib disiapkan pada setiap tahap seleksi?
MATCH (b:Beasiswa {id: $beasiswa})-[r:MEMERLUKAN_DOKUMEN]->(d:Dokumen)
RETURN b, r, d;


// CQ6. Dokumen mana yang sudah ada dan mana yang masih perlu disiapkan?
MATCH (m:Mahasiswa {id: $mahasiswa}), (b:Beasiswa {id: $beasiswa})-[r:MEMERLUKAN_DOKUMEN]->(d:Dokumen)
RETURN d.nama AS dokumen, r.kapan AS kapan, r.wajib AS wajib,
       CASE WHEN EXISTS { (m)-[:SUDAH_PUNYA]->(d) } THEN 'sudah ada' ELSE 'perlu disiapkan' END AS status
ORDER BY r.tahap, wajib DESC;


// CQ7. Hasil setelah profil diperbarui: simpan profil atau centang dokumen di web app (sinkronisasi otomatis
// bila .env terisi) atau jalankan ulang sync, lalu jalankan CQ1 lagi.


// CQ8. Apa dasar pemeriksaan beasiswa ini? (periode dan sumber setiap syarat)
MATCH (b:Beasiswa {id: $beasiswa})-[k:MEMBUTUHKAN]->(s:Syarat)
RETURN b.nama AS beasiswa, b.pendaftaran_mulai AS mulai, b.pendaftaran_selesai AS selesai,
       s.nama AS syarat, k.wajib AS wajib, s.aturan AS aturan, s.sumber AS sumber;


// Tambahan: syarat yang diminta lebih dari satu beasiswa
MATCH (s:Syarat)<-[k:MEMBUTUHKAN]-(b:Beasiswa)
WITH s, collect(k) AS ks, collect(b) AS bs
WHERE size(bs) > 1
RETURN s, ks, bs;


// Tambahan: bandingkan semua mahasiswa pada satu beasiswa
MATCH (m:Mahasiswa)-[r]->(b:Beasiswa {id: $beasiswa})
RETURN m, r, b;


// Tambahan: beasiswa yang pendaftarannya belum ditutup
MATCH (b:Beasiswa)
WHERE date(b.pendaftaran_selesai) >= date()
RETURN b.nama AS beasiswa, b.pendaftaran_mulai AS mulai, b.pendaftaran_selesai AS selesai;


// Tambahan: syarat persiapan atau komitmen yang paling sering belum siap
MATCH (m:Mahasiswa)-[r:BELUM_DIISI|GAGAL]->(s:Syarat)<-[k:MEMBUTUHKAN]-(b:Beasiswa)
WHERE s.sifat IN ['persiapan', 'komitmen']
RETURN s.nama AS syarat, s.sifat AS sifat, count(DISTINCT m) AS jumlah_mahasiswa,
       collect(DISTINCT b.nama) AS beasiswa
ORDER BY jumlah_mahasiswa DESC, syarat;
