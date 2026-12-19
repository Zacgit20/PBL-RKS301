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
