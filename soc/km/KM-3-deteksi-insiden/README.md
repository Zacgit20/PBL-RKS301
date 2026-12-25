# KM-3 — Deteksi Insiden (`20%` — Bobot Terbesar)

**Status:** **~85% (Custom rules aktif, bukti live Suricata lengkap, tinggal tabel uji negatif & lampiran use case lain)**  
**Kriteria Keberterimaan:** Minimal 3 use case dengan **aturan tulisan sendiri** (bukan bawaan): (1) serangan aplikasi web, (2) brute-force otentikasi, (3) indikator malware / anomali host. Tiap use case memuat **hipotesis, sumber log, logika aturan, tingkat keparahan, serta hasil uji positif & negatif**.

## Berkas Aturan Tulisan Sendiri
- **Wazuh Custom Rules (`26 rules`):** [`../../wazuh/local_rules.xml`](../../wazuh/local_rules.xml)
- **Wazuh Suricata Syslog-JSON Decoder:** [`../../wazuh/local_decoder.xml`](../../wazuh/local_decoder.xml)
- **Suricata Custom Rules (`6 SID`):** [`../../../network-config/config/suricata/itcorner-local.rules`](../../../network-config/config/suricata/itcorner-local.rules)

## Bukti Live Tersimpan (Format SOP RKS301)

| Timestamp (ISO 8601 WIB) | Sumber Log Asal | No. Tiket / Rule | Bukti Raw & Screenshot |
| :--- | :--- | :--- | :--- |
| `2026-12-25T17:43:54.583+0700` | `fw-internal.itcorner.id` (`suricata` → UDP 514 `10.10.40.1`) | Rule **`100106`** (Lvl 10, `SID 1000001`, `T1046`) | [`raw/suricata_rule_100106_nmap_syn_scan.json`](raw/suricata_rule_100106_nmap_syn_scan.json)<br>[`screenshots/kali_nmap_syn_scan_100106.png`](screenshots/kali_nmap_syn_scan_100106.png) |
| `2026-12-25T17:43:38.497+0700` | `fw-internal.itcorner.id` (`suricata` → UDP 514 `10.10.40.1`) | Rule **`100133`** (Lvl 12, `SID 1000003`, `T1046`) | [`raw/suricata_rule_100133_postgres_5432.json`](raw/suricata_rule_100133_postgres_5432.json)<br>[`screenshots/kali_nc_postgres_5432_blocked_100133.png`](screenshots/kali_nc_postgres_5432_blocked_100133.png) |
| `2026-12-25T17:43` | Wazuh Dashboard (`wazuh-alerts-4.x-2026.12.25`) | `100106`, `100133`, `87702` | [`screenshots/wazuh_dashboard_rules_100106_100133.png`](screenshots/wazuh_dashboard_rules_100106_100133.png) |

## Tabel Ringkasan Use Case & Hasil Uji Positif / Negatif

| Use Case | Hipotesis | Sumber Log | Rule & Level | Uji Positif | Uji Negatif |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **1. Serangan Web (SQLi/XSS)** | Payload SQLi/XSS menuju `web-server` memicu CRS & Wazuh | `/var/log/bunkerweb/error.log` (`sid 31333`) | `100101` (Lvl 10, `T1190`/`T1059.007`) | **PASS** (Case `#2`) | *Lampirkan uji akses normal `/` → 0 alert* |
| **2. Brute-Force / Akses Admin** | >= 4x HTTP 403 `/admin` atau >= 5x gagal `/login` dalam 60s | BunkerWeb / app log | `100104` (Lvl 10, `T1548`), `100102` (Lvl 10) | **PASS** (Case `#3`) | *Lampirkan 1–2x salah / normal → 0 alert* |
| **3. Malware / Anomali Host & Honeypot** | Unggahan web shell / EICAR / interaksi Cowrie decoy | FIM `uploads/` & `cowrie.json` | `100105` (Lvl 12), `100111–100113` (Lvl 7–12) | **PASS** (Case `#4` Cowrie) | *Lampirkan upload gambar sah → 0 alert* |
| **4. Recon / Akses DB Ilegal (Suricata)** | SYN scan >= 20/10s ke DMZ atau TCP `5432` bukan dari `10.10.10.2` | `fw-internal` Suricata Syslog-JSON | `100106` (Lvl 10), `100133` (Lvl 12) | **PASS** (25 Des 2026) | *Lampirkan akses DB sah dari `10.10.10.2` → 0 alert* |

## Sisa Bukti yang Perlu Ditambahkan ke `raw/`
- [ ] Raw log **uji negatif** untuk masing-masing use case (akses normal `/`, login normal, upload `.png` sah, koneksi DB sah dari `10.10.10.2`).
- [ ] Ekspor potongan raw `alerts.json` dari Case `#2` (SQLi/XSS), Case `#3` (`/admin`), dan Case `#4` (Cowrie).
