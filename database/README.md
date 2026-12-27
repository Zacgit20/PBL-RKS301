# Basis Data, Hardening & Backup Restic (`database/`)

Direktori ini memuat artefak perancangan basis data PostgreSQL, pengamanan akses, dan pencadangan terenkripsi *immutable* untuk proyek **Well-Architected SOC 1 (ITCorner.id)**.

**Penanggung Jawab:** Alan Fabrian (NIM: 4332501011) — Database Administrator (DBA) & Data Security Specialist  
**Target Server:** `db-server` (`10.10.30.2`) & `db-backup` (`10.10.30.3`) pada VLAN 30

## Struktur Direktori

```text
database/
├── erd/
│   └── schema.mmd                  # Diagram ERD 8 tabel (Mermaid)
├── init.sql                        # Skema target 8 tabel PostgreSQL + CHECK constraints + seed data
├── init_app_legacy.sql             # Skema baseline lama aplikasi Flask (dipindah dari itcorner-id/database/)
├── hardening/
│   ├── pg_hba.conf                        # Whitelist eksklusif IP web-server (10.10.10.2/32) + scram-sha-256
│   ├── iptables-db-server.sh              # Host firewall anti-lockout db-server (10.10.30.2, vlan30)
│   ├── iptables-db-backup.sh              # Host firewall anti-lockout db-backup (10.10.30.3, vlan30)
│   └── evidence-host-iptables-vlan30.md   # Bukti uji positif/negatif east-west VLAN 30 & alert Wazuh
├── backup/
│   └── backup_restic.sh            # Otomasi pg_dump -> Restic REST Server (--append-only TCP 8000)
└── README.md
```

## Host-Based Firewall (`iptables` + `iptables-persistent`)
Untuk menutup celah *east-west traffic* intra-VLAN 30 (tidak melewati OPNsense), `db-server` (`10.10.30.2`) dan `db-backup` (`10.10.30.3`) menerapkan `iptables` + `iptables-persistent` pada antarmuka `vlan30` dengan policy `INPUT/FORWARD DROP`, `OUTPUT ACCEPT`, anti-bypass IPv6 (`rules.v6`), *watchdog* auto-rollback 90 detik, serta logging rate-limited (`IPTABLES-DB-DROP: ` / `IPTABLES-BKP-DROP: `) yang terintegrasi ke Wazuh SIEM (`local_rules.xml` rule `100134–100137`). Host berbasis Docker (`web-server`, `soc-ir`, `honeypot-server`) dikecualikan agar tidak berkonflik dengan chain `DOCKER`/`DOCKER-USER`.

## Catatan Rekonsiliasi Skema
- `init.sql` adalah skema target **8 tabel** (`users`, `categories`, `products`, `cart_items`, `orders`, `order_items`, `payments`, `reviews`) sesuai RPP Rev.4.
- `init_app_legacy.sql` disimpan sementara sebagai referensi skema awal aplikasi Flask (sebelum penyatuan dengan model SQLAlchemy & migrasi Alembic di `itcorner-id/migrations/`).

## Prosedur Restore Drill (Uji Pemulihan)
```bash
# 1. Daftar snapshot tersedia
restic snapshots

# 2. Restore snapshot terbaru ke direktori uji
restic restore latest --target /tmp/restore_drill

# 3. Restore ke database uji (jangan menimpa produksi sebelum verifikasi)
createdb itcorner_db_restore_test
psql itcorner_db_restore_test < /tmp/restore_drill/tmp/itcorner_pg_dump/*.sql

# 4. Verifikasi jumlah baris tabel utama & hapus database uji setelah selesai
psql itcorner_db_restore_test -c "\dt"
```
