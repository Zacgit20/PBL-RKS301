# Paket Bukti & Tracker Kriteria Minimum SOC (`KM-1` s.d. `KM-8`)

**Mata Kuliah:** RKS301 — SOC Essential (Dosen: **Andy Triwinarko**, Politeknik Negeri Batam)  
**Proyek:** PBL-RKS301 — Well-Architected SOC 1: Pengamanan Infrastruktur dan Aplikasi E-Commerce ITCorner.id  
**Acuan:** *Panduan Proyek SOC (KM-1 s.d. KM-8)* & **RPP Rev.4** (13 VM, BunkerWeb 1.6.20 WAF, Hybrid Honeypot)  
**Jadwal:** Milestone 5 (Demo & Purple-Team Drill) **Senin, 28 Desember 2026** · Upload Final **3 Januari 2027**

---

## 1. Master Tracker `KM-1` s.d. `KM-8` (Bobot Total 100%)

| Kode | Kemampuan | Bobot | Status Lab | Status Bukti Repo | Folder |
| :---: | :--- | :---: | :---: | :---: | :--- |
| **KM-1** | Segmentasi jaringan & sumber log | `10%` | **100%** | **LENGKAP (2 raw JSON + 3 screenshot)** | [`KM-1-segmentasi-dan-sumber-log/`](KM-1-segmentasi-dan-sumber-log/) |
| **KM-2** | Pengumpulan log terpusat, NTP `<= 2s`, retensi `>= 7` hari | `12%` | **100%** | **LENGKAP (5 raw files + 3 screenshot)** | [`KM-2-pengumpulan-log-terpusat/`](KM-2-pengumpulan-log-terpusat/) |
| **KM-3** | Deteksi insiden (custom rules, uji positif/negatif) | `20%` | **100%** | **LENGKAP (3 raw JSON + 1 raw uji negatif + 3 screenshot)** | [`KM-3-deteksi-insiden/`](KM-3-deteksi-insiden/) |
| **KM-4** | Triase alert, 3 tiket TheHive, & `>= 1` False Positive tuning | `12%` | **100%** | **LENGKAP (raw JSON + wazuh-logtest + 3 screenshot Cases `#2–#4`)** | [`KM-4-triase-tiket-dan-fp-tuning/`](KM-4-triase-tiket-dan-fp-tuning/) |
| **KM-5** | Threat Intelligence (feed aktif + enrichment + hunting) | `10%` | **100%** | **LENGKAP (3 raw JSON + 3 screenshot)** | [`KM-5-threat-intelligence/`](KM-5-threat-intelligence/) |
| **KM-6** | Respons insiden (2 runbook, auto-response, 1 PIR) | `15%` | **100%** | **LENGKAP (2 raw files + 1 screenshot + Runbook/PIR)** | [`KM-6-respons-insiden/`](KM-6-respons-insiden/) |
| **KM-7** | Notifikasi tersaring & Dashboard `>= 4` metrik SOC | `8%` | **100%** | **LENGKAP (1 raw JSON + 3 screenshot)** | [`KM-7-notifikasi-dan-visualisasi/`](KM-7-notifikasi-dan-visualisasi/) |
| **KM-8** | RBAC platform SOC (`>= 3` peran + uji akses negatif) | `8%` | **100%** | **LENGKAP (2 raw HTTP logs + 6 screenshot)** | [`KM-8-rbac-platform-soc/`](KM-8-rbac-platform-soc/) |
| **Logbook** | Kejujuran pelaporan & logbook mingguan | `5%` | Cek tim | Di Laporan Akhir | — |

---

## 2. Empat SOP Wajib Pelaporan RKS301 (Wajib Dipatuhi!)

Pelanggaran salah satu butir di bawah menyebabkan laporan/milestone dikembalikan atau bernilai **0**:

1. **Tiga kolom wajib pada setiap temuan:**
   - **Waktu deteksi** dalam format **ISO 8601 zona WIB** (contoh: `2026-12-25T17:43:54.583+0700`).
   - **Sumber log asal** (host/agent, file log atau protokol syslog).
   - **Nomor tiket insiden** (contoh: TheHive Case `#2`, `#3`, `#4`).
2. **Deklarasi alat + nomor versi** di awal laporan (tabel di Bagian 3).
3. **Kejujuran pelaporan kegagalan:** use case yang gagal atau kendala teknis wajib dilaporkan apa adanya beserta analisis akar sebabnya (contoh nyata: bug `decoder: {}` Suricata Syslog-JSON, `CVE-2026-137940` Pillow, bentrok port `5000` vs `5051`, dan `TCP 7680` Windows Delivery Optimization).
4. **Lampiran raw log WAJIB:** tangkapan layar (*screenshot*) saja **tidak cukup** — simpan file JSON/log mentah di subfolder `raw/` tiap KM.

---

## 3. Deklarasi Alat & Versi Terpakai (Acuan Laporan Akhir)

| Fungsi | Alat / Komponen | Versi Terverifikasi | Lokasi Host / IP |
| :--- | :--- | :--- | :--- |
| SIEM / Manajemen Log | Wazuh (Manager, Indexer, Dashboard) | `4.9.2` | `soc-siem` (`10.10.40.2`) |
| Visualisasi & Hunting | OpenSearch Dashboards (Wazuh Dashboard) | `4.9.2` bundle | `soc-siem` (`10.10.40.2`) |
| Deteksi Intrusi Jaringan (NIDS/NIPS) | Suricata (OPNsense plugin) | `8.0.7 RELEASE` (`fw-edge`) / `8.0.6 RELEASE` (`fw-internal`) | `fw-edge` (`10.10.1.1`) & `fw-internal` (`10.10.1.2`) |
| Firewall & Segmentasi | OPNsense (FreeBSD) | `26.7.7 (amd64)` (`fw-edge`) / `26.7 (amd64)` (`fw-internal`) | `fw-edge` (`10.10.1.1`) & `fw-internal` (`10.10.1.2`) |
| Case Management / IR | TheHive | `5.4.11-1` (`localfs`) | `soc-ir` (`10.10.40.3:9000`) |
| Enrichment & Automation | Cortex | `3.1.1-1` | `soc-ir` (`10.10.40.3:9001`) |
| Threat Intelligence | MISP (`misp-docker`) | `3.0.0` | `soc-ir` (`10.10.40.3:443`) |
| WAF & Reverse Proxy | BunkerWeb Linux Native (OWASP CRS) | `1.6.20` (CRS `v4.30.0`) | `web-server` (`10.10.10.2`) |
| Hybrid Honeypot (Deception) | Cowrie + OpenCanary (Docker) | Latest image *(isi tag/digest saat audit)* | `honeypot-server` (`10.10.10.3`) |
| Notifikasi Real-Time | Telegram Bot API (`custom-telegram.py`) | Bot API HTTPS (`TCP 443`) | `soc-siem` (`10.10.40.2`) |
| Remote VPN Admin | Tailscale Subnet Router | FreeBSD pkg | `fw-edge` (`10.10.1.1`) |
