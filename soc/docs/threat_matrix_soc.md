# DOKUMEN MATRIKS ANCAMAN (THREAT MATRIX), PEMETAAN SUMBER LOG, & ALUR RESPONS INSIDEN SOC

**Proyek:** PBL-RKS301 — Well-Architected SOC 1: Pengamanan Infrastruktur dan Aplikasi E-Commerce ITCorner.id  
**Penanggung Jawab:** Nur Arsyika Juana (NIM: 4332511023) — Security Analyst (SOC & Incident Response)  
**DevSecOps & Reviewer:** Afry Zacky Ardiansyahri (NIM: 4332511019)  
**Arsitektur Acuan:** RPP Rev.4 (13 Virtual Machines, Dual-Plane Architecture, BunkerWeb 1.6.20 WAF, Hybrid Honeypot)

---

## 1. Pemetaan Sumber Log Keamanan (Log Source Mapping — 13 VM)

Seluruh log keamanan dari 7 zona jaringan dikumpulkan secara terpusat menuju **`soc-siem` / Wazuh SIEM (`10.10.40.2`)** pada VLAN 40 melalui Wazuh Agent (`TCP 1514/1515`) dan Syslog (`UDP 514`):

| No | Hostname / Komponen | Zona / VLAN | IP Address | Jenis Log yang Dikirim ke Wazuh (`10.10.40.2`) | Lokasi File / Protokol Sumber |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | `fw-edge` (OPNsense Edge) | Transit / WAN | `10.10.1.1` | Firewall Filter Log, NAT, Tailscale, & Suricata EVE Alert | Syslog (`UDP 514`) & `/var/log/suricata/eve.json` |
| 2 | `fw-internal` (OPNsense Internal) | Transit / Inter-VLAN | `10.10.1.2` | Inter-VLAN Firewall Log & Suricata Internal IDS/IPS EVE | Syslog (`UDP 514`) & `/var/log/suricata/eve.json` |
| 3 | `web-server` (Web/App + BunkerWeb) | VLAN 10 (DMZ) | `10.10.10.2` | BunkerWeb Access/Error Log, WAF ModSecurity JSON, Flask App Log, & FIM `/etc/bunkerweb` / `uploads/` | `/var/log/bunkerweb/{access,error,modsec_audit}.log`, FIM |
| 4 | `honeypot-server` (Cowrie + OpenCanary) | VLAN 10 (DMZ) | `10.10.10.3` | Log JSON Cowrie (SSH/Telnet + TTY playlog) & OpenCanary (FTP/HTTP/Proxy/MySQL/RDP) | `cowrie.json`, `opencanary.log` via Wazuh Agent |
| 5 | `mgmt-server` (Management + Runner) | VLAN 20 (DevOps) | `10.10.20.2` | GitHub Actions Runner Log, Docker Daemon, & SSH Deployment Log | `/var/log/auth.log`, `/var/log/syslog` |
| 6 | `DC01` (Windows Server 2025 AD/DNS) | VLAN 20 (DevOps) | `10.10.20.3` | Windows Security Event Log (Kerberos, Event ID 4624/4625/4740, DNS) | Wazuh Agent (Windows EventChannel) |
| 7 | `db-server` (PostgreSQL) | VLAN 30 (Server) | `10.10.30.2` | PostgreSQL Query/Connection Audit Log & System Auth Log | `/var/log/postgresql/*.log`, `/var/log/auth.log` |
| 8 | `db-backup` (Restic Backup) | VLAN 30 (Server) | `10.10.30.3` | Restic REST Server Log (`--append-only` TCP 8000) & Auth Log | `/var/log/restic/restic.log`, `/var/log/auth.log` |
| 9 | `soc-siem` (Wazuh SIEM) | VLAN 40 (SOC) | `10.10.40.2` | Wazuh Manager Internal Log, Alert Engine, Telegram & TheHive Integrator | `/var/ossec/logs/alerts/alerts.json` |
| 10 | `soc-ir` (TheHive/Cortex/MISP) | VLAN 40 (SOC) | `10.10.40.3` | Container Log (TheHive 5.4, Cortex 3.1.1, MISP 3.0) & Host Auth Log | `/var/log/auth.log`, Docker JSON Logs |
| 11 | `win-client` (Windows 11) | VLAN 50 (Client) | `10.10.50.10` | Windows Endpoint Event Log & Sysmon | Wazuh Agent (Windows EventChannel) |
| 12 | `ubuntu-client` (Ubuntu Client) | VLAN 50 (Client) | `10.10.50.20` | Linux Endpoint Syslog & Auth Log | `/var/log/syslog`, `/var/log/auth.log` |
| 13 | `kali` (Security Testing) | VLAN 60 (Testing) | `10.10.60.2` | Sumber trafik uji penetrasi terkontrol (dicatat pada sensor & target) | Dipantau via Suricata EVE, BunkerWeb, & Honeypot |

---

## 2. Matriks Skenario Ancaman (Threat Matrix — 12 Skenario RPP Rev.4)

| ID | Skenario Serangan | Target Aset | MITRE ATT&CK | Pencegahan (Defense-in-Depth) | Deteksi Wazuh & Suricata | Tindak Lanjut SOC |
| :-: | :--- | :--- | :---: | :--- | :--- | :--- |
| **TH-01** | **SQL Injection (SQLi)** | `web-server` (`10.10.10.2`) | `T1190` | BunkerWeb WAF (`942xxx`) + Parameterized Query | Wazuh **`100101`** (Lvl 10, via `sid 31333` dari `/var/log/bunkerweb/error.log` + JSON `/var/log/bunkerweb/modsec_audit.log`) & Suricata `sid:1000004` | Alert Telegram & TheHive, enrichment Cortex/MISP |
| **TH-02** | **Cross-Site Scripting (XSS)** | `web-server` (`10.10.10.2`) | `T1059.007` | BunkerWeb WAF (`941xxx`) + Autoescape Jinja2 | Wazuh **`100101`** (Lvl 10, via `sid 31333` dari `/var/log/bunkerweb/error.log` + JSON `/var/log/bunkerweb/modsec_audit.log`) | Alert Telegram & TheHive, validasi sanitasi |
| **TH-03** | **Web Login Brute-Force** | `web-server` (`/login`) | `T1110` | PBKDF2-SHA256 + Rate Limit BunkerWeb + Lockout | Wazuh **`100102`** (Lvl 10, `if_matched_sid 100120`) — 5x gagal / 60s | Alert Telegram, blokir IP sumber di OPNsense |
| **TH-04** | **Malicious File Upload / Web Shell** | `web-server` (`uploads/`) | `T1505.003` | Pillow re-encode, MIME, max 2 MB, magic bytes | Wazuh FIM **`100105`** (Lvl 12, `if_sid 554`) | Alert kritis Telegram, isolasi file, Case TheHive |
| **TH-05** | **SSH Brute-Force DMZ/Mgmt** | `web-server` / `mgmt-server` | `T1110.001` | OPNsense (hanya izinkan Runner / Tailscale) | Wazuh **`100103`** (Lvl 12) & Suricata `sid:1000002` | Alert kritis Telegram, blokir IP di OPNsense |
| **TH-06** | **Unauthorized Direct DB Access** | `db-server` (`10.10.30.2:5432`) | `T1046` | OPNsense + `pg_hba.conf` whitelist `10.10.10.2` | Wazuh **`100133`** (Lvl 12, `if_sid 86601`) & Suricata **`sid:1000003`** (Drop) | Alert kritis Telegram & TheHive, isolasi host sumber |
| **TH-07** | **Akses Ilegal Dashboard Admin** | `web-server` (`/admin/*`) | `T1548` | RBAC + BunkerWeb allowlist (`100.64.0.0/10`, `10.10.20.2`) | Wazuh **`100104`** (Lvl 10, `if_matched_sid 100121`) — HTTP 403 berulang | Verifikasi akun & sumber Tailnet |
| **TH-08** | **Brute-Force Active Directory** | `DC01` (`10.10.20.3`) | `T1078.002` | GPO Account Lockout Policy | Wazuh **`100108`** (Event 4740) & **`100123`** (Event 4625 >= 5x/60s) | Alert Telegram, konfirmasi pengguna & unlock |
| **TH-09** | **Port Scanning & Lonjakan Blokir Firewall** | Edge / Internal / `web-server` | `T1046` | OPNsense Default Deny + Drop SYN Flood | Suricata **`sid:1000001`**, Wazuh **`100106`** & **`100109`** | Catat IP pengintai, audit aturan firewall |
| **TH-10** | **Percobaan Penghapusan Backup** | `db-backup` (`10.10.30.3:8000`) | `T1485` | Restic REST Server `--append-only` | Wazuh **`100110`** (Lvl 12) | Alert kritis Telegram, rotasi kredensial DB |
| **TH-11** | **Interaksi, Brute-Force & Unduh Payload (Cowrie)** | `honeypot-server` (`10.10.10.3:22,23`) | `T1110` / `T1105` | Deception terisolasi (container limit 256 MB, SSH admin port `22222`) | Wazuh **`100111–100114`** (Lvl 7–12) | Alert kritis Telegram, replay TTY playlog, Case TheHive & IoC MISP |
| **TH-12** | **Probe Multi-Layanan (OpenCanary) & Egress/Pivoting** | `honeypot-server` (`10.10.10.3`) | `T1595` / `T1021` | UFW `default-deny outgoing` + OPNsense **`HP01–HP04`** + `no-new-privileges` | Wazuh **`100115–100118`** (Lvl 8–13) & Suricata **`sid:1000005–1000006`** | Alert kritis Telegram, blokir IP di OPNsense, eskalasi Case TheHive |

---

## 3. Alur Kerja Penanganan Insiden & Playbook

Prosedur detail operasional, eskalasi kasus, dan template laporan pasca-insiden mengacu langsung ke dokumen terverifikasi tim:
- **Runbook IR Utama:** [`../soc-ir/incident-response/IR-RUNBOOK.md`](../soc-ir/incident-response/IR-RUNBOOK.md)
- **Playbook Skenario TH-01 s.d. TH-12:** [`../soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md`](../soc-ir/incident-response/PLAYBOOKS-TH01-TH12.md)
- **Tuning False Positive:** [`../soc-ir/incident-response/FALSE-POSITIVE-TUNING.md`](../soc-ir/incident-response/FALSE-POSITIVE-TUNING.md)
- **Template Case TheHive:** [`../soc-ir/incident-response/THEHIVE-CASE-TEMPLATES.md`](../soc-ir/incident-response/THEHIVE-CASE-TEMPLATES.md)
- **Template Post-Incident Report:** [`../soc-ir/incident-response/POST-INCIDENT-REPORT-TEMPLATE.md`](../soc-ir/incident-response/POST-INCIDENT-REPORT-TEMPLATE.md)

Ringkasan alur:
1. **Detection & Collection:** Telemetri dari BunkerWeb WAF (`/var/log/bunkerweb/{access,error,modsec_audit}.log`), Suricata IDS/IPS, OPNsense, Cowrie/OpenCanary, DB/Backup, dan Endpoint dikumpulkan terpusat di **Wazuh SIEM (`10.10.40.2`)**.
2. **Real-Time Alerting (Telegram & TheHive):** Alert **`Level >= 10`** memicu [`../wazuh/custom-telegram.py`](../wazuh/custom-telegram.py) dan [`../wazuh/custom-w2thive`](../wazuh/custom-w2thive) (auto-create alert di TheHive 5 `10.10.40.3:9000`).
3. **Enrichment (Cortex & MISP):** Analis menjalankan *Analyzer* **Cortex** (`9001`) dan korelasi *IoC* **MISP** (`443`).
4. **Containment, Eradication & Recovery:** Blokir IP di OPNsense (`10.10.1.1`/`10.10.1.2`), rollback Docker via [`../../infra/scripts/deploy.sh`](../../infra/scripts/deploy.sh), atau restore snapshot Restic sesuai [`../../database/README.md`](../../database/README.md).
5. **Post-Incident & Evidence Pack:** Simpan bukti tangkapan layar pada `soc/evidence/`.
