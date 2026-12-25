# KM-3 — Deteksi Insiden (`20%` — Bobot Terbesar)

**Status:** **100% — Terverifikasi Live (3 Raw JSON + 1 Raw Uji Negatif + 3 Screenshot Lengkap)**  
**Kriteria Keberterimaan:** Minimal 3 use case dengan **aturan tulisan sendiri** (bukan bawaan): (1) serangan aplikasi web, (2) brute-force otentikasi, (3) indikator malware / anomali host. Tiap use case memuat **hipotesis, sumber log, logika aturan, tingkat keparahan, serta hasil uji positif & negatif**.

## Berkas Aturan Tulisan Sendiri
- **Wazuh Custom Rules (`26 rules`):** [`../../wazuh/local_rules.xml`](../../wazuh/local_rules.xml)
- **Wazuh Suricata Syslog-JSON Decoder:** [`../../wazuh/local_decoder.xml`](../../wazuh/local_decoder.xml)
- **Suricata Custom Rules (`6 SID`):** [`../../../network-config/config/suricata/itcorner-local.rules`](../../../network-config/config/suricata/itcorner-local.rules)

## Bukti Live Tersimpan (Format SOP RKS301)

| Timestamp (ISO 8601 WIB) | Sumber Log Asal | No. Tiket / Rule | Bukti Raw & Screenshot |
| :--- | :--- | :--- | :--- |
| `2026-12-23T13:48:28.600+0700` | `web-server` (`/var/log/bunkerweb/error.log`) | Case `#2` / Rule **`100101`** (Lvl 10, `T1190`/`T1059.007`) | [`raw/alerts_cases_2_3_4_sample.json`](raw/alerts_cases_2_3_4_sample.json) |
| `2026-12-23T23:02:48.900+0700` | `web-server` (`/var/log/bunkerweb/access.log`) | Case `#3` / Rule **`100104`** (Lvl 10, `T1548`) | [`raw/alerts_cases_2_3_4_sample.json`](raw/alerts_cases_2_3_4_sample.json) |
| `2026-12-23T23:42:51`–`23:43:41+0700` | `honeypot-sensor` (`cowrie.json`) | Case `#4` / Rules **`100111–100113`** (Lvl 10–12) | [`raw/alerts_cases_2_3_4_sample.json`](raw/alerts_cases_2_3_4_sample.json) |
| `2026-12-25T17:43:54.583+0700` | `fw-internal.itcorner.id` (`suricata` → UDP 514 `10.10.40.1`) | Rule **`100106`** (Lvl 10, `SID 1000001`, `T1046`) | [`raw/suricata_rule_100106_nmap_syn_scan.json`](raw/suricata_rule_100106_nmap_syn_scan.json)<br>[`screenshots/kali_nmap_syn_scan_100106.png`](screenshots/kali_nmap_syn_scan_100106.png) |
| `2026-12-25T17:43:38.497+0700` | `fw-internal.itcorner.id` (`suricata` → UDP 514 `10.10.40.1`) | Rule **`100133`** (Lvl 12, `SID 1000003`, `T1046`) | [`raw/suricata_rule_100133_postgres_5432.json`](raw/suricata_rule_100133_postgres_5432.json)<br>[`screenshots/kali_nc_postgres_5432_blocked_100133.png`](screenshots/kali_nc_postgres_5432_blocked_100133.png) |
| `2026-12-25T17:43` | Wazuh Dashboard (`wazuh-alerts-4.x-2026.12.25`) | `100106`, `100133`, `87702` | [`screenshots/wazuh_dashboard_rules_100106_100133.png`](screenshots/wazuh_dashboard_rules_100106_100133.png) |
| `2026-12-25T23:16:00+0700` | `web-server` → `itcorner.id` & `10.10.30.2:5432` | Uji Negatif (`0` alert) | [`raw/negative_tests_zero_alerts.txt`](raw/negative_tests_zero_alerts.txt) |

## Tabel Ringkasan Use Case & Hasil Uji Positif / Negatif

| Use Case | Hipotesis | Sumber Log | Rule & Level | Uji Positif | Uji Negatif |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **1. Serangan Web (SQLi/XSS)** | Payload SQLi/XSS menuju `web-server` memicu CRS & Wazuh | `/var/log/bunkerweb/error.log` (`sid 31333`) | `100101` (Lvl 10, `T1190`/`T1059.007`) | **PASS** (Case `#2`) | **PASS** (`GET https://itcorner.id/` `200`, `0 alert`) |
| **2. Brute-Force / Akses Admin** | >= 4x HTTP 403 `/admin` atau >= 5x gagal `/login` dalam 60s | BunkerWeb / app log | `100104` (Lvl 10, `T1548`), `100102` (Lvl 10) | **PASS** (Case `#3`) | **PASS** (`GET https://itcorner.id/login` `200`, `0 alert`) |
| **3. Malware / Anomali Host & Honeypot** | Unggahan web shell / EICAR / interaksi Cowrie decoy | FIM `uploads/` & `cowrie.json` | `100105` (Lvl 12), `100111–100113` (Lvl 10–12) | **PASS** (Case `#4` Cowrie) | **PASS** (`0 alert` pada trafik normal) |
| **4. Recon / Akses DB Ilegal (Suricata)** | SYN scan >= 20/10s ke DMZ atau TCP `5432` bukan dari `10.10.10.2` | `fw-internal` Suricata Syslog-JSON | `100106` (Lvl 10), `100133` (Lvl 12) | **PASS** (25 Des 2026) | **PASS** (`nc -zv 10.10.30.2 5432` dari `10.10.10.2` `succeeded`, `0 alert`) |

## Checklist Bukti Wajib
- [x] Raw log **uji negatif** trafik normal & koneksi DB sah (`raw/negative_tests_zero_alerts.txt`, `{"count": 0}`).
- [x] Ekspor potongan raw alert JSON dari Case `#2` (`100101`), Case `#3` (`100104`), dan Case `#4` (`100111–100113`) (`raw/alerts_cases_2_3_4_sample.json`).
- [x] Raw JSON & screenshot live Suricata (`100106`, `100133`) lengkap.
