# ITCorner.id — Web Application (`itcorner-id/`)

Folder ini khusus memuat **kode sumber aplikasi web e-commerce Flask** untuk proyek **PBL-RKS301 — Well-Architected SOC 1: Pengamanan Infrastruktur dan Aplikasi E-Commerce ITCorner.id**.

Seluruh konfigurasi infrastruktur, BunkerWeb WAF, Hybrid Honeypot, Wazuh SIEM, SOC-IR, backup database, dan dokumentasi jaringan telah **dipisahkan ke folder domain masing-masing** agar folder aplikasi tetap bersih:
- Infrastruktur DMZ, BunkerWeb WAF, Honeypot & skrip deploy → [`../infra/`](../infra/)
- Wazuh SIEM, aturan `local_rules.xml`, Telegram & SOC-IR → [`../soc/`](../soc/)
- Skema PostgreSQL, hardening `pg_hba.conf` & backup Restic → [`../database/`](../database/)
- OPNsense, VLSM, Firewall Matrix & Suricata → [`../network-config/`](../network-config/)
- Dokumen resmi (RPP Rev.4, Laporan Akhir, Manual Book) → [`../docs/`](../docs/)

Untuk gambaran proyek secara menyeluruh, silakan merujuk ke [README Utama Proyek](../README.md).

---

## Struktur Direktori Aplikasi

```text
itcorner-id/
├── app/                      # Kode sumber aplikasi Flask (models, templates, static)
├── migrations/               # Skrip migrasi basis data Alembic / Flask-Migrate
├── scripts/
│   └── create_admin.py       # CLI pembuatan akun administrator awal
├── tests/
│   └── unit/
│       └── test_app.py       # Pengujian unit Pytest aplikasi
├── Dockerfile                # Image aplikasi Python 3.12-slim + Gunicorn
├── docker-compose.yml        # Orkestrasi lokal dev (web + PostgreSQL)
├── requirements.txt          # Daftar dependensi Python
├── .env.example              # Template variabel lingkungan
└── README.md
```

## Menjalankan Aplikasi Secara Lokal

```bash
# 1. Salin template environment variables
cp .env.example .env

# 2. Jalankan kontainer aplikasi dan PostgreSQL lokal
docker compose up -d --build

# 3. Verifikasi endpoint kesehatan aplikasi
curl -I http://localhost:5000/health
```

## Pengujian Lokal

```bash
# Unit testing Pytest
PYTHONPATH=. pytest tests/unit/ -v

# Static Security Analysis (Bandit SAST)
bandit -r app/ -ll

# Dependency Audit (pip-audit)
pip-audit -r requirements.txt
```

## Build Tailwind CSS Statis (Lokal Dev)

Tampilan aplikasi menggunakan berkas CSS statis hasil kompilasi lokal (`app/static/css/tailwind.css`), bukan Tailwind Play CDN. Container Docker produksi (`Dockerfile`, berbasis `python:3.12-slim`) langsung menyalin `app/` dan **tidak memerlukan Node.js** di lingkungan produksi.

### Prasyarat & Dependency
- **Node.js dan `npx`** terpasang di mesin pengembangan lokal.
- **Tidak perlu `npm install`:** Repository ini sengaja tidak menggunakan `package.json`, `postcss.config.js`, maupun `node_modules/`. Unit test `tests/unit/test_tailwind_static_build.py` memverifikasi bahwa `package.json` dan `node_modules/` tidak ada di direktori `itcorner-id/`.
- Konfigurasi sumber: `tailwind.config.js` (Tailwind CSS v3) dan `app/static/css/input.css`.

### Perintah Build & Lokasi Output
Jalankan perintah berikut dari direktori `itcorner-id/` menggunakan Tailwind CSS v3:

```bash
cd itcorner-id
npx --yes tailwindcss@3 -i ./app/static/css/input.css -o ./app/static/css/tailwind.css --minify
```

- **File input:** `itcorner-id/app/static/css/input.css`
- **File hasil build:** `itcorner-id/app/static/css/tailwind.css`

> **Catatan:** `app/static/css/tailwind.css` adalah berkas hasil kompilasi (*generated output*). **Jangan mengedit file tersebut secara manual** karena perubahan akan tertimpa saat rebuild berikutnya. Selalu ubah template, JavaScript, `app/static/css/input.css`, atau `tailwind.config.js`, lalu jalankan ulang perintah build di atas.

### Kapan Harus Rebuild
- Setiap kali menambah, mengubah, atau menghapus utility class Tailwind di `app/templates/**/*.html` atau `app/static/**/*.js` (sesuai konfigurasi `content` pada `tailwind.config.js`).
- Jika menambahkan class dinamis yang dirakit saat runtime, daftarkan terlebih dahulu ke `safelist` pada `tailwind.config.js` sebelum rebuild.

### Verifikasi Hasil Build
Jalankan unit test khusus static build dan pastikan tidak ada artefak Node (`package.json` / `node_modules/`) di direktori proyek:

```bash
PYTHONPATH=. pytest tests/unit/test_tailwind_static_build.py -v
```
