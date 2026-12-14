# ScholarSearch (`fp-rsbp`)

Sistem berbasis pengetahuan (Knowledge-Based System) untuk mengevaluasi kelayakan dan kesiapan 29 skema beasiswa S1 Indonesia dari 25 program berdasarkan aturan resmi yang transparan, dengan integrasi graf pengetahuan Neo4j opsional.

## Struktur Monorepo

```text
fp-rsbp/
├── backend/
│   ├── pyproject.toml                  # Definisi paket Python `beasiswa` (src layout)
│   └── src/beasiswa/
│       ├── config.py                   # Resolusi ROOT, KNOWLEDGE_DIR, DATA_DIR, .env, Neo4j, server
│       ├── main.py                     # Application factory create_app(), ChoiceLoader, extensions
│       ├── utils/                      # date_utils, redirect_utils, error_handlers (404/500)
│       ├── knowledge/                  # models, repository (JSON + Neo4j), service, routes
│       ├── eligibility/                # models, domain (mesin inferensi 3-gerbang), service, routes
│       ├── profile/                    # domain, repository (StudentStore), service, routes
│       ├── catalog/                    # domain, service, routes
│       └── {app,engine,kb,store,neo4j_sync,graph_queries}.py  # Facade kompatibilitas mundur
├── frontend/
│   ├── shared/
│   │   ├── layout/                     # base.html, error.html
│   │   ├── components/                 # _macros.html
│   │   ├── styles/                     # app.css + modul CSS bersama (cascade terjaga)
│   │   ├── scripts/                    # theme-init.js, theme.js, scroll-nav.js, shortcuts.js, sheet.js
│   │   └── assets/                     # logo.png
│   └── features/
│       ├── catalog/                    # templates/, styles/, scripts/catalog.js
│       ├── profile/                    # templates/, styles/, scripts/profile.js
│       └── knowledge/                  # templates/, styles/, scripts/knowledge.js
├── knowledge/                          # Basis pengetahuan JSON (25 program, 29 skema, 50 sumber)
├── data/                               # Profil mahasiswa (seed_students.json & students.json)
├── scripts/                            # competency_queries.py & sync_neo4j.py
├── tests/
│   ├── test_validation_cases.py        # 12 kasus uji proposal (tetap utuh)
│   ├── conftest.py                     # Fixture client Flask bersama
│   ├── catalog/                        # Pengujian katalog, detail, UI, error/health, dotenv
│   ├── eligibility/                    # Pengujian mesin inferensi & aturan derivasi
│   ├── profile/                        # Pengujian profil, dokumen, komitmen, proteksi demo
│   └── knowledge/                      # Pengujian validator KB & integrasi Neo4j
├── run.py                              # Entrypoint server Flask lokal
└── pytest.ini                          # Konfigurasi pytest (pythonpath = backend/src)
```

## Instalasi & Menjalankan Aplikasi

1. Aktifkan virtual environment `.venv` dan instal paket backend secara editable:
   ```bash
   pip install -e backend
   ```
   *(Di lingkungan offline tanpa build isolation, gunakan `pip install --no-build-isolation --no-deps -e backend` atau pastikan `backend/src` terdaftar pada `.venv` / `PYTHONPATH`.)*

2. *(Opsional)* Salin `.env.example` menjadi `.env` untuk mengatur koneksi Neo4j atau konfigurasi server (`SECRET_KEY`, `FLASK_DEBUG`, `HOST`, `PORT`).

3. Jalankan aplikasi web lokal:
   ```bash
   .venv/bin/python run.py
   ```
   Buka `http://127.0.0.1:5000` di browser.

## Pengujian & Utilitas

- **Jalankan seluruh tes otomatis:**
  ```bash
  .venv/bin/pytest -q
  ```
- **Jalankan 8 competency questions RSBP:**
  ```bash
  .venv/bin/python scripts/competency_queries.py
  ```
- **Dry-run sinkronisasi Neo4j:**
  ```bash
  .venv/bin/python scripts/sync_neo4j.py --dry-run
  ```
- **Bersihkan profil tamu tidak aktif (>30 hari):**
  ```bash
  .venv/bin/python scripts/cleanup_guests.py
  ```

## Mode Tamu, Mode Demo, dan Produksi

- **Guest Mode (bawaan):** Setiap sesi browser mendapat identitas tamu acak yang tersimpan terpisah di SQLite (`data/guest_profiles.sqlite3`) selama 30 hari sejak aktivitas terakhir, dilengkapi tombol **Hapus Data Saya** di halaman Profil. Data profil tamu tidak dibagikan antar-pengguna dan tidak dikirim ke Neo4j.
- **Mode Demo (opsional):** Set `ENABLE_DEMO_MODE=1` hanya saat membutuhkan pemilih profil contoh untuk presentasi/demo lokal.
- **Menjalankan di Produksi (Gunicorn):**
  ```bash
  APP_ENV=production SECRET_KEY="<kunci-acak-minimal-16-karakter>" \
  gunicorn -c gunicorn.conf.py wsgi:app
  ```
  Pada mode produksi (`APP_ENV=production`), `DEBUG` dipaksa mati, cookie sesi memakai `Secure` + `HttpOnly` + `SameSite=Lax`, seluruh form mutasi dilindungi CSRF, dan header keamanan HTTP (`HSTS`, `X-Frame-Options`, `X-Content-Type-Options`, `Cache-Control: no-store`) aktif otomatis.
