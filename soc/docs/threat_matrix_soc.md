# DOKUMEN MATRIKS ANCAMAN (THREAT MATRIX), PEMETAAN SUMBER LOG, & ALUR RESPONS INSIDEN SOC

**Proyek:** PBL-RKS301 — Well-Architected SOC 1: Pengamanan Infrastruktur dan Aplikasi E-Commerce ITCorner.id  
**Penanggung Jawab:** Nur Arsyika Juana (NIM: 4332511023) — Security Analyst (SOC & Incident Response)  
**DevSecOps & Reviewer:** Afry Zacky Ardiansyahri (NIM: 4332511019)  
**Arsitektur Acuan:** RPP Rev.4 (13 Virtual Machines, Dual-Plane Architecture, BunkerWeb WAF, Hybrid Honeypot)

---

## 1. Pemetaan Sumber Log Keamanan (Log Source Mapping — 13 VM)

Seluruh log keamanan dari 7 zona jaringan dikumpulkan secara terpusat menuju **`soc-siem` / Wazuh SIEM (`10.10.40.2`)** pada VLAN 40 melalui Wazuh Agent (`TCP 1514/1515`) dan Syslog (`UDP 514`):

| No | Hostname / Komponen | Zona / VLAN | IP Address | Jenis Log yang Dikirim ke Wazuh (`10.10.40.2`) | Lokasi File / Protokol Sumber |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | `fw-edge` (OPNsense Edge) | Transit / WAN | `10.10.1.1` | Firewall Filter Log, NAT, Tailscale, & Suricata EVE Alert | Syslog (`UDP 514`) & `/var/log/suricata/eve.json` |
| 2 | `fw-internal` (OPNsense Internal) | Transit / Inter-VLAN | `10.10.1.2` | Inter-VLAN Firewall Log & Suricata Internal IDS/IPS EVE | Syslog (`UDP 514`) & `/var/log/suricata/eve.json` |
| 3 | `web-server` (Web/App + BunkerWeb) | VLAN 10 (DMZ) | `10.10.10.2` | BunkerWeb WAF JSON Audit Log, Access/Error Log, Flask App Log, & FIM `uploads/` | `/var/log/bunkerweb/modsec_audit.log`, `app_activity.log`, FIM |
| 4 | `honeypot-server` (Cowrie + OpenCanary) | VLAN 10 (DMZ) | `10.10.10.3` | Log JSON Cowrie (SSH/Telnet + TTY playlog) & OpenCanary (FTP/HTTP/Proxy/MySQL/RDP) | `cowrie.json`, `opencanary.log` via Wazuh Agent |
| 5 | `mgmt-server` (Management + Runner) | VLAN 20 (DevOps) | `10.10.20.2` | GitHub Actions Runner Log, Docker Daemon, & SSH Deployment Log | `/var/log/auth.log`, `/var/log/syslog` |
| 6 | `DC01` (Windows Server 2025 AD/DNS) | VLAN 20 (DevOps) | `10.10.20.3` | Windows Security Event Log (Kerberos, Event ID 4624/4625/4740, DNS) | Wazuh Agent (Windows EventChannel) |
| 7 | `db-server` (PostgreSQL) | VLAN 30 (Server) | `10.10.30.2` | PostgreSQL Query/Connection Audit Log & System Auth Log | `/var/log/postgresql/*.log`, `/var/log/auth.log` |
| 8 | `db-backup` (Restic Backup) | VLAN 30 (Server) | `10.10.30.3` | Restic REST Server Log (`--append-only` TCP 8000) & Auth Log | `/var/log/restic/restic.log`, `/var/log/auth.log` |
| 9 | `soc-siem` (Wazuh SIEM) | VLAN 40 (SOC) | `10.10.40.2` | Wazuh Manager Internal Log, Alert Engine, & Telegram Integrator | `/var/ossec/logs/alerts/alerts.json` |
| 10 | `soc-ir` (TheHive/Cortex/MISP) | VLAN 40 (SOC) | `10.10.40.3` | Container Log (TheHive, Cortex, MISP) & Host Auth Log | `/var/log/auth.log`, Docker JSON Logs |
| 11 | `win-client` (Windows 11) | VLAN 50 (Client) | `10.10.50.10` | Windows Endpoint Event Log & Sysmon | Wazuh Agent (Windows EventChannel) |
| 12 | `ubuntu-client` (Ubuntu Client) | VLAN 50 (Client) | `10.10.50.20` | Linux Endpoint Syslog & Auth Log | `/var/log/syslog`, `/var/log/auth.log` |
| 13 | `kali` (Security Testing) | VLAN 60 (Testing) | `10.10.60.2` | Sumber trafik uji penetrasi terkontrol (dicatat pada sensor & target) | Dipantau via Suricata EVE, BunkerWeb, & Honeypot |

---

## 2. Matriks Skenario Ancaman (Threat Matrix — 12 Skenario RPP Rev.4)

| ID | Skenario Serangan | Target Aset | MITRE ATT&CK | Pencegahan (Defense-in-Depth) | Deteksi Wazuh & Suricata | Tindak Lanjut SOC |
| :-: | :--- | :--- | :---: | :--- | :--- | :--- |
| **TH-01** | **SQL Injection (SQLi)** | `web-server` (`10.10.10.2`) | `T1190` | BunkerWeb WAF (`942xxx`) + Parameterized Query | Wazuh **`100101`** (Lvl 10) & Suricata `sid:1000004` | Alert Telegram, enrichment Cortex/MISP, Case TheHive |
| **TH-02** | **Cross-Site Scripting (XSS)** | `web-server` (`10.10.10.2`) | `T1059.007` | BunkerWeb WAF (`941xxx`) + Autoescape Jinja2 | Wazuh **`100101`** (Lvl 10) dari `modsec_audit.log` | Alert Telegram, validasi sanitasi & Case TheHive |
| **TH-03** | **Web Login Brute-Force** | `web-server` (`/login`) | `T1110` | PBKDF2-SHA256 + Rate Limit BunkerWeb + Lockout | Wazuh **`100102`** (Lvl 10) — 5x gagal / 60s | Alert Telegram, blokir IP sumber di OPNsense |
| **TH-04** | **Malicious File Upload / Web Shell** | `web-server` (`uploads/`) | `T1505.003` | Pillow re-encode, MIME, max 2 MB, magic bytes | Wazuh FIM **`100105`** (Lvl 12) | Alert kritis Telegram, isolasi file, Case TheHive |
| **TH-05** | **SSH Brute-Force DMZ/Mgmt** | `web-server` / `mgmt-server` | `T1110.001` | OPNsense (hanya izinkan Runner / Tailscale) | Wazuh **`100103`** (Lvl 12) & Suricata `sid:1000002` | Alert kritis Telegram, blokir IP di OPNsense |
| **TH-06** | **Unauthorized Direct DB Access** | `db-server` (`10.10.30.2:5432`) | `T1046` | OPNsense + `pg_hba.conf` whitelist `10.10.10.2` | Suricata **`sid:1000003`** (Drop) & Wazuh **`100109`** | Alert kritis Telegram, isolasi host sumber |
| **TH-07** | **Akses Ilegal Dashboard Admin** | `web-server` (`/admin/*`) | `T1548` | RBAC + BunkerWeb allowlist (`100.64.0.0/10`, `10.10.20.2`) | Wazuh **`100104`** (Lvl 8) — HTTP 403 berulang | Verifikasi akun & sumber Tailnet |
| **TH-08** | **Brute-Force Active Directory** | `DC01` (`10.10.20.3`) | `T1078.002` | GPO Account Lockout Policy | Wazuh **`100108`** (Event 4625/4740) | Alert Telegram, konfirmasi pengguna & unlock |
| **TH-09** | **Port Scanning & Modifikasi Kritis** | Edge / Internal / `web-server` | `T1046` / `T1565` | OPNsense Default Deny + FIM | Suricata **`sid:1000001`**, Wazuh **`100106` & `100107`** | Catat IP pengintai, audit perubahan config |
| **TH-10** | **Percobaan Penghapusan Backup** | `db-backup` (`10.10.30.3:8000`) | `T1485` | Restic REST Server `--append-only` | Wazuh **`100110`** (Lvl 12) | Alert kritis Telegram, rotasi kredensial DB |
| **TH-11** | **Interaksi, Brute-Force & Unduh Payload (Cowrie)** | `honeypot-server` (`10.10.10.3:22,23`) | `T1110` / `T1105` | Deception terisolasi (container limit 256 MB, SSH admin port `22222`) | Wazuh **`100111–100114`** (Lvl 7–12) | Alert kritis Telegram, replay TTY playlog, Case TheHive & IoC MISP |
| **TH-12** | **Probe Multi-Layanan (OpenCanary) & Egress/Pivoting** | `honeypot-server` (`10.10.10.3`) | `T1595` / `T1021` | UFW `default-deny outgoing` + OPNsense **`HP01–HP04`** + `no-new-privileges` | Wazuh **`100115–100118`** (Lvl 8–13) & Suricata **`sid:1000005–1000006`** | Alert kritis Telegram, blokir IP di OPNsense, eskalasi Case TheHive |

---

## 3. Alur Kerja Penanganan Insiden (SOC Incident Response Runbook)

1. **Detection & Collection:** Telemetri dari BunkerWeb WAF, Suricata IDS/IPS, OPNsense, Cowrie/OpenCanary, DB/Backup, dan Endpoint dikumpulkan terpusat di **Wazuh SIEM (`10.10.40.2`)**.
2. **Real-Time Alerting (Telegram Bot API):** Alert dengan **`Level >= 10`** memicu skrip [`soc/wazuh/custom-telegram.py`](../wazuh/custom-telegram.py) via HTTPS (`TCP 443`) ke grup Telegram SOC.
3. **Triage & Case Management (TheHive — `10.10.40.3`):** Analis SOC membuat tiket (*Case*) di **TheHive** lengkap dengan *Observable* (IP sumber, URL, Rule ID, potongan log/TTY playlog).
4. **Enrichment & Threat Intelligence (Cortex & MISP — `10.10.40.3`):** Menjalankan *Analyzer* **Cortex** dan mencocokkan/mengekstrak *IoC* ke **MISP**.
5. **Containment, Eradication, & Recovery:**
   - Memblokir IP penyerang pada firewall OPNsense (`10.10.1.1` / `10.10.1.2`).
   - Jika terjadi insiden pada `web-server` (`10.10.10.2`), eksekusi rollback container Docker melalui [`infra/scripts/deploy.sh`](../../infra/scripts/deploy.sh).
   - Jika terjadi kerusakan data PostgreSQL (`10.10.30.2`), lakukan restore snapshot Restic dari `db-backup` (`10.10.30.3`) sesuai [`database/README.md`](../../database/README.md).
6. **Post-Incident & Evidence Pack:** Dokumentasikan *Alert ID*, *Case ID*, bukti tangkapan layar pada `soc/evidence/`, serta pembaruan tuning aturan BunkerWeb/Suricata/Wazuh.
