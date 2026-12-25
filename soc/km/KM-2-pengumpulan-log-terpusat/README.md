# KM-2 — Pengumpulan Log Terpusat (`12%`)

**Status:** **100% — Terverifikasi Live (5 Raw Files + 3 Screenshot GUI Lengkap)**  
**Kriteria Keberterimaan:** Seluruh sumber KM-1 terkumpul dalam satu penyimpanan yang bisa dicari, **NTP drift `<= 2 detik`**, **retensi minimal 7 hari**, plus **(RPS P-09)** `5 saved queries` di OpenSearch.

---

## 1. Sinkronisasi NTP Seluruh Host (`2026-12-25` WIB)

Seluruh **7/7 VM Linux operasional + Windows `DC01`** tersinkronisasi aktif dengan drift maksimum **`-11.715ms`** (jauh di bawah ambang **`2.000ms` / `2 detik`**).

| Hostname / IP | Zona Waktu | NTP Server | Status Sinkron | Offset / Dispersion |
| :--- | :--- | :--- | :---: | :--- |
| `web-server` (`10.10.10.2`) | `Asia/Jakarta` (WIB, +0700) | `ntp.ubuntu.com` (`91.189.91.157`) | **`yes`** | `+2.563ms` |
| `mgmt-server` (`10.10.20.2`) | `Asia/Jakarta` (WIB, +0700) | `ntp.ubuntu.com` (`185.125.190.56`) | **`yes`** | `+3.118ms` |
| `db-server` (`10.10.30.2`) | `Asia/Jakarta` (WIB, +0700) | `ntp.ubuntu.com` (`185.125.190.56`) | **`yes`** | `-10.539ms` |
| `db-backup` (`10.10.30.3`) | `Asia/Jakarta` (WIB, +0700) | `ntp.ubuntu.com` (`185.125.190.56`) | **`yes`** | `+1.092ms` |
| `soc-siem` (`10.10.40.2`) | `Asia/Jakarta` (WIB, +0700) | `ntp.ubuntu.com` (`185.125.190.57`) | **`yes`** | `+5.860ms` |
| `soc-ir` (`10.10.40.3`) | `Asia/Jakarta` (WIB, +0700) | `ntp.ubuntu.com` (`185.125.190.58`) | **`yes`** | `-963us` |
| `kali` (`10.10.60.2`) | `Asia/Jakarta` (WIB, +0700) | `0.debian.pool.ntp.org` (`27.54.117.72`) | **`yes`** | `-11.715ms` |
| `DC01` (`10.10.20.3`, Windows Server) | WIB | `1.id.pool.ntp.org,0x8` (`203.89.31.13`, Stratum 4) | **`yes`** | Root Delay `0.053s` / Dispersion `0.049s` |
| `honeypot-server` (`10.10.10.3`) | `Asia/Jakarta` (WIB, +0700) | — *(diblokir kebijakan isolasi `HP04`)* | `no` | Selisih `< 1s` (terverifikasi `22:23:42 WIB`) |

- **Raw Log:** [`raw/ntp_sync.txt`](raw/ntp_sync.txt) · **Screenshot `DC01`:** [`screenshots/windows_dc01_w32tm_ntp_status.png`](screenshots/windows_dc01_w32tm_ntp_status.png)

> **Catatan Troubleshooting Jujur (SOP #3 RKS301):**
> 1. **Perbaikan NTP 4 VM Linux:** Pada pemeriksaan awal (`21:42 WIB`), `web-server`, `mgmt-server`, `db-server`, dan `soc-siem` berstatus `synchronized: no` karena `/etc/systemd/timesyncd.conf` mengarah ke gateway `10.10.X.1` (OPNsense tidak melayani NTP pada interface VLAN tersebut). Setelah diubah ke `ntp.ubuntu.com id.pool.ntp.org` dan `systemd-timesyncd` di-restart, seluruh 4 VM langsung `synchronized: yes`.
> 2. **Isolasi `honeypot-server` (`HP04`):** Zona waktu VM 13 telah disamakan ke **`Asia/Jakarta` (WIB, +0700)** (seluruh `8/8` VM Linux + Windows `DC01` kini seragam WIB). Egress outbound VM 13 tetap diblokir secara sengaja untuk mencegah *pivoting* penyerang sehingga NTP publik tidak dijangkau, namun jam sistemnya tetap selaras (`< 1s`, terverifikasi `22:23:42 WIB`).

---

## 2. Kesehatan Agent Wazuh & Multi-Sumber Log Terpusat (7 Hari Terakhir)

- **Wazuh Agent Health (`sudo /var/ossec/bin/agent_control -l`):** **`8` Active** (`soc-siem`, `win-server`, `web-server`, `management-server`, `database-server`, `database-backup`, `win-client`, `honeypot-sensor`) + `1` Disconnected (`ubuntu-client`, VM klien sedang mati). Raw: [`raw/wazuh_agents.txt`](raw/wazuh_agents.txt).
- **Agregasi 1 Query OpenSearch (`wazuh-alerts-*`, 7 hari terakhir):** Menampilkan **`9` sumber host (`by_agent`)**, **`20` decoder (`by_decoder`)**, dan **`18` lokasi log (`by_location`)**, mencakup OPNsense `pf` (`613.568`), Suricata `json` (`5.083`), Windows `EventChannel` (`30.484`), BunkerWeb WAF (`/var/log/bunkerweb/error.log` `148` & `access.log` `30`), Cowrie Honeypot (`8`), Linux `journald`/`sshd`/`syscheck`.
  - **Raw JSON:** [`raw/multi_source_agg.json`](raw/multi_source_agg.json)
  - **Screenshot Eksekusi Q5 (`587.776 hits`):** [`screenshots/opensearch_q5_multi_source_587k_hits.png`](screenshots/opensearch_q5_multi_source_587k_hits.png)

---

## 3. Kebijakan Retensi ISM `>= 7` Hari

- **Policy ID:** `wazuh-alerts-retention-policy` (`index_patterns: ["wazuh-alerts-*"]`, `priority: 100`)
- **Siklus:** `hot` → `delete` dengan kondisi `min_index_age: "7d"` (retry eksponensial `3×`, delay `1m`).
- **Raw JSON:** [`raw/ism_policy.json`](raw/ism_policy.json) · **Screenshot GUI:** [`screenshots/opensearch_ism_wazuh_alerts_retention_7d.png`](screenshots/opensearch_ism_wazuh_alerts_retention_7d.png)

---

## 4. Daftar 5 Saved Queries OpenSearch (RPS `P-09`)

Raw export lengkap: [`raw/opensearch_5_saved_queries.json`](raw/opensearch_5_saved_queries.json).

| Kode | Judul Saved Query | Bahasa | Ringkasan Query |
| :---: | :--- | :---: | :--- |
| **Q1** | `Q1-login-gagal-semua-host` | `kuery` | `rule.groups: ("authentication_failed" or "authentication_failures" or "invalid_login") or data.win.system.eventID: "4625" or rule.id: ("5710" or "5716" or "5760" or "100102" or "100111")` |
| **Q2** | `Q2-perubahan-akun-grup-dc` | `kuery` | `agent.name: "win-server" and data.win.system.eventID: ("4720" or "4722" or "4725" or "4726" or "4728" or "4729" or "4732" or "4733" or "4756")` |
| **Q3** | `Q3-web-4xx-5xx-srv-web` | `kuery` | `agent.name: "web-server" and rule.groups: "web" and data.id: ("400" or "401" or "403" or "404" or "405" or "429" or "500" or "502" or "503" or "504")` |
| **Q4** | `Q4-lalu-lintas-ditolak-fw-core` | `kuery` | `decoder.name: "pf" or rule.groups: "firewall" or agent.name: "fw-core" or full_log: "filterlog"` |
| **Q5** | `Q5-multi-sumber-log` | `kuery` | `agent.name: ("win-server" or "ubuntu-client" or "web-server" or "database-server" or "management-server") or decoder.name: "pf"` |

> **Catatan Perbaikan Jujur (SOP #3 RKS301):** Saat audit `.kibana/_search` (`21:59 WIB`), ditemukan isi `Q1-login-gagal-semua-host` sebelumnya terduplikasi identik dengan `Q3-web-4xx-5xx-srv-web`. Query `Q1` telah diperbaiki langsung melalui `.kibana/_update/query:Q1-login-gagal-semua-host` (`_version: 5`, `result: "updated"`) sehingga kelima query kini unik dan sesuai judulnya.

---

## Checklist Bukti Wajib
- [x] **1 query OpenSearch** yang menampilkan **`>= 4` sumber berbeda** dalam satu hasil (`raw/multi_source_agg.json` + `screenshots/opensearch_q5_multi_source_587k_hits.png`).
- [x] Bukti **NTP drift `<= 2 detik`** tiap host (`raw/ntp_sync.txt` + `screenshots/windows_dc01_w32tm_ntp_status.png`).
- [x] Bukti **policy ISM retensi `>= 7 hari`** (`raw/ism_policy.json` + `screenshots/opensearch_ism_wazuh_alerts_retention_7d.png`).
- [x] Bukti **`5 saved queries`** di OpenSearch Dashboards (`raw/opensearch_5_saved_queries.json`, RPS `P-09`).
- [x] Output `agent_control -l` (`raw/wazuh_agents.txt`) — nilai tambah *Melampaui (80–100)*.
